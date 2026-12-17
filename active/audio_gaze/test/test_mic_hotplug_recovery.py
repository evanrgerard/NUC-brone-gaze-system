"""Tests for RealMicArrayNode stream recovery after USB unplug/replug (pure mock)."""
import types

from audio_gaze import real_mic_array_node as rmn
from audio_gaze.health import HealthReporter


class FakeLogger:
    def __init__(self):
        self.infos = []
        self.errors = []
        self.warns = []

    def info(self, msg):
        self.infos.append(msg)

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warns.append(msg)


class FakeStream:
    def __init__(self, active=True):
        self.active = active
        self.stopped = False
        self.closed = False

    def stop(self):
        self.stopped = True
        self.active = False

    def close(self):
        self.closed = True


def _make_stub_node(pw_problem=None):
    node = rmn.RealMicArrayNode.__new__(rmn.RealMicArrayNode)
    logger = FakeLogger()
    node.get_logger = lambda: logger
    node.health = HealthReporter(logger, repeat_sec=10.0)
    node.no_audio_timeout_sec = 2.0
    node.reconnect_interval_sec = 0.0
    node.expected_device_substring = 'XVF3800'
    node.pipewire_node = 'brone-mic-raw4'
    node._target_device = 'pipewire'
    node.sample_rate = 16000
    node.frame_size = 1024
    node.num_channels = 4
    node.raw_channel_indices = []
    node._last_pw_check = 0.0
    node._last_reopen_attempt = 0.0
    node._pw_problem = pw_problem
    node._reset_stream_state()
    node.stream = FakeStream(active=True)
    node._check_pipewire = lambda: pw_problem
    return node, logger


def test_watchdog_reopens_stopped_stream_when_pipewire_recovers():
    node, logger = _make_stub_node(pw_problem=None)
    old_stream = node.stream
    node._stream_finished = True
    old_stream.active = False

    opened = []
    def fake_open(announce=False):
        old = node.stream
        node._close_stream()
        node._reset_stream_state()
        s = FakeStream(active=True)
        node.stream = s
        opened.append((announce, old.closed, s))

    node._open_stream = fake_open
    node._watchdog()

    assert len(opened) == 1
    assert old_stream.closed is True
    assert node.stream is opened[0][2]
    assert node._stream_finished is False


def test_watchdog_does_not_reopen_while_pipewire_missing():
    node, _ = _make_stub_node(pw_problem=('device', 'unplugged'))
    node._stream_finished = True
    node.stream.active = False

    opened = []
    node._open_stream = lambda announce=False: opened.append(True)
    node._watchdog()

    assert opened == []
