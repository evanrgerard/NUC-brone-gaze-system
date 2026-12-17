"""Tests for scripts/audio_search.py (pure logic).

    python3 -m pytest active/brone_core/test
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from audio_search import AudioSearch  # noqa: E402


def make(**kw):
    kw.setdefault('dwell_sec', 1.0)
    kw.setdefault('turn_timeout_sec', 5.0)
    return AudioSearch(**kw)


def test_default_is_disabled():
    s = AudioSearch()
    assert not s.enabled and not s.locked


def test_idle_without_cue_does_nothing():
    s = make()
    assert s.update(0.0, None, [], 0.0) is None
    assert s.state == 'idle' and s.events == []


def test_lock_ignores_new_cues_and_speech_pauses():
    s = make()
    assert s.update(0.0, 60.0, [], 0.0) == 60.0
    assert s.events == ['lock']
    # cue gone (pause) and later a different direction: still heading to 60
    assert s.update(0.3, None, [], 10.0) == 60.0
    assert s.update(0.6, -40.0, [], 20.0) == 60.0
    assert s.state == 'turning'


def test_found_after_arrival_releases():
    s = make()
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(1.0, None, [], 57.0) == 60.0          # arrived, nobody yet
    assert s.events == ['arrive'] and s.state == 'dwell'
    assert s.update(1.4, None, [70.0], 59.0) is None     # within 15 deg
    assert s.events == ['found'] and s.state == 'idle' and s.lock_deg is None


def test_person_seen_while_turning_does_not_release_early():
    """Only after arriving: the speaker must end up near the image centre."""
    s = make()
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(0.5, None, [55.0], 30.0) == 60.0
    assert s.state == 'turning'


def test_arrive_and_found_in_same_frame():
    s = make()
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(1.0, None, [62.0], 58.0) is None
    assert s.events == ['arrive', 'found']


def test_dwell_timeout_then_listens_again():
    s = make(dwell_sec=0.8)
    s.update(0.0, 60.0, [], 0.0)
    s.update(1.0, None, [], 60.0)                          # arrive at t=1.0
    assert s.update(1.7, None, [-20.0], 60.0) == 60.0     # person elsewhere: keep waiting
    assert s.update(1.8, None, [-20.0], 60.0) is None
    assert s.events == ['timeout'] and s.state == 'idle'
    assert s.update(1.9, -30.0, [-20.0], 60.0) == -30.0   # new search
    assert s.events == ['lock']


def test_turn_timeout_starts_dwell():
    s = make(turn_timeout_sec=2.0, dwell_sec=0.5)
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(1.9, None, [], 20.0) == 60.0
    assert s.update(2.0, None, [], 25.0) == 60.0
    assert s.events == ['turn_timeout'] and s.state == 'dwell'
    assert s.update(2.5, None, [], 30.0) is None
    assert s.events == ['timeout']


def test_target_beyond_pan_limit_counts_as_arrived_at_the_limit():
    s = make()
    s.update(0.0, 90.0, [], 0.0)
    s.update(1.0, None, [], 80.0)                          # limit 80.2 deg
    assert s.state == 'dwell'


# ---------- interrupts ----------
def test_visible_speaker_elsewhere_releases_the_lock():
    s = make()
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(0.5, None, [-10.0], 20.0, speaker_az_deg=[-10.0]) is None
    assert s.events == ['speaker'] and s.state == 'idle'


def test_visible_speaker_near_the_lock_is_not_an_interrupt():
    """The person we are turning to: wait until the head arrives (found)."""
    s = make()
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(0.5, None, [55.0], 30.0, speaker_az_deg=[55.0]) == 60.0
    assert s.state == 'turning'


def test_speaker_interrupt_can_be_switched_off():
    s = make(interrupt_speaker=False)
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(0.5, None, [-10.0], 20.0, speaker_az_deg=[-10.0]) == 60.0


def test_sustained_sound_elsewhere_relocks():
    s = make(relock_deg=30.0, relock_sec=0.5)
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(0.2, -40.0, [], 10.0) == 60.0         # just heard: keep going
    assert s.update(0.5, -40.0, [], 20.0) == 60.0
    assert s.update(0.75, -40.0, [], 25.0) == -40.0       # 0.5 s later: new lock
    assert s.events == ['relock'] and s.state == 'turning' and s.last_lock_deg == -40.0


def test_short_sound_elsewhere_does_not_relock():
    s = make(relock_deg=30.0, relock_sec=0.5)
    s.update(0.0, 60.0, [], 0.0)
    s.update(0.2, -40.0, [], 10.0)
    s.update(0.4, None, [], 20.0)                         # gone again -> timer reset
    assert s.update(0.8, -40.0, [], 30.0) == 60.0


def test_close_sound_is_not_a_relock():
    s = make(relock_deg=30.0, relock_sec=0.1)
    s.update(0.0, 60.0, [], 0.0)
    s.update(0.2, 75.0, [], 10.0)
    assert s.update(1.0, 75.0, [], 20.0) == 60.0


def test_relock_can_be_switched_off():
    s = make(relock_deg=0.0)
    s.update(0.0, 60.0, [], 0.0)
    s.update(0.2, -40.0, [], 10.0)
    assert s.update(5.0, -40.0, [], 20.0) == 60.0


# ---------- angle-based waiting (sweep) ----------
def test_sweep_visits_both_sides_then_ends():
    s = AudioSearch(sweep_deg=20.0, turn_timeout_sec=30.0)
    assert s.enabled
    s.update(0.0, 30.0, [], 0.0)
    assert s.update(1.0, None, [], 30.0) == 10.0         # arrived -> first point lock-20
    assert s.update(2.0, None, [], 20.0) == 10.0
    assert s.update(3.0, None, [], 10.0) == 50.0         # then lock+20
    assert s.update(4.0, None, [], 50.0) == 30.0         # back to the lock
    assert s.update(5.0, None, [], 30.0) is None
    assert s.events == ['timeout']


def test_sweep_finds_person_on_the_way():
    s = AudioSearch(sweep_deg=20.0)
    s.update(0.0, 30.0, [], 0.0)
    s.update(1.0, None, [], 30.0)
    assert s.update(1.5, None, [42.0], 20.0) is None
    assert s.events == ['found']


def test_sweep_points_are_clamped_to_the_pan_limit():
    s = AudioSearch(sweep_deg=20.0, max_az_deg=80.0)
    s.update(0.0, 75.0, [], 0.0)
    assert s.update(1.0, None, [], 75.0) == 55.0
    assert s.update(2.0, None, [], 55.0) == 80.0         # not 95


# --- lock_confirm_sec: lock only after sustained sound, at the median --------
def test_confirm_off_locks_on_first_cue_as_before():
    s = make()
    assert s.update(0.0, 40.0, [], 0.0) == 40.0 and s.locked


def test_confirm_waits_and_locks_at_the_median():
    s = make(lock_confirm_sec=0.35)
    cues = [40.0, -120.0, 44.0, 38.0, 42.0]          # one wild frame
    out = [s.update(0.1 * i, c, [], 0.0) for i, c in enumerate(cues)]
    assert out[:4] == [None] * 4
    assert out[4] == 40.0 and s.locked and s.events == ['lock']


def test_confirm_short_sound_never_locks():
    s = make(lock_confirm_sec=0.3)
    assert s.update(0.0, 40.0, [], 0.0) is None
    assert s.update(0.1, 40.0, [], 0.0) is None
    assert s.update(0.2, None, [], 0.0) is None       # sound stopped: start over
    assert s.update(0.3, 40.0, [], 0.0) is None
    assert not s.locked


def test_median_handles_the_180_wrap():
    assert abs(AudioSearch.median_deg([170.0, -170.0, 178.0]) - 178.0) < 1e-9
    assert AudioSearch.median_deg([-179.0, 179.0]) == 180.0


def test_confirm_relock_uses_the_median_too():
    s = make(lock_confirm_sec=0.2, relock_deg=30.0, relock_sec=0.3)
    for i in range(3):
        s.update(0.1 * i, 40.0, [], 0.0)
    assert s.lock_deg == 40.0
    for t, c in [(1.0, -60.0), (1.1, -90.0), (1.2, -62.0), (1.3, -58.0)]:
        r = s.update(t, c, [], 0.0)
    assert r == -61.0 and s.events == ['relock']


# --- found_any_visible ----------------------------------------------------------
def test_far_person_is_not_found_by_default():
    s = make()
    s.update(0.0, 40.0, [], 0.0)
    assert s.update(0.1, None, [10.0], 40.0) == 40.0   # 30 deg away: still waiting


def test_found_any_visible_releases_on_any_person_after_arrival():
    s = make(found_any_visible=True)
    s.update(0.0, 40.0, [], 0.0)
    assert s.update(0.1, None, [10.0], 0.0) == 40.0     # still turning: keep going
    assert s.update(0.2, None, [10.0], 40.0) is None and s.events == ['arrive', 'found']


# --- sweep + dwell: pause at every sweep point ---------------------------------
def test_sweep_with_dwell_pauses_at_each_point():
    s = AudioSearch(sweep_deg=20.0, dwell_sec=1.0, turn_timeout_sec=30.0)
    s.update(0.0, 30.0, [], 0.0)
    assert s.update(1.0, None, [], 30.0) == 10.0          # arrived -> go to lock-20
    assert s.update(2.0, None, [], 10.0) == 10.0          # at lock-20: hold
    assert s.update(2.5, None, [], 10.0) == 10.0          # still holding (0.5 s)
    assert s.update(3.1, None, [], 10.0) == 50.0          # 1.1 s held -> lock+20
    assert s.update(4.0, None, [], 50.0) == 50.0          # hold there too
    assert s.update(5.1, None, [], 50.0) == 30.0          # back to the lock
    assert s.update(6.0, None, [], 30.0) == 30.0          # hold at the lock
    assert s.update(7.1, None, [], 30.0) is None and s.events == ['timeout']


def test_sweep_without_dwell_is_unchanged():
    s = AudioSearch(sweep_deg=20.0, turn_timeout_sec=30.0)
    s.update(0.0, 30.0, [], 0.0)
    s.update(1.0, None, [], 30.0)
    assert s.update(2.0, None, [], 10.0) == 50.0          # no pause at lock-20


# --- lock_only: lock + turn, no dwell/sweep ------------------------------------
def test_lock_only_is_enabled():
    s = AudioSearch(lock_only=True)
    assert s.enabled and s.dwell_sec == 0.0 and s.sweep_deg == 0.0


def test_lock_only_turns_then_immediately_idles():
    s = AudioSearch(lock_only=True, turn_timeout_sec=5.0)
    assert s.update(0.0, 60.0, [], 0.0) == 60.0
    assert s.events == ['lock'] and s.state == 'turning'
    assert s.update(1.0, None, [], 58.0) is None
    assert 'arrive' in s.events and 'timeout' in s.events and s.state == 'idle'


def test_lock_only_found_person_on_arrival():
    s = AudioSearch(lock_only=True, turn_timeout_sec=5.0)
    s.update(0.0, 60.0, [], 0.0)
    assert s.update(1.0, None, [62.0], 58.0) is None
    assert 'arrive' in s.events and 'found' in s.events
