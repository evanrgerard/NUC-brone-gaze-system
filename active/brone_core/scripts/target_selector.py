"""Target selection with optional hysteresis (pure Python, no ROS).

brone_gaze_node scores every visible person with the FIS (+ EMA). This module
only decides WHICH of those scored people becomes the gaze target; it never
changes a score, so the FIS is untouched.

enabled=False (default): the highest-scored person wins at once, exactly the
original behaviour (`sorted_people[0]`).

enabled=True: the current target is kept until a challenger
  * scores more than `delta` above the current target (delta is in FIS
    priority units; the FIS output only spans ~0.07..0.51, so useful values
    are around 0.01..0.05), and
  * keeps doing so, as the SAME person, for `hold_sec` seconds in a row.
If the current target is no longer visible the best visible person is taken
immediately (there is nobody left to hold on to).
"""


class TargetSelector:

    def __init__(self, enabled=False, delta=0.0, hold_sec=0.0):
        self.enabled = bool(enabled)
        self.delta = max(0.0, float(delta))
        self.hold_sec = max(0.0, float(hold_sec))
        self.challenger_id = None
        self.challenger_since = None
        self.blocked = False   # last call: the best person was held back

    def reset(self):
        self.challenger_id = None
        self.challenger_since = None
        self.blocked = False

    def select(self, ranked, current_id, now):
        """ranked: [(person_id, score), ...] sorted best first (non-empty).
        current_id: id of the current target or None. now: seconds.
        Returns the id that should be the target."""
        best_id, best_score = ranked[0]
        self.blocked = False
        if not self.enabled:
            return best_id

        current_score = next((s for pid, s in ranked if pid == current_id), None)
        if current_score is None or best_id == current_id:
            # no current target in view, or it is still the best
            self.challenger_id = None
            self.challenger_since = None
            return best_id

        if best_score > current_score + self.delta:
            if self.challenger_id != best_id:
                self.challenger_id = best_id
                self.challenger_since = now
            if now - self.challenger_since >= self.hold_sec:
                self.challenger_id = None
                self.challenger_since = None
                return best_id
        else:
            self.challenger_id = None
            self.challenger_since = None
        self.blocked = True
        return current_id
