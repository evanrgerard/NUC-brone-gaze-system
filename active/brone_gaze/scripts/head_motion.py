"""Smooth head motion for brone_gaze_node (motion_profile=smooth). Pure logic, no ROS.

Goal: turn FAST, but land SOFTLY, so the head does not look startled.

Per joint, a velocity profile is integrated at a fixed rate (default 50 Hz):

    e     = goal - pos
    v_des = sign(e) * min(v_max, sqrt(2 * a_dec * |e|), k_land * |e|)

* v_max            -> cruise speed cap
* sqrt(2 a_dec |e|) -> brake with constant deceleration a_dec so the head
                      arrives with ~zero velocity (no overshoot)
* k_land * |e|     -> the last few degrees become an exponential approach
                      (time constant 1/k_land): velocity fades out smoothly,
                      no jerk spike at the stop

The actual velocity moves toward v_des with limited acceleration:
a_acc when speeding up (soft start), a_brake when slowing down or reversing
(must be >= a_dec so the braking curve can be followed).

Goal glide (glide_sec > 0): vision delivers a new goal only ~5 times a second,
as a step. Fed straight in, every step starts a fresh accelerate-brake-land
cycle, so a slowly moving person is followed in visible start-stop jerks. With
glide the commanded goal slides toward the latest target with time constant
glide_sec, so the profile sees a ramp and the head keeps a steady speed.

Units: radians, seconds.
"""
import bisect
import math


class AxisProfile:
    def __init__(self, v_max, a_acc, a_dec, a_brake, k_land, hold_eps=0.005, glide_sec=0.0):
        self.glide_sec = max(float(glide_sec), 0.0)
        self.target = 0.0
        self.v_max = float(v_max)
        self.a_acc = float(a_acc)
        self.a_dec = float(a_dec)
        self.a_brake = max(float(a_brake), float(a_dec))
        self.k_land = float(k_land)
        self.hold_eps = float(hold_eps)
        self.pos = 0.0
        self.vel = 0.0
        self.goal = 0.0

    def reset(self, pos):
        self.pos = float(pos)
        self.goal = float(pos)
        self.target = float(pos)
        self.vel = 0.0

    def set_goal(self, goal, immediate=False):
        """New target. With glide the goal slides there (see module doc);
        immediate=True jumps at once (nod, or glide_sec = 0)."""
        self.target = float(goal)
        if immediate or self.glide_sec <= 0.0:
            self.goal = self.target

    @property
    def moving(self):
        return (self.vel != 0.0 or abs(self.goal - self.pos) > self.hold_eps
                or abs(self.target - self.goal) > self.hold_eps)

    def step(self, dt):
        if dt <= 0.0:
            return self.pos
        if self.goal != self.target:
            k = min(1.0, dt / self.glide_sec) if self.glide_sec > 0.0 else 1.0
            self.goal += (self.target - self.goal) * k
            if abs(self.target - self.goal) < 1e-5:
                self.goal = self.target
        e = self.goal - self.pos
        if abs(e) <= self.hold_eps and abs(self.vel) <= self.a_brake * dt:
            self.vel = 0.0
            return self.pos

        mag = min(self.v_max, math.sqrt(2.0 * self.a_dec * abs(e)), self.k_land * abs(e))
        v_des = math.copysign(mag, e)

        speeding_up = abs(v_des) > abs(self.vel) and v_des * self.vel >= 0.0
        lim = (self.a_acc if speeding_up else self.a_brake) * dt
        self.vel += max(-lim, min(lim, v_des - self.vel))
        self.pos += self.vel * dt

        # Never step past the goal: land on it and stop.
        if (self.goal - self.pos) * e < 0.0:
            self.pos = self.goal
            self.vel = 0.0
        return self.pos


class HeadMotion:
    """Pan + tilt profiles with shared tuning."""

    def __init__(self, v_max, a_acc, a_dec, a_brake, k_land, hold_eps=0.005, glide_sec=0.0):
        args = (v_max, a_acc, a_dec, a_brake, k_land, hold_eps, glide_sec)
        self.pan = AxisProfile(*args)
        self.tilt = AxisProfile(*args)

    def reset(self, pan, tilt):
        self.pan.reset(pan)
        self.tilt.reset(tilt)

    @property
    def moving(self):
        return self.pan.moving or self.tilt.moving

    def step(self, dt):
        return self.pan.step(dt), self.tilt.step(dt)


def offset_angle(norm, fov_deg):
    """Angle (rad) of a point at normalised image offset norm (-1..1, 0 = centre)
    for a pinhole camera with full field of view fov_deg along that axis."""
    return math.atan(norm * math.tan(math.radians(fov_deg) / 2.0))


def vfov_from_hfov(hfov_deg, width, height):
    """Vertical FOV of a pinhole camera from its horizontal FOV and aspect ratio."""
    return math.degrees(2.0 * math.atan(math.tan(math.radians(hfov_deg) / 2.0) * height / width))


class PoseHistory:
    """Recent (t, pan, tilt) samples, to look up where the head was when a frame
    was captured. Vision takes ~150 ms, so using the pose at processing time
    while the head moves would put the goal in the wrong place."""

    def __init__(self, max_age=2.0):
        self.max_age = float(max_age)
        self._t = []
        self._p = []

    def add(self, t, pan, tilt):
        self._t.append(float(t))
        self._p.append((float(pan), float(tilt)))
        cut = bisect.bisect_left(self._t, t - self.max_age)
        if cut:
            del self._t[:cut]
            del self._p[:cut]

    def latest(self):
        return self._p[-1] if self._p else None

    def at(self, t):
        """Pose closest to time t; the latest pose if t is outside the history
        (zero stamp, replayed bag, clock mismatch)."""
        if not self._t:
            return None
        if t <= 0.0 or t < self._t[0] or t > self._t[-1] + 0.5:
            return self._p[-1]
        i = bisect.bisect_left(self._t, t)
        if i == 0:
            return self._p[0]
        if i >= len(self._t):
            return self._p[-1]
        return self._p[i] if self._t[i] - t < t - self._t[i - 1] else self._p[i - 1]
