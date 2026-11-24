"""Tests for audio_gaze.dsp.talk_input (beam_to_pipewire_node helpers)."""
import numpy as np

from audio_gaze.dsp.talk_input import Agc, SampleFifo, SourceSelector


def test_fifo_pops_exact_blocks_across_chunks():
    f = SampleFifo(max_samples=10_000)
    f.push(np.arange(1024, dtype=np.float32))
    f.push(np.arange(1024, 2048, dtype=np.float32))
    a, na = f.pop(320)
    b, nb = f.pop(1000)
    assert na == 320 and nb == 1000
    np.testing.assert_array_equal(a, np.arange(320))
    np.testing.assert_array_equal(b, np.arange(320, 1320))
    assert len(f) == 2048 - 1320


def test_fifo_underrun_zero_pads():
    f = SampleFifo(max_samples=100)
    f.push(np.ones(30, dtype=np.float32))
    block, n = f.pop(50)
    assert n == 30
    assert block[:30].sum() == 30 and not block[30:].any()
    assert len(f) == 0


def test_fifo_cap_drops_oldest():
    f = SampleFifo(max_samples=100)
    f.push(np.arange(80, dtype=np.float32))
    f.push(np.arange(80, 160, dtype=np.float32))
    assert len(f) == 100 and f.dropped == 60
    block, _ = f.pop(1)
    assert block[0] == 60


def test_fifo_trim_keeps_newest():
    f = SampleFifo(max_samples=1000)
    f.push(np.arange(500, dtype=np.float32))
    f.trim_to(50)
    block, n = f.pop(50)
    assert n == 50 and block[0] == 450


def test_agc_raises_quiet_speech_toward_target_but_capped():
    agc = Agc(target_rms=0.05, max_gain=4.0, gate_rms=0.015, release=0.5)
    speech = 0.02 * np.sqrt(2) * np.sin(np.linspace(0, 200 * np.pi, 320)).astype(np.float32)
    for _ in range(50):
        out = agc.process(speech)
    rms = float(np.sqrt(np.mean(out ** 2)))
    assert 0.045 < rms < 0.055          # 0.02 * 2.5 = target
    agc_cap = Agc(target_rms=0.05, max_gain=4.0, gate_rms=0.0, release=1.0)
    for _ in range(10):
        agc_cap.process(speech * 0.1)   # would need 25x
    assert agc_cap.gain <= 4.0 + 1e-9


def test_agc_does_not_pump_noise_below_gate():
    agc = Agc(target_rms=0.05, max_gain=4.0, gate_rms=0.015, release=1.0)
    noise = np.random.default_rng(0).normal(0, 0.008, 320).astype(np.float32)
    for _ in range(100):
        agc.process(noise)
    assert agc.gain == 1.0


def test_agc_attacks_down_on_loud_input_and_clips():
    agc = Agc(target_rms=0.05, attack=1.0)
    loud = np.full(320, 0.5, dtype=np.float32)
    out = agc.process(loud)
    assert agc.gain < 0.2
    assert np.max(np.abs(out)) <= 0.99


def test_selector_prefers_beam_then_fallback_then_silence():
    s = SourceSelector(beam_timeout_sec=0.3, fallback_timeout_sec=0.5)
    assert s.choose(10.0) == 'silence'
    s.last_fallback_time = 10.0
    assert s.choose(10.1) == 'fallback'
    s.last_beam_time = 10.1
    assert s.choose(10.2) == 'beam'
    assert s.choose(10.45) == 'fallback'   # beam stale, fallback still fresh
    assert s.choose(11.0) == 'silence'


def test_selector_without_fallback():
    s = SourceSelector(enable_fallback=False)
    s.last_fallback_time = 1.0
    assert s.choose(1.0) == 'silence'
