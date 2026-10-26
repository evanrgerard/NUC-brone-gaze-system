"""Offline tests for the DoA-safe noise filtering (audio_gaze.dsp.noise).

The scenario that matters on the robot: a directional, stationary noise
source (fan, servo whine) at least as loud as the voice. Plain PHAT gives
every frequency bin the same vote, so the broadband noise outvotes the few
bins carrying a voiced speech harmonic and SRP-PHAT points at the noise.
"""
from audio_gaze.dsp.beamformer import srp_phat_doa
from audio_gaze.dsp.gcc_phat import fractional_delay, gcc_phat
from audio_gaze.dsp.noise import band_rms, band_weight, NoiseSpectrumTracker
from audio_gaze.dsp.simulate import simulate_plane_wave_frame
import numpy as np
import pytest

FS = 16000.0
SPEED_OF_SOUND = 343.0
MIC_RADIUS = 0.0455
NUM_MICS = 4
FRAME = 1024


def _voiced_speech(num_samples, f0, rng, low_hz=300.0, high_hz=3000.0):
    """Harmonic series at f0 with random phases, like a voiced vowel.

    A vowel's energy sits in its harmonics, unlike the broadband noise burst
    the other DSP tests use as a stand-in for speech.
    """
    t = np.arange(num_samples) / FS
    sig = np.zeros(num_samples)
    k = int(np.ceil(low_hz / f0))
    while k * f0 <= high_hz:
        sig += np.cos(2 * np.pi * k * f0 * t + rng.uniform(0, 2 * np.pi)) / np.sqrt(k)
        k += 1
    return sig / sig.std()


def _angle_err(a, b):
    return abs(((a - b) + 180.0) % 360.0 - 180.0)


def test_gcc_phat_weight_keeps_delay():
    rng = np.random.default_rng(0)
    source = rng.normal(0.0, 1.0, size=4096)
    delayed = fractional_delay(source, 5.25)
    weight = rng.uniform(0.0, 1.0, size=4096 + 1)
    tau, _ = gcc_phat(delayed, source, FS, max_tau=0.01, weight=weight)
    assert tau == pytest.approx(5.25 / FS, abs=1.0 / FS)


def test_band_rms_ignores_out_of_band_rumble():
    t = np.arange(FRAME * 4) / FS
    rumble = 1.0 * np.sin(2 * np.pi * 125.0 * t)  # whole cycles: no leakage
    voice = 0.1 * np.sin(2 * np.pi * 1000.0 * t)
    assert band_rms(rumble, FS, 300.0, 4000.0) < 0.01
    assert band_rms(rumble + voice, FS, 300.0, 4000.0) == pytest.approx(
        0.1 / np.sqrt(2.0), rel=0.05)


def test_noise_tracker_neutral_before_noise_and_zero_on_noise_only():
    rng = np.random.default_rng(1)
    tracker = NoiseSpectrumTracker(alpha=0.9)
    frame = rng.normal(0.0, 1.0, size=(FRAME, NUM_MICS))
    assert np.all(tracker.weight(frame) == 1.0)
    for _ in range(30):
        tracker.update(rng.normal(0.0, 1.0, size=(FRAME, NUM_MICS)))
    weight = tracker.weight(rng.normal(0.0, 1.0, size=(FRAME, NUM_MICS)))
    assert weight.shape == (FRAME + 1,)
    assert np.mean(weight) < 0.1


def test_snr_weighting_finds_voice_despite_louder_directional_noise():
    band = band_weight(2 * FRAME, FS, 300.0, 4000.0)
    plain_hits = weighted_hits = trials = 0
    for seed in range(12):
        rng = np.random.default_rng(seed + 999)
        speech_dir = rng.uniform(-180.0, 180.0)
        noise_dir = speech_dir + rng.uniform(60.0, 300.0)
        noise = simulate_plane_wave_frame(
            rng.normal(0.0, 1.0, size=FRAME * 31), FS, NUM_MICS, MIC_RADIUS,
            noise_dir, SPEED_OF_SOUND, noise_std=0.02, rng=rng)
        tracker = NoiseSpectrumTracker(alpha=0.9)
        for i in range(30):
            tracker.update(noise[i * FRAME:(i + 1) * FRAME])
        speech = _voiced_speech(FRAME, rng.uniform(110.0, 220.0), rng)  # 0 dB SNR
        frame = noise[30 * FRAME:] + simulate_plane_wave_frame(
            speech, FS, NUM_MICS, MIC_RADIUS, speech_dir, SPEED_OF_SOUND, rng=rng)

        plain_deg, _, _, _ = srp_phat_doa(frame, FS, MIC_RADIUS, SPEED_OF_SOUND)
        weighted_deg, _, _, _ = srp_phat_doa(
            frame, FS, MIC_RADIUS, SPEED_OF_SOUND,
            freq_weight=band * tracker.weight(frame))
        trials += 1
        plain_hits += _angle_err(plain_deg, speech_dir) <= 10.0
        weighted_hits += _angle_err(weighted_deg, speech_dir) <= 10.0

    assert plain_hits <= trials // 6, f'plain PHAT found the voice {plain_hits}/{trials}'
    assert weighted_hits >= trials // 2, f'weighted found the voice {weighted_hits}/{trials}'


def test_confidence_accepts_clean_voiced_speech_rejects_independent_noise():
    rng = np.random.default_rng(5)
    for seed in range(8):
        direction = rng.uniform(-180.0, 180.0)
        speech = _voiced_speech(FRAME, rng.uniform(110.0, 220.0), rng)
        frame = simulate_plane_wave_frame(
            speech, FS, NUM_MICS, MIC_RADIUS, direction, SPEED_OF_SOUND,
            noise_std=0.05, rng=rng)
        estimated, confidence, _, _ = srp_phat_doa(frame, FS, MIC_RADIUS, SPEED_OF_SOUND)
        assert _angle_err(estimated, direction) <= 15.0
        assert confidence >= 0.3, f'seed {seed}: clean voiced speech scored {confidence:.2f}'

    noise = rng.normal(0.0, 1.0, size=(FRAME, NUM_MICS))
    _, confidence, _, _ = srp_phat_doa(noise, FS, MIC_RADIUS, SPEED_OF_SOUND)
    assert confidence < 0.15
