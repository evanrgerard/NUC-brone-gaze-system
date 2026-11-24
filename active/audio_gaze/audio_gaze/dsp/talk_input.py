"""Pure helpers for beam_to_pipewire_node (no ROS, no audio I/O).

The node turns the bursty /audio/beamformed stream (1024-sample ROS messages,
~15.6 Hz, with transport jitter) into the steady real-time PCM stream that a
PipeWire source needs, and falls back to the XVF3800 ch0 signal whenever the
beam is missing, so brone-talk never goes deaf just because ROS is down.

    SampleFifo      -- accumulate arbitrary-size chunks, pop fixed blocks,
                       bounded so clock drift can't grow latency forever.
    Agc             -- slow automatic gain control for the beam (the raw mics
                       have no on-chip AGC, unlike ch0).
    SourceSelector  -- per output block: 'beam', 'fallback' or 'silence'.
"""
from collections import deque

import numpy as np


class SampleFifo:
    """FIFO of float32 samples with a hard cap (oldest samples are dropped)."""

    def __init__(self, max_samples):
        self.max_samples = int(max_samples)
        self._chunks = deque()
        self._size = 0
        self.dropped = 0

    def __len__(self):
        return self._size

    def push(self, samples):
        samples = np.asarray(samples, dtype=np.float32).ravel()
        if samples.size == 0:
            return
        self._chunks.append(samples)
        self._size += samples.size
        if self._size > self.max_samples:
            self.drop_oldest(self._size - self.max_samples)

    def drop_oldest(self, n):
        n = min(int(n), self._size)
        self.dropped += n
        while n > 0:
            head = self._chunks[0]
            if head.size <= n:
                self._chunks.popleft()
                self._size -= head.size
                n -= head.size
            else:
                self._chunks[0] = head[n:]
                self._size -= n
                n = 0

    def trim_to(self, n):
        """Keep only the newest `n` samples (used when switching source, so a
        stale backlog doesn't add latency)."""
        if self._size > n:
            self.drop_oldest(self._size - n)

    def clear(self):
        self._chunks.clear()
        self._size = 0

    def pop(self, n):
        """Exactly `n` samples; zero-padded at the end on underrun.
        Returns (block, n_real_samples)."""
        out = np.zeros(int(n), dtype=np.float32)
        filled = 0
        while filled < n and self._chunks:
            head = self._chunks[0]
            take = min(head.size, n - filled)
            out[filled:filled + take] = head[:take]
            filled += take
            if take == head.size:
                self._chunks.popleft()
            else:
                self._chunks[0] = head[take:]
            self._size -= take
        return out, filled


class Agc:
    """Block-wise AGC: gain moves toward target_rms / block_rms, quickly down
    (attack) and slowly up (release), never above max_gain, and never rises
    while the block is below gate_rms (so silence/noise isn't pumped up to
    speech level -- that would defeat brone-talk's own energy gate)."""

    def __init__(self, target_rms=0.05, max_gain=4.0, min_gain=0.1,
                 attack=0.5, release=0.05, gate_rms=0.015):
        self.target_rms = float(target_rms)
        self.max_gain = float(max_gain)
        self.min_gain = float(min_gain)
        self.attack = float(attack)
        self.release = float(release)
        self.gate_rms = float(gate_rms)
        self.gain = 1.0

    def process(self, block):
        block = np.asarray(block, dtype=np.float32)
        rms = float(np.sqrt(np.mean(block.astype(np.float64) ** 2))) if block.size else 0.0
        if rms > 1e-9:
            wanted = min(max(self.target_rms / rms, self.min_gain), self.max_gain)
            if wanted < self.gain:
                self.gain += self.attack * (wanted - self.gain)
            elif rms >= self.gate_rms:
                self.gain += self.release * (wanted - self.gain)
        return np.clip(block * self.gain, -0.99, 0.99).astype(np.float32)


class SourceSelector:
    """Pick the talk-input source for one output block.

    beam      -- /audio/beamformed arrived within beam_timeout_sec
    fallback  -- else, the ch0 reader delivered within fallback_timeout_sec
    silence   -- neither (both inputs dead)
    """

    def __init__(self, beam_timeout_sec=0.3, fallback_timeout_sec=0.5, enable_fallback=True):
        self.beam_timeout_sec = float(beam_timeout_sec)
        self.fallback_timeout_sec = float(fallback_timeout_sec)
        self.enable_fallback = bool(enable_fallback)
        self.last_beam_time = None
        self.last_fallback_time = None

    def choose(self, now):
        if self.last_beam_time is not None and now - self.last_beam_time <= self.beam_timeout_sec:
            return 'beam'
        if (self.enable_fallback and self.last_fallback_time is not None
                and now - self.last_fallback_time <= self.fallback_timeout_sec):
            return 'fallback'
        return 'silence'
