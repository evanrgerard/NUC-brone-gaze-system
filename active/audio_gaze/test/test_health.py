from audio_gaze.health import HealthReporter


class FakeLogger:

    def __init__(self):
        self.lines = []

    def error(self, msg):
        self.lines.append(('E', msg))

    def info(self, msg):
        self.lines.append(('I', msg))


class FakeClock:

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make():
    log, clock = FakeLogger(), FakeClock()
    return HealthReporter(log, repeat_sec=10.0, clock=clock), log, clock


def test_healthy_logs_nothing():
    h, log, _ = make()
    h.report('MIC', None)
    assert log.lines == []


def test_fault_logged_once_then_repeated_after_interval():
    h, log, clock = make()
    h.report('MIC', ('zeros', 'audio nol'))
    clock.t = 5.0
    h.report('MIC', ('zeros', 'audio nol'))
    assert len(log.lines) == 1
    clock.t = 10.0
    h.report('MIC', ('zeros', 'audio nol'))
    assert len(log.lines) == 2
    assert log.lines[0] == ('E', '[MIC GAGAL] audio nol')


def test_changed_fault_kind_logged_immediately():
    h, log, clock = make()
    h.report('MIC', ('nodata', 'a'))
    clock.t = 1.0
    h.report('MIC', ('zeros', 'b'))
    assert [line[1] for line in log.lines] == ['[MIC GAGAL] a', '[MIC GAGAL] b']


def test_recovery_logged_once():
    h, log, _ = make()
    h.report('MIC', ('zeros', 'a'))
    h.report('MIC', None, 'level normal')
    h.report('MIC', None)
    assert log.lines[-1] == ('I', '[MIC OK] pulih: level normal')
    assert len(log.lines) == 2
    assert h.active() == []
