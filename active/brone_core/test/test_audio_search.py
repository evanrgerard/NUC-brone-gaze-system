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
