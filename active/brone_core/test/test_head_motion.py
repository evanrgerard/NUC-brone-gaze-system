"""Tests for scripts/head_motion.py (pure logic).

    python3 -m pytest active/brone_core/test
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from head_motion import AxisProfile, PoseHistory, offset_angle, vfov_from_hfov  # noqa: E402

D = math.radians
DT = 0.02

# Same defaults as brone_gaze_node smooth_* parameters.
V_MAX, A_ACC, A_DEC, A_BRAKE, K_LAND = D(120), D(600), D(250), D(900), 8.0


def make():
    return AxisProfile(V_MAX, A_ACC, A_DEC, A_BRAKE, K_LAND)


def run(ax, seconds):
    trace = []
    for _ in range(int(round(seconds / DT))):
        trace.append((ax.step(DT), ax.vel))
    return trace


def test_30deg_turn_is_fast_and_does_not_overshoot():
    ax = make()
    ax.reset(0.0)
    ax.set_goal(D(30))
    trace = run(ax, 2.0)
    pos = [p for p, _ in trace]
    t_within_1deg = next(i for i, p in enumerate(pos) if abs(p - D(30)) < D(1)) * DT
    assert t_within_1deg < 1.0
    assert max(pos) <= D(30) + 1e-9
    assert not ax.moving


def test_speed_and_acceleration_limits_hold():
    ax = make()
    ax.reset(0.0)
    ax.set_goal(D(80))
    prev_v = 0.0
    for _, v in run(ax, 3.0):
        assert abs(v) <= V_MAX + 1e-9
        assert abs(v - prev_v) <= A_BRAKE * DT + 1e-9
        prev_v = v


def test_start_is_soft():
    ax = make()
    ax.reset(0.0)
    ax.set_goal(D(60))
    _, v1 = run(ax, DT)[0]
    assert abs(v1) <= A_ACC * DT + 1e-9


def test_landing_is_softer_than_start():
    """Velocity fades out over the last part of the move: the final step before
    the stop is tiny compared with the cruise speed."""
    ax = make()
    ax.reset(0.0)
    ax.set_goal(D(40))
    vels = [abs(v) for _, v in run(ax, 2.0)]
    moving = [v for v in vels if v > 0.0]
    assert moving[-1] < 0.1 * max(moving)


def test_goal_reversal_mid_move_stays_bounded():
    ax = make()
    ax.reset(0.0)
    ax.set_goal(D(40))
    run(ax, 0.25)
    ax.set_goal(D(-10))
    trace = run(ax, 3.0)
    pos = [p for p, _ in trace]
    assert max(pos) < D(40)
    assert abs(pos[-1] - D(-10)) < D(0.5)
    assert min(pos) >= D(-10) - 1e-9


def test_small_goal_change_inside_hold_band_does_nothing():
    ax = make()
    ax.reset(0.3)
    ax.set_goal(0.3 + 0.003)
    assert ax.step(DT) == 0.3
    assert not ax.moving


def test_offset_angle_pinhole():
    assert offset_angle(0.0, 78.0) == 0.0
    assert math.isclose(offset_angle(1.0, 78.0), D(39.0))
    assert math.isclose(offset_angle(-1.0, 78.0), -D(39.0))
    assert math.isclose(offset_angle(0.5, 78.0), D(22.04), abs_tol=D(0.01))  # not linear


def test_vfov_from_hfov_4_3():
    assert math.isclose(vfov_from_hfov(78.0, 320, 240), 62.54, abs_tol=0.01)


def test_pose_history_lookup_and_fallbacks():
    h = PoseHistory(max_age=1.0)
    assert h.at(5.0) is None
    for i in range(11):
        h.add(10.0 + 0.1 * i, 0.01 * i, 0.0)
    assert h.at(10.42) == (0.04, 0.0)
    assert h.at(10.48) == (0.05, 0.0)
    assert h.at(0.0) == (0.10, 0.0)      # zero stamp -> latest
    assert h.at(3.0) == (0.10, 0.0)      # far past -> latest
    h.add(12.0, 0.5, 0.1)                # drops samples older than 1 s
    assert h.at(10.5) == (0.5, 0.1)
