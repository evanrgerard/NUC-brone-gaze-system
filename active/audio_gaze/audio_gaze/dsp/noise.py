"""DoA-safe noise filtering for GCC-PHAT / SRP-PHAT.

Running a denoiser (RNNoise, spectral subtraction, ...) separately on each raw
mic applies a DIFFERENT time-varying gain to every channel, which shifts the
inter-mic phase GCC-PHAT reads the direction from -- it denoises the audio and
breaks the geometry. Everything here instead produces ONE real, non-negative
weight per frequency bin, applied identically to every mic pair's whitened
cross-spectrum (`gcc_phat(..., weight=...)`): it changes how much each bin
votes in SRP-PHAT, never a bin's phase, so the TDOA geometry stays intact.

- `band_weight`: zero outside the speech band. Below ~300 Hz there is only
  rumble (servo motors, NUC fan, HVAC) and a ~9 cm array sees almost no phase
  difference to measure anyway; above ~4 kHz there is little speech energy.
  Plain PHAT gives all those noise-only bins the same vote as speech bins.
- `NoiseSpectrumTracker`: per-bin noise power learned while the VAD says
  "no speech"; during speech it yields a spectral-subtraction-style SNR
  weight, so bins dominated by stationary noise (e.g. a fan or servo whine
  from the robot's own body) stop outvoting the bins that carry the voice.
- `band_rms`: speech-band energy for the VAD, so low-frequency rumble neither
  trips the VAD nor inflates its noise floor.
"""
import numpy as np


def band_weight(n_fft, fs, low_hz, high_hz):
    """1.0 for rfft bins inside [low_hz, high_hz], 0.0 outside.

    `n_fft` must be the FFT length the weight is applied at -- for
    `gcc_phat` that is `len(sig) + len(refsig)` (it zero-pads to that).
    """
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    return ((freqs >= low_hz) & (freqs <= high_hz)).astype(np.float64)


def band_rms(signal, fs, low_hz, high_hz):
    """RMS of `signal` restricted to [low_hz, high_hz] (via Parseval)."""
    n = signal.shape[0]
    spec = np.fft.rfft(signal)
    power = np.abs(spec) ** 2
    power[1:-1] *= 2.0  # one-sided spectrum: interior bins stand for +/- f
    power *= band_weight(n, fs, low_hz, high_hz)
    return float(np.sqrt(np.sum(power)) / n)


class NoiseSpectrumTracker:
    """Per-bin SNR weight for speech frames, from noise learned in silence.

    The spectrum is the mean over channels, at the zero-padded length
    `gcc_phat` uses (2 * frame length), so the weight lines up bin-for-bin
    with the cross-spectra it multiplies.

    over_subtraction: weight = clip(1 - over_subtraction * noise / power, 0, 1).
        A single frame's power fluctuates around the true noise level, so at
        1.0 pure-noise bins would still keep a sizeable weight about half the
        time; 2.0 zeroes them almost always while a 10 dB SNR speech bin
        still keeps ~0.8.
    """

    def __init__(self, alpha=0.95, over_subtraction=2.0):
        self.alpha = alpha
        self.over_subtraction = over_subtraction
        self.noise_psd = None

    @staticmethod
    def frame_power(frame):
        """Mean-over-channels power spectrum of a (num_samples, num_mics) frame."""
        n_fft = 2 * frame.shape[0]
        spec = np.fft.rfft(frame, n=n_fft, axis=0)
        return np.mean(np.abs(spec) ** 2, axis=1)

    def update(self, frame):
        """Feed a frame the VAD classified as non-speech."""
        power = self.frame_power(frame)
        if self.noise_psd is None or self.noise_psd.shape != power.shape:
            self.noise_psd = power
        else:
            self.noise_psd = self.alpha * self.noise_psd + (1.0 - self.alpha) * power

    def weight(self, frame):
        """Per-bin weight in [0, 1] for a speech frame.

        All ones until a noise estimate exists, i.e. no change from plain PHAT.
        """
        power = self.frame_power(frame)
        if self.noise_psd is None or self.noise_psd.shape != power.shape:
            return np.ones_like(power)
        gain = 1.0 - self.over_subtraction * self.noise_psd / np.maximum(power, 1e-20)
        return np.clip(gain, 0.0, 1.0)
