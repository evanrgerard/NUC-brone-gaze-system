"""Tests for EyeXTracker in scripts/gaze_mqtt_bridge_node.py (pure logic).

    python3 -m pytest active/brone_core/test
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from gaze_mqtt_bridge_node import EyeXTracker, pan_to_x  # noqa: E402


def test_no_target_yet_is_centre():
    t = EyeXTracker(0.5)
    assert not t.has_target(0.0)
    assert t.value(0.0) == 0.0


def test_fresh_target_passes_x_through():
    t = EyeXTracker(0.5)
    t.update(-0.42, now=10.0)
    assert t.has_target(10.3)
    assert t.value(10.3) == -0.42


def test_stale_target_returns_to_centre():
    t = EyeXTracker(0.5)
    t.update(0.7, now=10.0)
    assert t.value(10.5) == 0.7
    assert t.value(10.51) == 0.0


def test_x_is_clamped():
    t = EyeXTracker(0.5)
    t.update(1.8, now=0.0)
    assert t.value(0.0) == 1.0
    t.update(-3.0, now=0.0)
    assert t.value(0.0) == -1.0


def test_bad_values_are_ignored():
    t = EyeXTracker(0.5)
    t.update(0.25, now=0.0)
    t.update(float('nan'), now=0.1)
    t.update('abc', now=0.1)
    t.update(None, now=0.1)
    assert t.value(0.2) == 0.25


def test_payload_is_type_gaze_and_x():
    assert EyeXTracker.payload(-0.123456) == '{"type": "gaze", "x": -0.123}'


def test_pan_to_x_convention():
    # Head turned to the robot's right (negative pan) -> +x, like a face on the image's right.
    assert pan_to_x(-1.4) == 1.0
    assert pan_to_x(1.4) == -1.0
    assert pan_to_x(0.0) == 0.0
    assert abs(pan_to_x(-0.7) - 0.5) < 1e-9


def test_pan_beyond_limit_is_clamped_by_tracker():
    t = EyeXTracker(0.5)
    t.update(pan_to_x(-2.0), now=0.0)
    assert t.value(0.0) == 1.0


def test_payload_never_sends_negative_zero():
    assert EyeXTracker.payload(pan_to_x(0.0)) == '{"type": "gaze", "x": 0.0}'
    assert EyeXTracker.payload(-0.0001) == '{"type": "gaze", "x": 0.0}'


# --- ContextRelay: existing gaze topics -> robot/gaze/context --------------
from gaze_mqtt_bridge_node import ContextRelay  # noqa: E402


def test_context_no_input_is_absent():
    p = ContextRelay().payload(0.0)
    assert p['type'] == 'gaze_context'
    assert p['present'] is False and p['target'] is None and p['n_people'] is None
    assert p['robot_speaking'] is False and p['conversation_active'] is False
    assert p['human_speaking'] is False


def test_context_fresh_inputs_map_to_fields():
    r = ContextRelay(timeout_sec=1.5)
    r.update('target_x', -0.3141, 1.0)
    r.update('bearing', 12.46, 1.0)
    r.update('n_people', 2, 1.0)
    r.update('talk_active', True, 1.0)
    r.update('audio_speech', True, 1.0)
    p = r.payload(1.2)
    assert p['present'] is True and p['n_people'] == 2
    assert p['target'] == {'x': -0.314, 'azimuth_deg': 12.5}
    assert p['conversation_active'] is True and p['human_speaking'] is True


def test_context_robot_speech_is_not_human_speech():
    r = ContextRelay()
    r.update('audio_speech', True, 0.0)
    r.update('talk_speaking', True, 0.0)
    p = r.payload(0.1)
    assert p['robot_speaking'] is True and p['human_speaking'] is False


def test_context_inputs_go_stale():
    r = ContextRelay(timeout_sec=1.5)
    r.update('target_x', 0.2, 1.0)
    r.update('talk_active', True, 1.0)
    assert r.payload(2.5)['present'] is True
    p = r.payload(2.6)
    assert p['present'] is False and p['target'] is None and p['conversation_active'] is False


def test_context_sends_on_change_and_heartbeat():
    r = ContextRelay(rate_hz=2.0, timeout_sec=10, min_interval_sec=0.1)
    r.update('target_x', 0.1, 0.0)
    assert r.due(0.0) is not None            # first message
    assert r.due(0.2) is None                # unchanged, before heartbeat
    assert r.due(0.5) is not None            # heartbeat (0.5 s)
    r.update('talk_active', True, 0.55)
    assert r.due(0.55) is None               # change, but within min interval
    assert r.due(0.6)['conversation_active'] is True   # sent right after it
    r.update('target_x', 0.4, 0.65)
    assert r.due(0.7) is None                # only x moved: wait for heartbeat
    assert r.due(1.1)['target']['x'] == 0.4


# --- context_file: same payload as a local file, written atomically --------
from gaze_mqtt_bridge_node import write_json_atomic  # noqa: E402


def test_write_json_atomic_creates_dir_and_replaces(tmp_path):
    import json
    path = tmp_path / 'brone' / 'gaze_context.json'
    write_json_atomic(str(path), {'present': False})
    write_json_atomic(str(path), {'present': True, 'ts': 1.0})
    assert json.loads(path.read_text()) == {'present': True, 'ts': 1.0}
    assert sorted(p.name for p in path.parent.iterdir()) == ['gaze_context.json']
