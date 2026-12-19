#!/usr/bin/env python3
"""Real GCC-PHAT + SRP-PHAT beamforming sound-source-localization node.

Subscribes:
    /audio/mic_array_raw   (audio_gaze_msgs/MicArrayFrame)
        Synchronized multi-channel audio, from either a real mic-array
        capture driver or, hardware-free, sim_mic_array_node.

Publishes:
    /audio/cue          (audio_gaze_msgs/AudioCue)       -- same message/topic
                        as mock_audio_node, so algo_gaze's fusion logic needs
                        zero changes to consume real SSL instead of a manual
                        trigger.
    /audio/beamformed   (audio_gaze_msgs/BeamformedAudio) -- optional, the
                        delay-and-sum-enhanced mono signal steered at the
                        estimated direction, or at the gaze target (see
                        steer_source). beam_to_pipewire_node feeds it to
                        brone-talk as the PipeWire source brone-mic-beam.

Subscribes (only when steer_source=target):
    /gaze/target_bearing   (std_msgs/Float32) -- azimuth of the person the
                        gaze node is looking at, AudioCue convention, in the
                        mic frame (brone_gaze_node publishes it).

Per frame:
    1. VAD: RMS energy on the reference channel against an adaptively
       tracked noise floor (so it works across different background noise
       levels, not just a fixed absolute threshold). The energy is measured
       in the speech band only, so servo/fan rumble doesn't trip it.
    2. If speech-like energy is present, SRP-PHAT scans a grid of candidate
       azimuths using GCC-PHAT cross-correlations between every channel and
       the reference channel, weighted by the array's known geometry, and
       picks the best-scoring direction (see audio_gaze.dsp.beamformer).
       Noise filtering happens here, DoA-safe (audio_gaze.dsp.noise): every
       mic pair's cross-spectrum gets the same per-bin weight -- zero outside
       the speech band, and an SNR weight from the noise spectrum learned
       during silence -- instead of denoising each raw channel separately,
       which would shift the inter-mic phase the direction comes from.
    3. Delay-and-sum beamforming steers a real beam at that direction to
       produce the enhanced signal published on /audio/beamformed.

Parameters:
    mic_array_radius_m (float, default 0.07) -- bigger radius = better angular
        resolution = higher SRP-PHAT confidence ceiling (confidence is limited
        by array geometry, not noise level -- a tiny array stays fuzzy about
        direction even with a perfectly clean signal). Must match
        sim_mic_array_node's value when testing in simulation.
    mic_start_angle_deg (float, default 0.0) -- math-convention angle of
        channel 0 in the array's own frame.
    mic_array_yaw_offset_deg (float, default 0.0) -- how the array is
        mounted relative to the robot's forward axis; tune this to calibrate.
    speed_of_sound_mps (float, default 343.0)
    doa_grid_step_deg (float, default 2.0)
    doa_fov_deg (float, default 110.0) -- abaikan DoA di luar ±fov ini
        (derajat dari depan robot). 110 memotong noise dari belakang.
        180 = semua arah diterima.
    vad_snr_threshold_db (float, default 9.0) -- dB above the tracked noise
        floor before a frame is flagged as speech.
    noise_floor_alpha (float, default 0.95) -- smoothing factor for the
        adaptive noise-floor estimate (closer to 1 = slower to adapt); also
        used for the per-bin noise spectrum behind snr_weighting.
    noise_floor_min_dbfs (float, default -70.0) -- hard floor for the
        adaptive noise estimate: it never adapts below this, no matter how
        quiet a "silence" frame looks. Without this, a dropout/underrun frame
        with anomalously tiny RMS can drag the floor towards 0, after which
        any normal ambient sound reads as a huge SNR and is_speech never
        turns off again (confirmed 19 Dec 2026: floor collapsed -71 -> -218
        dBFS in 85s, is_speech flapped every 1-2 frames at confidence ~0.3).
    band_low_hz / band_high_hz (float, default 300.0 / 4000.0) -- speech band
        for the VAD energy and the GCC-PHAT band weight. Set 0.0 and
        sample_rate/2 to get the old full-band behaviour.
    snr_weighting (bool, default true) -- weight GCC-PHAT bins by their SNR
        against the noise spectrum learned while the VAD reports silence.
    min_doa_confidence (float, default 0.3) -- SRP-PHAT frames scoring below
        this are still flagged is_speech (VAD already said so) but reported
        at the last-known-good direction rather than a noisy new one.
        Confidence is the steered-response coherence (see srp_phat_doa):
        ~1 one clean directional source, ~0 diffuse/independent noise.
    noise_floor_warmup_sec (float, default 1.5) -- frames within this long of
        startup never trigger is_speech, no matter their SNR -- they only let
        the adaptive noise floor converge to the real ambient level first.
        Without this, the floor's initial seed value is arbitrary and frames
        right after launch can spuriously read as "speech" against it.
    publish_beamformed_audio (bool, default true)
    steer_source (str, default 'doa') -- where the /audio/beamformed beam
        points. 'doa': the estimated DoA (old behaviour). 'target': the gaze
        target's bearing while it is fresh, else the DoA -- the robot then
        listens to the person it is looking at, not to the loudest source.
        Only the beam changes; /audio/cue stays pure DoA.
    target_bearing_timeout_sec (float, default 0.5) -- a bearing older than
        this counts as "no target" and steering falls back to the DoA.
    no_frames_timeout_sec (float, default 2.0) -- watchdog: how long without
        /audio/mic_array_raw (or with only all-zero frames) before an
        [AUDIO-IN GAGAL] error is logged.
    status_period_sec (float, default 10.0) -- every this many seconds log
        one [AUDIO STATUS] line (frames, % speech, last direction); 0 = off.
"""
import time

import numpy as np
import rclpy
from rclpy.node import Node

from std_msgs.msg import Float32

from audio_gaze_msgs.msg import AudioCue, BeamformedAudio, MicArrayFrame

from .dsp.beamformer import delay_and_sum, srp_phat_doa
from .dsp.noise import band_rms, band_weight, NoiseSpectrumTracker
from .health import HealthReporter


class GccPhatNode(Node):

    def __init__(self):
        super().__init__('gcc_phat_node')

        self.declare_parameter('mic_array_radius_m', 0.07)
        self.declare_parameter('mic_start_angle_deg', 0.0)
        self.declare_parameter('mic_array_yaw_offset_deg', 0.0)
        self.declare_parameter('speed_of_sound_mps', 343.0)
        self.declare_parameter('doa_grid_step_deg', 2.0)
        self.declare_parameter('doa_fov_deg', 110.0)
        self.declare_parameter('vad_snr_threshold_db', 9.0)
        self.declare_parameter('noise_floor_alpha', 0.95)
        self.declare_parameter('noise_floor_min_dbfs', -70.0)
        self.declare_parameter('min_doa_confidence', 0.3)
        self.declare_parameter('noise_floor_warmup_sec', 1.5)
        self.declare_parameter('band_low_hz', 300.0)
        self.declare_parameter('band_high_hz', 4000.0)
        self.declare_parameter('snr_weighting', True)
        self.declare_parameter('publish_beamformed_audio', True)
        self.declare_parameter('steer_source', 'doa')
        self.declare_parameter('target_bearing_timeout_sec', 0.5)
        self.declare_parameter('no_frames_timeout_sec', 2.0)
        self.declare_parameter('status_period_sec', 10.0)

        self.mic_array_radius_m = self.get_parameter('mic_array_radius_m').value
        self.mic_start_angle_deg = self.get_parameter('mic_start_angle_deg').value
        self.mic_array_yaw_offset_deg = self.get_parameter('mic_array_yaw_offset_deg').value
        self.speed_of_sound_mps = self.get_parameter('speed_of_sound_mps').value
        self.doa_grid_step_deg = self.get_parameter('doa_grid_step_deg').value
        self.doa_fov_deg = float(self.get_parameter('doa_fov_deg').value)
        self.vad_snr_threshold_db = self.get_parameter('vad_snr_threshold_db').value
        self.noise_floor_alpha = self.get_parameter('noise_floor_alpha').value
        self.noise_floor_min_dbfs = float(self.get_parameter('noise_floor_min_dbfs').value)
        self.noise_floor_min_rms = 10.0 ** (self.noise_floor_min_dbfs / 20.0)
        self.min_doa_confidence = self.get_parameter('min_doa_confidence').value
        self.noise_floor_warmup_sec = self.get_parameter('noise_floor_warmup_sec').value
        self.band_low_hz = float(self.get_parameter('band_low_hz').value)
        self.band_high_hz = float(self.get_parameter('band_high_hz').value)
        self.snr_weighting = bool(self.get_parameter('snr_weighting').value)
        self.publish_beamformed_audio = self.get_parameter('publish_beamformed_audio').value
        self.steer_source = str(self.get_parameter('steer_source').value)
        self.target_bearing_timeout_sec = float(
            self.get_parameter('target_bearing_timeout_sec').value)
        if self.steer_source not in ('doa', 'target'):
            self.get_logger().error(
                f"steer_source '{self.steer_source}' tidak dikenal -> pakai 'doa'.")
            self.steer_source = 'doa'
        self._target_bearing_deg = None
        self._target_bearing_time = 0.0
        self._steer_mode = None  # 'target' / 'doa', for change-only logging
        self.no_frames_timeout_sec = float(self.get_parameter('no_frames_timeout_sec').value)
        self.status_period_sec = float(self.get_parameter('status_period_sec').value)

        self._noise_floor_rms = 1e-3  # arbitrary seed; converges to the real ambient level below
        self._noise_spectrum = NoiseSpectrumTracker(alpha=self.noise_floor_alpha)
        self._band_weight = None  # built on the first frame (needs frame size + rate)
        self._last_direction_deg = 0.0
        self._start_time = self.get_clock().now()

        self.cue_pub = self.create_publisher(AudioCue, '/audio/cue', 10)
        self.beamformed_pub = self.create_publisher(
            BeamformedAudio, '/audio/beamformed', 10)
        self.frame_sub = self.create_subscription(
            MicArrayFrame, '/audio/mic_array_raw', self.frame_callback, 10)
        if self.publish_beamformed_audio and self.steer_source == 'target':
            self.create_subscription(
                Float32, '/gaze/target_bearing', self.target_bearing_callback, 10)
            self.get_logger().info(
                'Beam steering: gaze target (/gaze/target_bearing), fallback DoA.')

        self.get_logger().info(
            'GCC-PHAT/SRP-PHAT SSL node running, listening on /audio/mic_array_raw. '
            'Feed it real capture-driver frames or run sim_mic_array_node for a '
            'hardware-free test.')

        # --- Watchdog / status ---
        self.health = HealthReporter(self.get_logger())
        self._wd_start = time.monotonic()
        self._last_frame_time = None
        self._last_nonzero_frame_time = None
        self._first_frame_time = None
        self._stat = {'frames': 0, 'speech': 0, 'conf_sum': 0.0}
        self._last_status_time = time.monotonic()
        self.watchdog_timer = self.create_timer(1.0, self._watchdog)

    def frame_callback(self, msg: MicArrayFrame):
        if msg.num_channels < 2:
            self.get_logger().warn(
                f'Need >=2 channels for GCC-PHAT, got {msg.num_channels}. Dropping frame.')
            return

        frame = np.asarray(msg.data, dtype=np.float64).reshape(
            msg.frame_size, msg.num_channels)

        now = time.monotonic()
        if self._first_frame_time is None:
            self._first_frame_time = now
        self._last_frame_time = now
        if frame.size and float(np.max(np.abs(frame))) > 1e-6:
            self._last_nonzero_frame_time = now

        rms = band_rms(frame[:, 0], msg.sample_rate, self.band_low_hz, self.band_high_hz) + 1e-12
        snr_db = 20.0 * np.log10(rms / self._noise_floor_rms)
        warming_up = (self.get_clock().now() - self._start_time).nanoseconds / 1e9 < self.noise_floor_warmup_sec
        is_speech = (not warming_up) and snr_db > self.vad_snr_threshold_db

        if is_speech:
            n_bins = msg.frame_size + 1  # rfft of the 2x zero-padded frame
            if self._band_weight is None or self._band_weight.shape[0] != n_bins:
                self._band_weight = band_weight(
                    2 * msg.frame_size, msg.sample_rate, self.band_low_hz, self.band_high_hz)
            freq_weight = self._band_weight
            if self.snr_weighting:
                freq_weight = freq_weight * self._noise_spectrum.weight(frame)
            direction_deg, confidence, _, _ = srp_phat_doa(
                frame, msg.sample_rate, self.mic_array_radius_m,
                self.speed_of_sound_mps, grid_step_deg=self.doa_grid_step_deg,
                mic_start_angle_deg=self.mic_start_angle_deg,
                yaw_offset_deg=self.mic_array_yaw_offset_deg,
                freq_weight=freq_weight)

            if confidence >= self.min_doa_confidence:
                self._last_direction_deg = direction_deg
            else:
                direction_deg = self._last_direction_deg

            if abs(direction_deg) > self.doa_fov_deg:
                is_speech = False
        else:
            # Only track the noise floor during silence, so a sustained loud
            # voice doesn't get slowly absorbed into the "floor" and stop
            # tripping the VAD.
            # max(..., noise_floor_min_rms): tanpa batas bawah ini, lantai bisa
            # "runtuh" menuju 0 kalau ada frame diam yang RMS-nya kebetulan jauh
            # lebih kecil dari noise fisik mic yang sebenarnya (mis. dropout/
            # underrun capture). Begitu lantai jauh di bawah self-noise mic,
            # SNR suara apapun meledak -> is_speech nyala terus walau diam
            # (lihat analisis SA5 19 Des 2026: lantai -71 -> -218 dBFS dalam 85s,
            # 50% frame gonta-ganti is_speech tiap 1-2 frame, confidence median
            # cuma 0.33, arah lompat-lompat liar -- bukan suara sungguhan).
            self._noise_floor_rms = max(
                self.noise_floor_alpha * self._noise_floor_rms
                + (1.0 - self.noise_floor_alpha) * rms,
                self.noise_floor_min_rms)
            self._noise_spectrum.update(frame)
            direction_deg = 0.0
            confidence = 0.0

        cue = AudioCue()
        cue.header = msg.header
        cue.header.frame_id = 'mic_array_link'
        cue.is_speech = bool(is_speech)
        cue.direction_deg = float(direction_deg) if is_speech else 0.0
        cue.confidence = float(confidence) if is_speech else 0.0
        self.cue_pub.publish(cue)

        self._stat['frames'] += 1
        if is_speech:
            self._stat['speech'] += 1
            self._stat['conf_sum'] += float(confidence)

        if self.publish_beamformed_audio:
            doa_deg = direction_deg if is_speech else self._last_direction_deg
            steer_deg = self._steer_direction(doa_deg)
            enhanced = delay_and_sum(
                frame, msg.sample_rate, self.mic_array_radius_m, steer_deg,
                self.speed_of_sound_mps, mic_start_angle_deg=self.mic_start_angle_deg,
                yaw_offset_deg=self.mic_array_yaw_offset_deg)
            bf = BeamformedAudio()
            bf.header = msg.header
            bf.sample_rate = msg.sample_rate
            bf.direction_deg = float(steer_deg)
            bf.samples = enhanced.tolist()
            self.beamformed_pub.publish(bf)

    def target_bearing_callback(self, msg):
        self._target_bearing_deg = float(msg.data)
        self._target_bearing_time = time.monotonic()

    def _steer_direction(self, doa_deg):
        """Beam direction: the gaze target while fresh (steer_source=target), else the DoA."""
        use_target = (
            self.steer_source == 'target'
            and self._target_bearing_deg is not None
            and time.monotonic() - self._target_bearing_time <= self.target_bearing_timeout_sec)
        mode = 'target' if use_target else 'doa'
        if self.steer_source == 'target' and mode != self._steer_mode:
            self.get_logger().info(f'[BEAM] steering -> {mode}')
        self._steer_mode = mode
        return self._target_bearing_deg if use_target else doa_deg

    def _watchdog(self):
        now = time.monotonic()
        t = self.no_frames_timeout_sec
        last, last_nz = self._last_frame_time, self._last_nonzero_frame_time
        fault = None
        if last is None:
            if now - self._wd_start > t:
                fault = ('nodata', 'Tidak ada /audio/mic_array_raw sejak start -> '
                                   'real_mic_array_node belum jalan / mati / beda '
                                   'ROS_DOMAIN_ID. /audio/cue tidak akan keluar.')
        elif now - last > t:
            fault = ('stalled', f'/audio/mic_array_raw berhenti ({now - last:.0f} s tanpa '
                                'frame). Cek terminal real_mic_array_node.')
        elif (last_nz is None and now - self._first_frame_time > t) or \
                (last_nz is not None and now - last_nz > t):
            fault = ('zeros', 'Frame mic isinya NOL semua -> mic tidak tersambung; '
                              'robot tidak akan pernah mendengar suara.')
        # Data just started but no non-zero sample yet: undecided, keep state.
        pending = fault is None and (
            last_nz is None and last is not None)
        if not pending:
            self.health.report('AUDIO-IN', fault, 'frame mic diterima normal')

        if self.status_period_sec > 0 and now - self._last_status_time >= self.status_period_sec:
            st = self._stat
            if st['frames']:
                pct = 100.0 * st['speech'] / st['frames']
                conf = st['conf_sum'] / st['speech'] if st['speech'] else 0.0
                self.get_logger().info(
                    f'[AUDIO STATUS] {st["frames"]} frame/{self.status_period_sec:.0f}s, '
                    f'speech {pct:.0f}%, conf rata2 {conf:.2f}, '
                    f'arah terakhir {self._last_direction_deg:+.0f} deg, '
                    f'noise floor {20 * np.log10(self._noise_floor_rms + 1e-12):.0f} dBFS')
            self._stat = {'frames': 0, 'speech': 0, 'conf_sum': 0.0}
            self._last_status_time = now


def main(args=None):
    rclpy.init(args=args)
    node = GccPhatNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
