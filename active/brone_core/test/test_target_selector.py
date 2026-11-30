"""Tests for scripts/target_selector.py (pure logic).

    python3 -m pytest active/brone_core/test
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from target_selector import TargetSelector  # noqa: E402


def test_disabled_is_plain_argmax():
    """Default must reproduce the original `sorted_people[0]` on any input."""
    sel = TargetSelector()
    rng = random.Random(0)
    current = None
    for step in range(2000):
        ids = rng.sample(range(10), rng.randint(1, 4))
        ranked = sorted(((i, rng.uniform(0.07, 0.51)) for i in ids), key=lambda r: r[1], reverse=True)
        chosen = sel.select(ranked, current, step * 0.29)
        assert chosen == ranked[0][0]
        assert sel.blocked is False
        current = chosen


def test_disabled_ignores_delta_and_hold():
    sel = TargetSelector(enabled=False, delta=0.5, hold_sec=10.0)
    assert sel.select([(2, 0.44), (1, 0.43)], 1, 0.0) == 2


def test_keeps_target_when_lead_not_above_delta():
    sel = TargetSelector(enabled=True, delta=0.02, hold_sec=0.0)
    assert sel.select([(2, 0.50), (1, 0.485)], 1, 0.0) == 1   # lead 0.015 <= 0.02
    assert sel.blocked is True
    assert sel.select([(2, 0.51), (1, 0.485)], 1, 0.3) == 2   # lead 0.025 > 0.02, hold 0


def test_hold_requires_continuous_lead_by_same_person():
    sel = TargetSelector(enabled=True, delta=0.01, hold_sec=1.0)
    r = [(2, 0.50), (1, 0.45)]
    assert sel.select(r, 1, 0.0) == 1
    assert sel.select(r, 1, 0.5) == 1
    assert sel.challenger_id == 2
    # lead drops for one cycle -> timer restarts
    assert sel.select([(2, 0.455), (1, 0.45)], 1, 0.8) == 1
    assert sel.challenger_id is None
    assert sel.select(r, 1, 0.9) == 1
    assert sel.select(r, 1, 1.8) == 1          # only 0.9 s since restart
    assert sel.select(r, 1, 1.95) == 2         # 1.05 s continuous lead
    assert sel.challenger_id is None and sel.blocked is False


def test_other_challenger_restarts_timer():
    sel = TargetSelector(enabled=True, delta=0.0, hold_sec=1.0)
    assert sel.select([(2, 0.50), (3, 0.49), (1, 0.45)], 1, 0.0) == 1
    assert sel.select([(3, 0.51), (2, 0.50), (1, 0.45)], 1, 0.8) == 1   # new best -> restart
    assert sel.challenger_id == 3
    assert sel.select([(3, 0.51), (2, 0.50), (1, 0.45)], 1, 1.7) == 1
    assert sel.select([(3, 0.51), (2, 0.50), (1, 0.45)], 1, 1.85) == 3


def test_lost_target_is_replaced_immediately():
    sel = TargetSelector(enabled=True, delta=0.1, hold_sec=5.0)
    assert sel.select([(2, 0.40)], 1, 0.0) == 2
    assert sel.blocked is False


def test_first_target_and_current_still_best():
    sel = TargetSelector(enabled=True, delta=0.05, hold_sec=2.0)
    assert sel.select([(4, 0.38), (5, 0.37)], None, 0.0) == 4
    assert sel.select([(4, 0.48), (5, 0.37)], 4, 0.3) == 4
    assert sel.blocked is False


def test_negative_parameters_are_clamped():
    sel = TargetSelector(enabled=True, delta=-1.0, hold_sec=-3.0)
    assert sel.delta == 0.0 and sel.hold_sec == 0.0
    assert sel.select([(2, 0.46), (1, 0.45)], 1, 0.0) == 2
