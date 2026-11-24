#!/usr/bin/env python3
"""Feed the beamformed signal to brone-talk as a PipeWire microphone.

brone-talk (repo brone-talk-nuc, code LOCKED) records with
`arecord --device pipewire` and picks its source through the PIPEWIRE_NODE
environment variable. This node makes that source the directional beam
without touching brone-talk:

    /audio/beamformed --(AGC)--> pacat --> PipeWire sink "brone-beam-sink"
                                             | loopback (20-brone-mic-beam.conf)
                                             v
                                PipeWire source "brone-mic-beam" <-- brone-talk
                                (drop-in: BRONE_INPUT_PIPEWIRE_NODE=brone-mic-beam)

Fallback: while /audio/beamformed is missing (gcc_phat_node / ROS down), the
node forwards the XVF3800 ch0 source (fallback_source, default brone-mic-xvf,
read with parec) instead, so the talk mic never goes silent because of ROS.
ch0 is already AGC'd on-chip, so the AGC is applied to the beam only.

Subscribes:
    /audio/beamformed       (audio_gaze_msgs/BeamformedAudio)
Publishes:
    /audio/talk_input_source (std_msgs/String, latched) -- 'beam' / 'fallback'
                            / 'silence', on every change (rosbag-friendly).

Parameters:
    sample_rate (int, 16000)         -- must match the beam messages
    block_ms (float, 20.0)           -- output block length
    output_sink (str, 'brone-beam-sink')
    fallback_source (str, 'brone-mic-xvf'; '' disables the fallback)
    beam_timeout_sec (float, 0.3)    -- beam older than this -> fallback
    fallback_timeout_sec (float, 0.5)
    max_buffer_ms (float, 300.0)     -- FIFO cap (bounds drift latency)
    switch_prefill_ms (float, 60.0)  -- backlog kept when switching source
    agc_enabled (bool, true), agc_target_rms (0.05), agc_max_gain (4.0),
    agc_gate_rms (0.015)
    pa_latency_ms (int, 60)          -- latency asked from pacat/parec

Requires pacat/parec (pulseaudio-utils; talks to pipewire-pulse on the NUC).
"""
import fcntl
import shutil
import subprocess
import threading
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from std_msgs.msg import String

from audio_gaze_msgs.msg import BeamformedAudio

from .dsp.talk_input import Agc, SampleFifo, SourceSelector

F_SETPIPE_SZ = getattr(fcntl, 'F_SETPIPE_SZ', 1031)  # Linux


class BeamToPipewireNode(Node):

    def __init__(self):
        super().__init__('beam_to_pipewire_node')

        self.declare_parameter('sample_rate', 16000)
        self.declare_parameter('block_ms', 20.0)
        self.declare_parameter('output_sink', 'brone-beam-sink')
        self.declare_parameter('fallback_source', 'brone-mic-xvf')
        self.declare_parameter('beam_timeout_sec', 0.3)
        self.declare_parameter('fallback_timeout_sec', 0.5)
        self.declare_parameter('max_buffer_ms', 300.0)
        self.declare_parameter('switch_prefill_ms', 60.0)
        self.declare_parameter('agc_enabled', True)
        self.declare_parameter('agc_target_rms', 0.05)
        self.declare_parameter('agc_max_gain', 4.0)
        self.declare_parameter('agc_gate_rms', 0.015)
        self.declare_parameter('pa_latency_ms', 60)

        gp = lambda n: self.get_parameter(n).value  # noqa: E731
        self.sample_rate = int(gp('sample_rate'))
        self.block = max(1, int(self.sample_rate * float(gp('block_ms')) / 1000.0))
        self.output_sink = str(gp('output_sink'))
        self.fallback_source = str(gp('fallback_source')).strip()
        self.prefill = int(self.sample_rate * float(gp('switch_prefill_ms')) / 1000.0)
        max_samples = int(self.sample_rate * float(gp('max_buffer_ms')) / 1000.0)
        self.pa_latency_ms = int(gp('pa_latency_ms'))
        self.agc = Agc(target_rms=gp('agc_target_rms'), max_gain=gp('agc_max_gain'),
                       gate_rms=gp('agc_gate_rms')) if gp('agc_enabled') else None

        self.beam_fifo = SampleFifo(max_samples)
        self.fallback_fifo = SampleFifo(max_samples)
        self.selector = SourceSelector(
            beam_timeout_sec=gp('beam_timeout_sec'),
            fallback_timeout_sec=gp('fallback_timeout_sec'),
            enable_fallback=bool(self.fallback_source))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._source = None
        self._rate_warned = False

        for tool in ('pacat',) + (('parec',) if self.fallback_source else ()):
            if shutil.which(tool) is None:
                self.get_logger().error(
                    f'[BEAM-OUT] {tool} tidak ditemukan (sudo apt install pulseaudio-utils).')

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.source_pub = self.create_publisher(String, '/audio/talk_input_source', latched)
        self.create_subscription(BeamformedAudio, '/audio/beamformed', self.beam_callback, 20)

        self._writer = threading.Thread(target=self._writer_loop, name='beam_out', daemon=True)
        self._writer.start()
        if self.fallback_source:
            self._reader = threading.Thread(target=self._fallback_loop, name='beam_fallback',
                                            daemon=True)
            self._reader.start()

        self.get_logger().info(
            f'[BEAM-OUT] /audio/beamformed -> sink {self.output_sink} '
            f'(talk membaca source brone-mic-beam); fallback={self.fallback_source or "off"}, '
            f'AGC={"on" if self.agc else "off"}')

    # --- input: beam (ROS thread) -------------------------------------------
    def beam_callback(self, msg):
        if int(msg.sample_rate) != self.sample_rate:
            if not self._rate_warned:
                self.get_logger().error(
                    f'[BEAM-OUT] sample_rate beam {msg.sample_rate} != {self.sample_rate}; '
                    'frame dibuang. Samakan dengan real_mic_array_node.')
                self._rate_warned = True
            return
        with self._lock:
            self.beam_fifo.push(np.asarray(msg.samples, dtype=np.float32))
            self.selector.last_beam_time = time.monotonic()

    # --- input: fallback ch0 (parec thread) ---------------------------------
    def _fallback_loop(self):
        nbytes = self.block * 4
        cmd = ['parec', f'--device={self.fallback_source}', '--raw', '--format=float32le',
               f'--rate={self.sample_rate}', '--channels=1',
               f'--latency-msec={self.pa_latency_ms}']
        while not self._stop.is_set():
            proc = None
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while not self._stop.is_set():
                    data = proc.stdout.read(nbytes)
                    if not data:
                        break
                    samples = np.frombuffer(data[:len(data) // 4 * 4], dtype='<f4')
                    with self._lock:
                        self.fallback_fifo.push(samples)
                        self.selector.last_fallback_time = time.monotonic()
            except Exception as exc:
                self.get_logger().warn(f'[BEAM-OUT] parec {self.fallback_source} gagal: {exc}')
            finally:
                if proc is not None:
                    proc.kill()
                    proc.wait()
            if not self._stop.is_set():
                self.get_logger().warn(
                    f'[BEAM-OUT] parec {self.fallback_source} berhenti; coba lagi 1 s.')
                self._stop.wait(1.0)

    # --- output (writer thread, clocked) ------------------------------------
    def _open_output(self):
        cmd = ['pacat', '--playback', f'--device={self.output_sink}', '--raw',
               '--format=float32le', f'--rate={self.sample_rate}', '--channels=1',
               f'--latency-msec={self.pa_latency_ms}',
               '--stream-name=brone-beam', '--client-name=beam_to_pipewire_node']
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        # Default pipe buffer (64 KiB) = ~1 s of audio here: if our clock runs
        # slightly faster than PipeWire's, that backlog becomes up to 1 s of
        # extra latency before writes block. Shrink it to ~4 blocks.
        try:
            fcntl.fcntl(proc.stdin.fileno(), F_SETPIPE_SZ, max(4096, self.block * 4 * 4))
        except OSError:
            pass
        return proc

    def _set_source(self, source):
        if source == self._source:
            return
        self.get_logger().info(f'[BEAM-OUT] sumber input talk: {self._source} -> {source}')
        self._source = source
        self.source_pub.publish(String(data=source))

    def _writer_loop(self):
        period = self.block / float(self.sample_rate)
        out = None
        next_t = time.monotonic()
        while not self._stop.is_set():
            if out is None or out.poll() is not None:
                try:
                    out = self._open_output()
                except Exception as exc:
                    self.get_logger().error(f'[BEAM-OUT] pacat gagal start: {exc}')
                    self._stop.wait(1.0)
                    continue
                next_t = time.monotonic()

            now = time.monotonic()
            with self._lock:
                source = self.selector.choose(now)
                if source != self._source:
                    # Drop stale backlog of the newly chosen input; empty the other.
                    if source == 'beam':
                        self.beam_fifo.trim_to(self.prefill)
                        self.fallback_fifo.clear()
                    elif source == 'fallback':
                        self.fallback_fifo.trim_to(self.prefill)
                        self.beam_fifo.clear()
                if source == 'beam':
                    block, _ = self.beam_fifo.pop(self.block)
                    self.fallback_fifo.trim_to(self.prefill)  # keep it fresh for a switch
                elif source == 'fallback':
                    block, _ = self.fallback_fifo.pop(self.block)
                else:
                    block = np.zeros(self.block, dtype=np.float32)
            self._set_source(source)
            if source == 'beam' and self.agc is not None:
                block = self.agc.process(block)

            try:
                out.stdin.write(block.astype('<f4').tobytes())
                out.stdin.flush()
            except (BrokenPipeError, OSError):
                self.get_logger().warn('[BEAM-OUT] pacat putus; start ulang.')
                out = None
                continue

            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elif delay < -0.5:  # fell far behind (suspend/overload): resync clock
                next_t = time.monotonic()
        if out is not None:
            out.kill()

    def destroy_node(self):
        self._stop.set()
        super().destroy_node()


def main(args=None):
    from rclpy.executors import ExternalShutdownException
    rclpy.init(args=args)
    node = BeamToPipewireNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):  # Ctrl+C / SIGTERM
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
