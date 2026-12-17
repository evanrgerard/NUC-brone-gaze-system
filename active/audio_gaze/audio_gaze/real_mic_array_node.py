#!/usr/bin/env python3
"""Real multi-channel mic-array capture driver with automatic USB hotplug recovery."""
import os
import queue
import shutil
import subprocess
import time

import numpy as np
import rclpy
import sounddevice as sd
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.node import Node

from audio_gaze_msgs.msg import MicArrayFrame

from .health import HealthReporter

# A block whose peak is below this is treated as digital silence: a dead
# PipeWire source delivers exact zeros, a live mic never does.
ZERO_PEAK = 1e-6


class RealMicArrayNode(Node):

    def __init__(self):
        super().__init__('real_mic_array_node')

        self.declare_parameter('sample_rate', 16000)
        self.declare_parameter('frame_size', 1024)
        self.declare_parameter('num_channels', 2)
        self.declare_parameter(
            'raw_channel_indices', [],
            ParameterDescriptor(dynamic_typing=True))
        self.declare_parameter('input_device', -1)
        self.declare_parameter('input_device_name', '')
        self.declare_parameter('pipewire_node', '')
        self.declare_parameter('no_audio_timeout_sec', 2.0)
        self.declare_parameter('reconnect_interval_sec', 2.0)
        self.declare_parameter('expected_device_substring', 'XVF3800')

        self.sample_rate = int(self.get_parameter('sample_rate').value)
        self.frame_size = int(self.get_parameter('frame_size').value)
        self.num_channels = int(self.get_parameter('num_channels').value)
        self.raw_channel_indices = self._as_int_list(
            self.get_parameter('raw_channel_indices').value)
        input_device = int(self.get_parameter('input_device').value)
        input_device_name = str(self.get_parameter('input_device_name').value).strip()
        if input_device_name:
            input_device = input_device_name
        pipewire_node = str(self.get_parameter('pipewire_node').value).strip()
        if pipewire_node:
            os.environ['PIPEWIRE_NODE'] = pipewire_node

        if self.raw_channel_indices and max(self.raw_channel_indices) >= self.num_channels:
            self.get_logger().error(
                f'raw_channel_indices {self.raw_channel_indices} out of range for a '
                f'{self.num_channels}-channel device stream -- fix the config.')
            raise ValueError('raw_channel_indices out of range')

        self.no_audio_timeout_sec = float(self.get_parameter('no_audio_timeout_sec').value)
        self.reconnect_interval_sec = float(self.get_parameter('reconnect_interval_sec').value)
        self.expected_device_substring = str(
            self.get_parameter('expected_device_substring').value).strip()
        self.pipewire_node = pipewire_node
        self._target_device = input_device
        self.health = HealthReporter(self.get_logger())

        # Written from the PortAudio thread, read by the watchdog timer.
        self._reset_stream_state()
        self._last_pw_check = 0.0
        self._last_reopen_attempt = 0.0
        self._pw_problem = None
        self.stream = None

        if pipewire_node:
            self._pw_problem = self._check_pipewire()
            self.health.report('PIPEWIRE', self._pw_problem)

        self._audio_queue = queue.Queue()
        self.frame_pub = self.create_publisher(MicArrayFrame, '/audio/mic_array_raw', 10)
        timer_period = self.frame_size / float(self.sample_rate)
        self.timer = self.create_timer(timer_period, self._process_queue)

        try:
            self._open_stream(announce=True)
        except Exception as e:
            # Tetap hidup dalam mode degraded agar otomatis pulih saat USB dicolok kembali.
            self._last_reopen_attempt = time.monotonic()
            self.health.report(
                'MIC',
                ('open_failed', f'Menunggu mic siap ({e}); akan mencoba sambung ulang otomatis.'),
            )

        self.watchdog_timer = self.create_timer(1.0, self._watchdog)

    @staticmethod
    def _as_int_list(value):
        if value is None:
            return []
        if isinstance(value, (bytes, bytearray)):
            return [int(b) for b in value]
        return [int(x) for x in value]

    def _reset_stream_state(self):
        self._start_time = time.monotonic()
        self._last_block_time = None
        self._last_nonzero_time = None
        self._first_block_time = None
        self._stream_finished = False
        self._announced_ok = False

    def _resolve_sd_device(self):
        if isinstance(self._target_device, str):
            return self._target_device
        return None if self._target_device < 0 else self._target_device

    def _close_stream(self):
        if self.stream is not None:
            try:
                self.stream.stop()
            except Exception:
                pass
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def _open_stream(self, announce=False):
        device = self._resolve_sd_device()
        self._close_stream()
        self._reset_stream_state()
        try:
            stream = sd.InputStream(
                samplerate=self.sample_rate, channels=self.num_channels, dtype='float32',
                blocksize=self.frame_size, device=device,
                callback=self._audio_callback,
                finished_callback=self._stream_finished_callback)
            stream.start()
            self.stream = stream
        except Exception as e:
            self.get_logger().error(
                f'[MIC GAGAL] Stream audio tidak bisa dibuka: {e}\n'
                'Cek: USB mic terpasang, `pactl list sources short` menampilkan '
                f'{self.pipewire_node or "device-nya"}, dan node ini jalan sebagai '
                'user pemilik PipeWire (bukan sudo/root).'
            )
            raise

        if announce:
            published_channels = len(self.raw_channel_indices) if self.raw_channel_indices \
                else self.num_channels
            channel_note = (
                f', publishing only raw channels {self.raw_channel_indices}'
                if self.raw_channel_indices else ''
            )
            device_label = 'default' if device is None else device
            pw_node = os.environ.get('PIPEWIRE_NODE', '')
            pw_note = f' (PIPEWIRE_NODE={pw_node})' if pw_node else ''
            self.get_logger().info(
                f'Real mic array capture running on device {device_label}{pw_note}'
                f' @ {self.sample_rate} Hz, '
                f'{self.num_channels}-channel stream opened{channel_note} -> '
                f'/audio/mic_array_raw as {published_channels} channel(s).'
            )

    def _attempt_reopen(self, reason):
        now = time.monotonic()
        if now - self._last_reopen_attempt < self.reconnect_interval_sec:
            return False
        self._last_reopen_attempt = now
        self.get_logger().info(f'[MIC] Mencoba membuka ulang stream audio ({reason})...')
        try:
            self._open_stream(announce=False)
            return True
        except Exception:
            return False

    def _audio_callback(self, indata, frames, time_info, status):
        if status:
            self.get_logger().warn(f'Audio input stream status: {status}')
        now = time.monotonic()
        if self._first_block_time is None:
            self._first_block_time = now
        self._last_block_time = now
        if float(np.max(np.abs(indata))) > ZERO_PEAK:
            self._last_nonzero_time = now
        self._audio_queue.put(indata.copy())

    def _stream_finished_callback(self):
        self._stream_finished = True

    def _check_pipewire(self):
        if not os.environ.get('XDG_RUNTIME_DIR'):
            return ('env', 'XDG_RUNTIME_DIR kosong -> proses ini tidak bisa menjangkau '
                           'PipeWire (biasa terjadi lewat SSH/sudo). Jalankan sebagai '
                           'user pemilik PipeWire dan `export XDG_RUNTIME_DIR=/run/user/$(id -u)`.')
        if shutil.which('pactl') is None:
            return None
        try:
            out = subprocess.run(['pactl', 'list', 'sources', 'short'],
                                 capture_output=True, text=True, timeout=3.0)
        except (OSError, subprocess.SubprocessError) as e:
            return ('pactl', f'`pactl` gagal ({e}) -> PipeWire tidak bisa dihubungi.')
        if out.returncode != 0:
            return ('pactl', 'Tidak bisa terhubung ke PipeWire (`pactl list sources short` '
                             f'gagal: {out.stderr.strip()}).')
        sources = out.stdout
        if self.expected_device_substring and self.expected_device_substring not in sources:
            return ('device', f'Mic {self.expected_device_substring} tidak terlihat oleh '
                              'PipeWire (sedang dicabut?). Menunggu dicolok kembali...')
        if self.pipewire_node not in sources:
            return ('loopback', f"Node PipeWire '{self.pipewire_node}' tidak ada. Cek "
                                '~/.config/pipewire/pipewire.conf.d/10-brone-xvf3800.conf.')
        return None

    def _watchdog(self):
        now = time.monotonic()
        t = self.no_audio_timeout_sec
        src = self.pipewire_node or 'device audio'
        last_block, last_nonzero = self._last_block_time, self._last_nonzero_time
        fault = None
        if self.stream is None or self._stream_finished or not self.stream.active:
            fault = ('stopped', f'Stream audio dari {src} berhenti (mic dicabut atau '
                                'PipeWire restart). Menunggu tersambung ulang otomatis...')
        elif last_block is None:
            if now - self._start_time > t:
                fault = ('nodata', f'Belum ada audio sama sekali dari {src} sejak start '
                                   f'({now - self._start_time:.0f}s).')
        elif now - last_block > t:
            fault = ('stalled', f'Audio dari {src} berhenti mengalir '
                                f'({now - last_block:.0f} s tanpa data). Mic dicabut?')
        elif (last_nonzero is None and now - self._first_block_time > t) or \
                (last_nonzero is not None and now - last_nonzero > t):
            fault = ('zeros', f'Audio dari {src} masuk tapi isinya NOL semua -> '
                              'menunggu sumber mic PipeWire pulih & stream dibuka ulang...')

        pending = fault is None and (last_nonzero is None and last_block is not None)
        if not pending:
            self.health.report('MIC', fault, 'audio dari mic mengalir normal')

        if fault is None and last_nonzero is not None and not self._announced_ok:
            self._announced_ok = True
            self.get_logger().info(f'[MIC OK] Audio diterima dari {src}.')

        if self.pipewire_node and (fault is not None or self._pw_problem is not None):
            if fault is not None or now - self._last_pw_check > 10.0:
                if now - self._last_pw_check >= self.reconnect_interval_sec or self._pw_problem is not None:
                    self._last_pw_check = now
                    self._pw_problem = self._check_pipewire()
                    self.health.report('PIPEWIRE', self._pw_problem, 'mic terdeteksi lagi')

        # Auto-recovery saat mic siap kembali setelah dicabut-pasang / stream macet
        if fault is not None and self._pw_problem is None:
            self._attempt_reopen(fault[0])

    def _process_queue(self):
        while not self._audio_queue.empty():
            block = self._audio_queue.get()
            self._publish_frame(block)

    def _publish_frame(self, block: np.ndarray):
        if self.raw_channel_indices:
            block = block[:, self.raw_channel_indices]

        msg = MicArrayFrame()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = 'mic_array_link'
        msg.sample_rate = self.sample_rate
        msg.num_channels = block.shape[1]
        msg.frame_size = block.shape[0]
        msg.data = np.clip(block, -1.0, 1.0).astype(np.float32).reshape(-1).tolist()
        self.frame_pub.publish(msg)

    def destroy_node(self):
        self._close_stream()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = RealMicArrayNode()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
