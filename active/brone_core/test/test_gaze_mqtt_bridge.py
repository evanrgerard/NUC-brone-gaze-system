"""Tests for EyeXTracker in scripts/gaze_mqtt_bridge_node.py (pure logic).

    python3 -m pytest active/brone_core/test
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from gaze_mqtt_bridge_node import EyeXTracker  # noqa: E402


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
    assert EyeXTracker.payload(-0.123456) == '{"type": "Gaze", "x": -0.123}'
