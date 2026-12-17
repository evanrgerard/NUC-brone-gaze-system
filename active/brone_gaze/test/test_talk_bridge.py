"""Tests for TalkStateTracker in scripts/talk_bridge_node.py (pure logic).

brone_core is an ament_cmake package without a pytest hook, so run directly:
    python3 -m pytest active/brone_core/test
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from talk_bridge_node import TalkStateTracker  # noqa: E402

EXPR, STAGE = 'robot/expression', 'robot/voice_stage'


def make():
    return TalkStateTracker(echo_tail_sec=0.3, speaking_margin_sec=1.0, max_speaking_sec=30.0)


def test_speaking_from_expression_until_tts_done_plus_tail():
    t = make()
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 4}, now=100.0)
    assert t.speaking(100.0) and t.speaking(103.0)
    t.on_message(STAGE, {'stage': 'tts', 'state': 'done', 'audio_s': 3.6}, now=103.7)
    assert t.speaking(103.9)            # echo tail
    assert not t.speaking(104.01)


def test_speaking_safety_deadline_when_done_never_arrives():
    t = make()
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 2}, now=0.0)
    assert t.speaking(2.9)
    assert not t.speaking(3.01)         # duration 2 + margin 1


def test_manual_speaking_face_without_duration_is_ignored():
    t = make()
    t.on_message(EXPR, {'expression': 'speaking'}, now=0.0)   # state_machine set_face
    assert not t.speaking(0.1)


def test_answer_expression_after_playback_ends_speaking():
    t = make()
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 5}, now=0.0)
    t.on_message(EXPR, {'expression': 'happy'}, now=2.0)
    assert not t.speaking(2.31)


def test_tts_error_ends_speaking():
    t = make()
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 5}, now=0.0)
    t.on_message(STAGE, {'stage': 'error', 'state': 'tts', 'detail': 'x'}, now=1.0)
    assert not t.speaking(1.31)


def test_done_never_extends_an_expired_window():
    t = make()
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 1}, now=0.0)
    t.on_message(STAGE, {'stage': 'tts', 'state': 'done'}, now=5.0)  # late
    assert not t.speaking(5.1)


def test_active_follows_idle_stage():
    t = make()
    assert not t.active
    t.on_message(STAGE, {'stage': 'idle', 'state': 'active'}, now=0.0)
    assert t.active
    t.on_message(STAGE, {'stage': 'idle', 'state': 'standby', 'reason': 'timeout'}, now=1.0)
    assert not t.active


def test_stopped_clears_everything():
    t = make()
    t.on_message(STAGE, {'stage': 'idle', 'state': 'active'}, now=0.0)
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 10}, now=0.0)
    t.on_message(STAGE, {'stage': 'idle', 'state': 'stopped'}, now=1.0)
    assert not t.active and not t.speaking(1.31)


def test_garbage_payload_is_ignored():
    t = make()
    t.on_message(EXPR, ['not', 'a', 'dict'], now=0.0)
    t.on_message(EXPR, {'expression': 'speaking', 'duration': 'abc'}, now=0.0)
    assert not t.speaking(0.0)
