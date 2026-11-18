"""Loud, rate-limited fault reporting for the audio nodes.

Every check has a name (e.g. 'MIC'). report(name, None) means healthy;
report(name, (key, message)) means a fault. A fault is logged as an ERROR
the moment it appears or changes kind (key), then repeated every repeat_sec
while it lasts, so it can't scroll away unnoticed. When the check turns
healthy again an '[name] OK' line is logged once.
"""
import time


class HealthReporter:

    def __init__(self, logger, repeat_sec=10.0, clock=time.monotonic):
        self._logger = logger
        self._repeat_sec = repeat_sec
        self._clock = clock
        self._active = {}  # name -> (key, last_logged_time)

    def report(self, name, fault, ok_message=''):
        now = self._clock()
        if fault is None:
            if name in self._active:
                del self._active[name]
                suffix = f': {ok_message}' if ok_message else ''
                self._logger.info(f'[{name} OK] pulih{suffix}')
            return
        key, message = fault
        prev = self._active.get(name)
        if prev is None or prev[0] != key or now - prev[1] >= self._repeat_sec:
            self._logger.error(f'[{name} GAGAL] {message}')
            self._active[name] = (key, now)

    def active(self):
        return sorted(self._active)
