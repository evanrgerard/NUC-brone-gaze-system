#!/home/brone-ub/ros_venv/bin/python3
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image, JointState
from std_msgs.msg import Header, Bool, String
from std_msgs.msg import Float64  # [SIM] Webots head commands
from std_msgs.msg import Float32  # [TALK] /gaze/target_bearing
from cv_bridge import CvBridge
import cv2
import json
import mediapipe as mp
import numpy as np
from ultralytics import YOLO
import skfuzzy as fuzz
from skfuzzy import control as ctrl
from collections import deque
import os
import time
import math
import subprocess # Ditambahkan untuk kontrol kamera
from datetime import datetime
from ament_index_python.packages import get_package_share_directory
from rclpy.qos import QoSProfile, DurabilityPolicy
from rclpy.time import Time

# Import Message Types
from geometry_msgs.msg import Point
from op3_ball_detector_msgs.msg import CircleSetStamped
from robotis_controller_msgs.srv import SetModule

# [SMOOTH] Profil gerak kepala (motion_profile=smooth). Modul pure-Python di
# folder yang sama; diinstall berdampingan lewat CMakeLists.
from head_motion import HeadMotion, PoseHistory, offset_angle, vfov_from_hfov

# [HYST] Pemilihan target dengan hysteresis (opsional, default mati).
# Modul pure-Python di folder yang sama; diinstall lewat CMakeLists.
from target_selector import TargetSelector

# [SEARCH] Pencarian suara dengan arah terkunci + dwell (opsional, default mati).
from audio_search import AudioSearch

# --- [AUDIO] Optional audio cue message (package: audio_gaze_msgs) ---
# If audio_gaze_msgs is not built on this machine, the node still starts and
# runs exactly as the visual-only Baseline.
try:
    from audio_gaze_msgs.msg import AudioCue
    AUDIO_MSGS_AVAILABLE = True
except ImportError:
    AudioCue = None
    AUDIO_MSGS_AVAILABLE = False

# --- Konfigurasi Visualisasi ---
PRIORITY_COLORS = [(0, 255, 0), (0, 255, 255), (255, 255, 0), (0, 165, 255)]
DEFAULT_COLOR = (200, 200, 200)

mp_drawing = mp.solutions.drawing_utils
mp_holistic = mp.solutions.holistic
mp_pose = mp.solutions.pose

class FuzzyGazeNode(Node):

    def __init__(self):
        super().__init__('algo_gaze_node')
        self.get_logger().info('Fuzzy Gaze Node: AGGRESSIVE MODE + STRONG NODDING + BRIO WIDE FOV.')

        # --- [SIM] Simulation switch (default False = real robot, unchanged) ---
        # True: skip Brio setup, accept a zero start pose, publish Webots
        # Float64 head commands, and use the commanded pan as head direction.
        self.declare_parameter('simulation_mode', False)
        self.simulation_mode = self.get_parameter('simulation_mode').value

        # --- [BARU] Setup Kamera Brio FOV ---
        if not self.simulation_mode:
            self.setup_logitech_brio_fov()
        else:
            self.get_logger().info('[SIM] Melewati setup kamera Brio (v4l2).')

        # --- [BARU] Parameter Brightness Visualisasi (Untuk RQT) ---
        # Default ditingkatkan ke 60 agar lebih terang di RQT
        self.declare_parameter('viz_brightness', 60)
        self.viz_brightness = self.get_parameter('viz_brightness').value

        # --- Load Model YOLO ---
        self.declare_parameter('yolo_model_path', 'yolo11s.pt')
        # [SIM] Pass an absolute path with -p yolo_model_path:=/abs/path/yolo11s.pt;
        # otherwise the original NUC location is used (unchanged behaviour).
        yolo_param = self.get_parameter('yolo_model_path').value
        if os.path.isabs(yolo_param):
            yolo_model_path = yolo_param
        else:
            yolo_model_path = '/home/brone-ub/robotis_ws/src/algo_gaze/algo_gaze/models/yolo11s.pt'

        # [SIM] Detection threshold (0.5 = original). Webots' CGI people may need lower.
        self.declare_parameter('yolo_conf_threshold', 0.5)
        self.yolo_conf_threshold = self.get_parameter('yolo_conf_threshold').value

        # [PROFILING] Vision workload knobs, both default to original behaviour.
        self.declare_parameter('mediapipe_refine_landmarks', True)
        self.mediapipe_refine_landmarks = self.get_parameter('mediapipe_refine_landmarks').value
        self.declare_parameter('process_every_n_frames', 2)
        self.process_every_n_frames = self.get_parameter('process_every_n_frames').value

        if not os.path.exists(yolo_model_path):
            self.get_logger().error(f'File model tidak ditemukan: {yolo_model_path}')
            raise FileNotFoundError()

        # --- Inisialisasi AI ---
        self.yolo_model = YOLO(yolo_model_path)
        self.holistic = mp_holistic.Holistic(
            refine_face_landmarks=self.mediapipe_refine_landmarks,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.bridge = CvBridge()
        self.fis_controller = self.create_fuzzy_controller()

        # --- Variabel Logic ---
        self.person_histories = {}
        self.score_history = {}
        self.alpha_score = 0.2
        self.current_target_id = None
        self.last_target_switch_time = 0.0
        self.min_switch_delay = 1.0

        # --- [HYST] Hysteresis pemilihan target (FIS dan skornya tidak diubah) ---
        # hysteresis_enabled=false (default) -> skor tertinggi langsung menang,
        #   identik dengan perilaku lama.
        # true -> target lama dipertahankan sampai penantang unggul lebih dari
        #   hysteresis_delta (satuan skor FIS, rentang output ~0.07-0.51) secara
        #   terus-menerus selama hysteresis_hold_sec detik. Target yang hilang
        #   dari kamera tetap langsung diganti.
        self.declare_parameter('hysteresis_enabled', False)
        # dynamic_typing: `-p hysteresis_hold_sec:=1` (int) must not crash the node
        from rcl_interfaces.msg import ParameterDescriptor
        self.declare_parameter('hysteresis_delta', 0.0, ParameterDescriptor(dynamic_typing=True))
        self.declare_parameter('hysteresis_hold_sec', 0.0, ParameterDescriptor(dynamic_typing=True))
        self.target_selector = TargetSelector(
            enabled=bool(self.get_parameter('hysteresis_enabled').value),
            delta=float(self.get_parameter('hysteresis_delta').value),
            hold_sec=float(self.get_parameter('hysteresis_hold_sec').value))
        self.get_logger().info(
            f"[HYST] hysteresis_enabled={self.target_selector.enabled}, "
            f"delta={self.target_selector.delta}, hold_sec={self.target_selector.hold_sec}")

        # --- Variabel Nodding (Posisi Stabil) ---
        self.is_nodding = False
        self.nod_start_time = 0.0
        self.nod_base_tilt = 0.0
        self.stable_start_time = 0.0
        self.is_stable_now = False
        self.has_nodded_for_target = False
        self.last_target_id_check = None

        # [TUNING: HIGH RESPONSE]
        self.tracking_start_time = 0.0
        self.ramp_duration = 0.3
        self.servo_alpha = 0.30   # Dikembalikan ke asli untuk C++ module
        self.target_pan = 0.0
        self.target_tilt = 0.0

        # --- Variabel Servo ---
        self.current_pan = 0.0
        self.current_tilt = 0.0
        self.actual_pan = 0.0
        self.actual_tilt = 0.0
        self.is_initialized = False
        self.tilt_center = 0.0  # Akan diisi saat sinkronisasi dari motor
        self.tilt_range_up = 0.35   # Dilonggarkan agar robot BISA melihat wajah pengguna (sekitar 20 derajat)
        self.tilt_range_down = 0.8  # Sangat longgar: Robot bebas menunduk ke bawah
        # Batas menoleh (pan) absolut, kiri = kanan. Dulu tetap 1.4 rad (80.2 deg).
        # Modul C++ op3_head_control_module memotong lagi di max_angle_ head_pan
        # (diubah 85 -> 90 deg di robotis_ws supaya 90 benar-benar tercapai).
        from rcl_interfaces.msg import ParameterDescriptor as _PD
        self.declare_parameter('pan_limit_deg', 90.0, _PD(dynamic_typing=True))
        self.pan_limit = math.radians(float(self.get_parameter('pan_limit_deg').value))

        # Input Smoothing
        self.prev_norm_x = 0.0
        self.prev_norm_y = 0.0
        self.prev_norm_z = 0.0
        self.alpha_coord = 0.15

        # --- ARAH SERVO ---
        self.pan_dir = -1
        self.tilt_dir = -1    # Arah kebalikan: Wajah di bawah layar (positif) = motor harus menunduk (negatif)

        # --- VARIABEL PEREKAMAN DATA ---
        self.is_recording = False
        self.rec_start_time = 0.0
        self.last_shift_time_ms = 0.0
        self.frame_center_x = 160
        self.frame_center_y = 120
        self.pixel_deadband = 16

        # Frame Skipping (process_every_n_frames declared as a parameter above)
        self.frame_count = 0

        # --- Komunikasi ROS 2 ---
        from rclpy.qos import ReliabilityPolicy, HistoryPolicy

        qos_profile_cam = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=1
        )

        self.image_subscription = self.create_subscription(
            Image, '/image_raw', self.image_callback, qos_profile_cam)

        self.trigger_sub = self.create_subscription(
            Bool, '/experiment/trigger', self.trigger_callback, 10)

        self.gaze_metrics_pub = self.create_publisher(
            String, '/experiment/gaze_metrics', 10)

        qos_profile = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)

        self.image_publisher = self.create_publisher(
            Image, '/gaze_model/annotated_image', qos_profile)

        self.center_pub_ = self.create_publisher(
            CircleSetStamped,
            '/ball_detector_node/circle_set',
            10)

        self.head_pub = self.create_publisher(
            JointState,
            '/robotis/head_control/set_joint_states',
            10)

        # Publisher offset untuk tracking real-time (moving_time=0.1s di C++ module)
        self.head_offset_pub = self.create_publisher(
            JointState,
            '/robotis/head_control/set_joint_states_offset',
            10)

        self.joint_sub = self.create_subscription(
            JointState,
            '/robotis/present_joint_states',
            self.joint_state_callback,
            10)

        self.set_module_client = self.create_client(SetModule, '/robotis/set_present_ctrl_modules')

        self.direct_pub = self.create_publisher(
            JointState,
            '/robotis/set_joint_states',
            10)

        # --- [AUDIO] Experimental condition switch ---
        # audio_mode:
        #   'off'           -> Baseline. Behaviour identical to the visual-only node.
        #   'fusion'        -> audio DoA can flag a visible person as speaking.
        #   'fusion_search' -> fusion + head pans toward unmatched (off-camera) speech.
        # mic_mount:
        #   'body' -> mic array fixed to the torso; DoA is in the body frame.
        #   'head' -> mic array moves with the head; DoA is in the camera frame.
        self.declare_parameter('audio_mode', 'off')
        self.declare_parameter('mic_mount', 'body')
        self.declare_parameter('camera_hfov_deg', 78.0)  # MEASURE the real horizontal FOV
        self.declare_parameter('audio_match_tolerance_deg', 15.0)
        # [CONF] gcc_phat_node tetap mengirim is_speech=true saat keyakinan arah
        #   < min_doa_confidence, tetapi dengan ARAH TERAKHIR yang baik (bukan arah
        #   frame ini). 0.0 (default) = perilaku lama: cue itu tetap dipakai.
        #   > 0 -> cue dengan confidence di bawah nilai ini diabaikan (tidak
        #   dicocokkan, tidak memicu pencarian). Samakan dengan min_doa_confidence
        #   di real_audio_params.yaml (0.3) supaya arah "warisan" tidak dipakai.
        self.declare_parameter('audio_min_confidence', 0.0, ParameterDescriptor(dynamic_typing=True))
        self.declare_parameter('audio_cue_timeout_sec', 0.5)
        self.declare_parameter('audio_search_gain', 0.08)
        # [SEARCH] audio_search_dwell_sec = 0 (default) -> perilaku lama: kepala
        #   mengikuti cue tiap frame dan berhenti saat cue basi. > 0 -> arah suara
        #   DIKUNCI; kepala menuju ke sana (cue baru/jeda bicara diabaikan), lalu
        #   diam dwell_sec detik menunggu orang dalam audio_match_tolerance_deg.
        #   Orang ketemu -> tracking biasa. Waktu habis -> mendengarkan lagi.
        #   Sampai = |kepala - arah| <= arrive_tol_deg, atau turn_timeout_sec habis.
        self.declare_parameter('audio_search_dwell_sec', 0.0, ParameterDescriptor(dynamic_typing=True))
        self.declare_parameter('audio_search_turn_timeout_sec', 10.0, ParameterDescriptor(dynamic_typing=True))
        self.declare_parameter('audio_search_arrive_tol_deg', 5.0, ParameterDescriptor(dynamic_typing=True))
        # [SEARCH] Menunggu berbasis SUDUT: > 0 -> setelah sampai, kepala menyapu
        #   lock-S -> lock+S -> lock lalu selesai (dwell_sec tidak dipakai).
        self.declare_parameter('audio_search_sweep_deg', 0.0, ParameterDescriptor(dynamic_typing=True))
        # [SEARCH] Interupsi (hanya berlaku bila pencarian terkunci aktif):
        #   interrupt_speaker: orang terlihat yang suaranya cocok, jauh dari arah
        #     kunci -> pencarian dilepas, FIS/tracking biasa yang memilih.
        #   relock_deg/sec: suara tak-cocok dari arah lain (> relock_deg dari
        #     arah kunci) selama relock_sec -> kunci arah baru. relock_deg=0 -> mati.
        self.declare_parameter('audio_search_interrupt_speaker', True)
        self.declare_parameter('audio_search_relock_deg', 30.0, ParameterDescriptor(dynamic_typing=True))
        self.declare_parameter('audio_search_relock_sec', 0.5, ParameterDescriptor(dynamic_typing=True))

        self.audio_mode = self.get_parameter('audio_mode').value
        self.mic_mount = self.get_parameter('mic_mount').value
        self.camera_hfov_deg = self.get_parameter('camera_hfov_deg').value
        self.audio_match_tolerance_deg = self.get_parameter('audio_match_tolerance_deg').value
        self.audio_min_confidence = float(self.get_parameter('audio_min_confidence').value)
        self.audio_low_conf_dropped = 0   # [CONF] jumlah cue bicara yang diabaikan
        if self.audio_min_confidence > 0 and self.audio_mode != 'off':
            self.get_logger().info(
                f'[CONF] Cue suara dengan confidence < {self.audio_min_confidence:.2f} diabaikan.')
        self.audio_cue_timeout_sec = self.get_parameter('audio_cue_timeout_sec').value
        self.audio_search_gain = self.get_parameter('audio_search_gain').value

        if self.audio_mode not in ('off', 'fusion', 'fusion_search'):
            self.get_logger().error(f"audio_mode '{self.audio_mode}' tidak dikenal -> pakai 'off'.")
            self.audio_mode = 'off'
        if self.mic_mount not in ('body', 'head'):
            self.get_logger().error(f"mic_mount '{self.mic_mount}' tidak dikenal -> pakai 'body'.")
            self.mic_mount = 'body'
        if self.audio_mode != 'off' and not AUDIO_MSGS_AVAILABLE:
            self.get_logger().error("audio_gaze_msgs tidak ditemukan -> audio_mode dipaksa 'off' (Baseline).")
            self.audio_mode = 'off'

        self.latest_audio_cue = None
        self.latest_audio_cue_time = 0.0
        self.audio_search_active = False
        self.audio_search = AudioSearch(
            dwell_sec=self.get_parameter('audio_search_dwell_sec').value,
            turn_timeout_sec=self.get_parameter('audio_search_turn_timeout_sec').value,
            arrive_tol_deg=self.get_parameter('audio_search_arrive_tol_deg').value,
            match_tol_deg=self.audio_match_tolerance_deg,
            max_az_deg=math.degrees(self.pan_limit),
            sweep_deg=self.get_parameter('audio_search_sweep_deg').value,
            interrupt_speaker=self.get_parameter('audio_search_interrupt_speaker').value,
            relock_deg=self.get_parameter('audio_search_relock_deg').value,
            relock_sec=self.get_parameter('audio_search_relock_sec').value)
        if self.audio_search.enabled and self.audio_mode == 'fusion_search':
            a = self.audio_search
            wait = (f'sapuan +-{a.sweep_deg:.0f} deg' if a.sweep_deg > 0
                    else f'dwell {a.dwell_sec:.2f} s')
            self.get_logger().info(
                f'[SEARCH] Arah terkunci: {wait}, turn timeout {a.turn_timeout_sec:.1f} s, '
                f'toleransi sampai {a.arrive_tol_deg:.1f} deg; interupsi: pembicara terlihat '
                f'{"ON" if a.interrupt_speaker else "OFF"}, kunci ulang '
                + (f'> {a.relock_deg:.0f} deg selama {a.relock_sec:.1f} s.' if a.relock_deg > 0 else 'OFF.'))

        if self.audio_mode != 'off':
            self.audio_sub = self.create_subscription(
                AudioCue, '/audio/cue', self.audio_callback, 10)

        self.get_logger().info(
            f"[AUDIO] audio_mode={self.audio_mode}, mic_mount={self.mic_mount}, "
            f"hfov={self.camera_hfov_deg} deg, tol={self.audio_match_tolerance_deg} deg")

        # --- [TALK] Sinkronisasi dengan brone-talk (via talk_bridge_node) ---
        # talk_sync=false (default) -> perilaku identik dengan sebelumnya.
        # talk_sync=true:
        #   * /audio/cue diabaikan selama /brone/talk/speaking=true, supaya
        #     kepala tidak menoleh ke suara speaker robot sendiri (mic mentah
        #     XVF3800 tidak di-AEC, speaker USB bukan referensi AEC chip).
        #   * talk_lock_target: selama percakapan aktif (/brone/talk/active),
        #     target yang sedang ditatap dipertahankan selama masih terlihat.
        # Sinyal yang basi (> talk_signal_timeout_sec, mis. bridge mati)
        # dianggap false -> fallback ke perilaku normal, bukan "bisu" permanen.
        # /gaze/target_bearing (Float32, deg, konvensi AudioCue/frame mic)
        # selalu dipublish saat ada target; dipakai gcc_phat_node untuk
        # mengarahkan beam ke orang yang ditatap (steer_source=target).
        self.declare_parameter('talk_sync', False)
        self.declare_parameter('talk_lock_target', True)
        self.declare_parameter('talk_signal_timeout_sec', 1.0)
        self.declare_parameter('publish_target_bearing', True)
        self.talk_sync = bool(self.get_parameter('talk_sync').value)
        self.talk_lock_target = bool(self.get_parameter('talk_lock_target').value)
        self.talk_signal_timeout_sec = float(self.get_parameter('talk_signal_timeout_sec').value)
        self.publish_target_bearing = bool(self.get_parameter('publish_target_bearing').value)

        self._talk_speaking = False
        self._talk_speaking_time = 0.0
        self._talk_active = False
        self._talk_active_time = 0.0
        if self.talk_sync:
            self.create_subscription(Bool, '/brone/talk/speaking', self.talk_speaking_callback, 10)
            self.create_subscription(Bool, '/brone/talk/active', self.talk_active_callback, 10)
        self.target_bearing_pub = self.create_publisher(Float32, '/gaze/target_bearing', 10)
        self.get_logger().info(
            f"[TALK] talk_sync={self.talk_sync}, lock_target={self.talk_lock_target}, "
            f"publish_target_bearing={self.publish_target_bearing}")

        # --- [SIM] Webots head controller expects one Float64 topic per joint ---
        if self.simulation_mode:
            self.sim_pan_pub = self.create_publisher(Float64, '/robotis_op3/head_pan_position/command', 10)
            self.sim_tilt_pub = self.create_publisher(Float64, '/robotis_op3/head_tilt_position/command', 10)
            self.get_logger().info('[SIM] SIMULATION MODE aktif: perintah kepala juga dikirim ke Webots.')

        # --- [SMOOTH] Pilihan cara menggerakkan kepala ---
        # motion_profile:
        #   'legacy' (default) -> perilaku lama, identik: langkah P kecil per
        #                         frame + EMA, absolut ke head_control_module.
        #   'smooth'           -> vision hanya menentukan GOAL sudut (posisi
        #                         wajah dikonversi ke sudut lewat FOV kamera,
        #                         memakai pose kepala saat frame diambil);
        #                         timer smooth_rate_hz menjalankan profil
        #                         kecepatan: akselerasi cepat, kecepatan
        #                         maksimum, lalu pengereman halus + pendaratan
        #                         eksponensial (lihat head_motion.py).
        # smooth_output:
        #   'offset'   (default) -> /robotis/head_control/set_joint_states_offset
        #                           (trajektori C++ 0.1 s), offset dihitung dari
        #                           /robotis/goal_joint_states supaya tidak drift.
        #   'absolute'           -> set_joint_states (trajektori C++ min. 1.0 s:
        #                           lambat, hanya berguna jika C++ diubah).
        self.declare_parameter('motion_profile', 'legacy')
        self.declare_parameter('smooth_output', 'offset')
        self.declare_parameter('smooth_rate_hz', 50.0)
        self.declare_parameter('smooth_max_speed_dps', 120.0)   # kecepatan jelajah
        self.declare_parameter('smooth_accel_dps2', 600.0)      # akselerasi awal (start)
        self.declare_parameter('smooth_decel_dps2', 250.0)      # pengereman (makin kecil = makin halus di akhir)
        self.declare_parameter('smooth_brake_dps2', 900.0)      # batas pengereman saat goal berbalik
        self.declare_parameter('smooth_landing_gain', 8.0)      # 1/s; pendaratan eksponensial tau = 1/gain
        self.declare_parameter('smooth_goal_gain', 0.9)         # <1 = sedikit undershoot, cegah overshoot
        self.declare_parameter('smooth_coord_alpha', 0.6)       # EMA koordinat wajah (legacy: 0.15)
        self.declare_parameter('camera_vfov_deg', 0.0)          # 0 = hitung dari hfov + rasio 4:3

        self.motion_profile = self.get_parameter('motion_profile').value
        self.smooth_output = self.get_parameter('smooth_output').value
        if self.motion_profile not in ('legacy', 'smooth'):
            self.get_logger().error(f"motion_profile '{self.motion_profile}' tidak dikenal -> pakai 'legacy'.")
            self.motion_profile = 'legacy'
        if self.smooth_output not in ('offset', 'absolute'):
            self.get_logger().error(f"smooth_output '{self.smooth_output}' tidak dikenal -> pakai 'offset'.")
            self.smooth_output = 'offset'
        self.smooth_goal_gain = float(self.get_parameter('smooth_goal_gain').value)
        self.smooth_coord_alpha = float(self.get_parameter('smooth_coord_alpha').value)
        self.camera_vfov_deg = float(self.get_parameter('camera_vfov_deg').value) \
            or vfov_from_hfov(self.camera_hfov_deg, 320, 240)

        self.motion = None
        self._nod_phase = 0
        if self.motion_profile == 'smooth':
            d = math.radians
            self.motion = HeadMotion(
                v_max=d(self.get_parameter('smooth_max_speed_dps').value),
                a_acc=d(self.get_parameter('smooth_accel_dps2').value),
                a_dec=d(self.get_parameter('smooth_decel_dps2').value),
                a_brake=d(self.get_parameter('smooth_brake_dps2').value),
                k_land=float(self.get_parameter('smooth_landing_gain').value))
            self._pose_hist = PoseHistory(max_age=2.0)
            self._goal_joint = None          # (pan, tilt) dari /robotis/goal_joint_states
            self._goal_joint_warned = False
            self._smooth_last_tick = None
            self._smooth_sent = None
            if self.smooth_output == 'offset' and not self.simulation_mode:
                self.create_subscription(
                    JointState, '/robotis/goal_joint_states', self.goal_joint_callback, 10)
            rate = float(self.get_parameter('smooth_rate_hz').value)
            self.smooth_timer = self.create_timer(1.0 / rate, self.smooth_motion_tick)
        self.get_logger().info(
            f"[SMOOTH] motion_profile={self.motion_profile}"
            + (f", output={self.smooth_output}, vfov={self.camera_vfov_deg:.1f} deg"
               if self.motion is not None else ''))

        # --- [HEALTH] Watchdog: log-only, never moves the head or changes
        # tracking. Each failure that would otherwise leave the robot silently
        # doing nothing gets a loud, repeated [X GAGAL] line, and an [X OK]
        # line when it recovers.
        self._hc_start = time.time()
        self._hc_last_image_time = None
        self._hc_last_joint_time = None
        self._hc_joint_nonzero = False
        self._hc_faults = {}  # name -> (key, last_logged)
        self.health_timer = self.create_timer(1.0, self.health_check)

    # --- [MODIFIKASI] Fungsi Setup Kamera Logitech Brio Lebih Agresif ---
    def setup_logitech_brio_fov(self):
        """Mengatur FOV kamera Logitech Brio ke mode Wide & Reset Posisi"""
        try:
            # Kamera tertancap di NUC. Kita atur manual exposure untuk menghindari backlight/harsh lighting.
            commands = [
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=zoom_absolute=1'],
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=pan_absolute=0'],
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=tilt_absolute=0'],
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=focus_auto=0'], # Matikan auto focus
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=exposure_auto=1'], # 1 = Manual Exposure
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=exposure_absolute=150'], # Atur nilai manual (ubah jika masih gelap/terang)
                ['v4l2-ctl', '-d', '/dev/video0', '--set-ctrl=backlight_compensation=0'] # Matikan agar tidak harsh
            ]

            self.get_logger().info("Setup Kamera Brio: Mengatur Manual Exposure & Reset Pan/Tilt...")

            for cmd in commands:
                subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=1.0
                )
            self.get_logger().info("Setup Kamera Brio Selesai.")
        except Exception as e:
            self.get_logger().warn(f"Gagal setup kamera: {e}")

    # --- Callback Pemicu Rekaman ---
    def trigger_callback(self, msg):
        if msg.data and not self.is_recording:
            self.is_recording = True
            self.rec_start_time = time.time()
            self.get_logger().warn(">>> DATA RECORDING STARTED (Publishing to /experiment/gaze_metrics) <<<")
        elif not msg.data and self.is_recording:
            self.is_recording = False
            self.get_logger().warn(">>> DATA RECORDING STOPPED <<<")

    # --- [AUDIO] Audio cue input ---
    def audio_callback(self, msg):
        self.latest_audio_cue = msg
        self.latest_audio_cue_time = time.time()

    def get_active_audio_cue(self):
        """Latest AudioCue if it is speech and not stale, else None.
        Always None in Baseline (no subscription exists)."""
        if self.audio_mode == 'off' or self.latest_audio_cue is None:
            return None
        if not self.latest_audio_cue.is_speech:
            return None
        if time.time() - self.latest_audio_cue_time > self.audio_cue_timeout_sec:
            return None
        if self.latest_audio_cue.confidence < self.audio_min_confidence:
            # [CONF] arah frame ini tidak dipercaya (arahnya hanya warisan)
            self.audio_low_conf_dropped += 1
            return None
        if self.talk_speaking_now():
            # [TALK] Robot sedang bicara: suara ini hampir pasti speaker sendiri.
            return None
        return self.latest_audio_cue

    # --- [TALK] Sinyal dari talk_bridge_node ---
    def talk_speaking_callback(self, msg):
        self._talk_speaking = bool(msg.data)
        self._talk_speaking_time = time.time()

    def talk_active_callback(self, msg):
        self._talk_active = bool(msg.data)
        self._talk_active_time = time.time()

    def talk_speaking_now(self):
        return (self.talk_sync and self._talk_speaking
                and time.time() - self._talk_speaking_time <= self.talk_signal_timeout_sec)

    def talk_active_now(self):
        return (self.talk_sync and self._talk_active
                and time.time() - self._talk_active_time <= self.talk_signal_timeout_sec)

    # --- [AUDIO] Angle helpers ---
    # Convention everywhere (same as AudioCue.direction_deg):
    #   0 = straight ahead, negative = left, positive = right.
    # Pan sign on this robot: negative pan = head turned RIGHT
    # (see pan_dir = -1 in track_face_smooth), so head direction = -degrees(pan).
    def head_azimuth_deg(self):
        """Where the head physically points, in the body frame (measured, not commanded)."""
        # [SIM] Webots may not stream present_joint_states while moving, so use
        # the commanded pan there (position servos track it closely).
        pan = self.current_pan if self.simulation_mode else self.actual_pan
        return -math.degrees(pan)

    def camera_azimuth_deg(self, person_center_x, frame_width):
        """Person's horizontal angle relative to the camera centre (linear FOV mapping)."""
        norm_offset = (person_center_x - (frame_width / 2.0)) / (frame_width / 2.0)  # -1..1
        return norm_offset * (self.camera_hfov_deg / 2.0)

    def person_azimuth_deg(self, person_center_x, frame_width):
        """Person's angle expressed in the SAME frame as the audio DoA.
        Body-mounted mic: add where the head is pointing (fixes the frame
        mismatch when the head is not centred). Head-mounted mic: camera
        frame already matches."""
        cam_deg = self.camera_azimuth_deg(person_center_x, frame_width)
        if self.mic_mount == 'body':
            return self.head_azimuth_deg() + cam_deg
        return cam_deg

    @staticmethod
    def angle_diff_deg(a, b):
        """Smallest absolute difference between two angles, handling +-180 wrap."""
        return abs((a - b + 180.0) % 360.0 - 180.0)

    # --- FUNGSI SINKRONISASI POSISI ---
    def joint_state_callback(self, msg):
        self._hc_last_joint_time = time.time()  # [HEALTH]
        try:
            if 'head_pan' in msg.name and 'head_tilt' in msg.name:
                idx_pan = msg.name.index('head_pan')
                idx_tilt = msg.name.index('head_tilt')
                self.actual_pan = msg.position[idx_pan]
                self.actual_tilt = msg.position[idx_tilt]
                if self.motion is not None:  # [SMOOTH] pose kepala per waktu
                    self._pose_hist.add(self.get_clock().now().nanoseconds * 1e-9,
                                        self.actual_pan, self.actual_tilt)

                if not self.is_initialized:
                    # Cegah inisialisasi menggunakan data kosong (0.0) dari ROS publisher saat awal menyala
                    if abs(self.actual_tilt) < 0.01 and abs(self.actual_pan) < 0.01 and not self.simulation_mode:
                        return

                    # [SIM] No C++ head module in Webots: sync and start directly.
                    if self.simulation_mode:
                        self.current_pan = self.actual_pan
                        self.current_tilt = self.actual_tilt
                        self.target_pan = self.current_pan
                        self.target_tilt = self.current_tilt
                        self.tilt_center = self.actual_tilt
                        if self.motion is not None:
                            self.motion.reset(self.current_pan, self.current_tilt)
                        self.is_initialized = True
                        self.get_logger().info(f'[SIM] SYNC OK: Pan={self.current_pan:.2f}, Tilt={self.current_tilt:.2f}')
                        return

                    self.current_pan = self.actual_pan
                    self.current_tilt = self.actual_tilt
                    self.target_pan = self.current_pan
                    self.target_tilt = self.current_tilt
                    self.tilt_center = self.actual_tilt  # Simpan posisi netral tilt dari motor

                    # --- [BUGFIX ROBOTIS FRAMEWORK] ---
                    # Matikan modul ke 'none', tembak posisi langsung agar C++ memory reset, lalu aktifkan lagi
                    req_none = SetModule.Request()
                    req_none.module_name = 'none'
                    self.set_module_client.call_async(req_none)

                    time.sleep(0.1)  # module-level `time` (a local import here shadowed it for the whole function)

                    init_msg = JointState()
                    init_msg.name = ['head_pan', 'head_tilt']
                    init_msg.position = [float(self.current_pan), float(self.current_tilt)]
                    self.direct_pub.publish(init_msg)

                    time.sleep(0.1)

                    self.activate_head_module()

                    if self.motion is not None:
                        self.motion.reset(self.current_pan, self.current_tilt)
                    self.is_initialized = True
                    self.get_logger().info(f'SYNC OK (C++ Module): Start from Pan={self.current_pan:.2f}, Tilt={self.current_tilt:.2f}')
        except ValueError:
            pass

    # --- [BUGFIX] activate_head_module() used to be a single, blocking
    # attempt: `wait_for_service(timeout_sec=2.0)` inside joint_state_callback
    # (which already runs only once, gated by is_initialized). If the service
    # wasn't registered yet at that exact moment -- e.g. op3_manager still
    # mid-startup -- it logged a warning and gave up FOREVER, since
    # is_initialized was set True regardless of whether activation actually
    # succeeded. Symptom: "Head module is not enable" that never recovers
    # without restarting the whole node. Fixed by making just the activation
    # attempt itself retry on its own timer, independent of is_initialized --
    # the one-time position-sync sequence in joint_state_callback is
    # unchanged, so the [BUGFIX ROBOTIS FRAMEWORK] none->direct_pub->activate
    # handshake still only runs once (that part was never the bug).
    MAX_HEAD_ACTIVATE_ATTEMPTS = 15  # ~30s of retrying at 2s apart before giving up loudly

    def activate_head_module(self):
        self._head_activate_attempts = getattr(self, '_head_activate_attempts', 0) + 1
        # Non-blocking check -- the old wait_for_service(timeout_sec=2.0) blocked
        # whatever callback called this (originally joint_state_callback, on the
        # same executor thread as image processing) for up to 2 real seconds.
        if not self.set_module_client.service_is_ready():
            if self._head_activate_attempts >= self.MAX_HEAD_ACTIVATE_ATTEMPTS:
                attempts = self._head_activate_attempts
                self.get_logger().error(
                    f'GAGAL: /robotis/set_present_ctrl_modules tidak pernah siap setelah '
                    f'{attempts} percobaan (~{attempts * 2}s). Periksa apakah op3_manager '
                    'benar-benar jalan dan service-nya terdaftar '
                    '(`ros2 service list | grep robotis`).')
                return
            self.get_logger().warn(
                f'Service manager belum siap (percobaan {self._head_activate_attempts}/'
                f'{self.MAX_HEAD_ACTIVATE_ATTEMPTS}) -- coba lagi 2 detik lagi.')

            def _retry():
                timer.cancel()
                self.activate_head_module()
            timer = self.create_timer(2.0, _retry)
            return

        req = SetModule.Request()
        req.module_name = 'head_control_module'
        self.future = self.set_module_client.call_async(req)
        self.future.add_done_callback(self.service_callback)

    def service_callback(self, future):
        try:
            res = future.result()
            if res.result:
                self.get_logger().info('SUKSES: Head Module C++ Aktif.')
            else:
                # Manager actively rejected it (not a timing/availability
                # issue) -- retrying blindly wouldn't help and could mask
                # a real config problem, so this stays a hard error.
                self.get_logger().error('GAGAL: Manager menolak aktivasi.')
        except Exception as e:
            self.get_logger().error(f'Service error: {e}')

    def image_callback(self, msg):
        self._hc_last_image_time = time.time()  # [HEALTH]
        if not self.is_initialized:
            return

        # JIKA SEDANG MENGANGGUK, BYPASS DETEKSI
        if self.is_nodding:
            self.process_nodding_animation()
            return

        # Frame Skipping Logic
        self.frame_count += 1
        if self.frame_count % self.process_every_n_frames != 0:
            return

        proc_start = time.perf_counter()

        try:
            frame_raw = self.bridge.imgmsg_to_cv2(msg, 'bgr8')
        except Exception as e:
            return

        frame = cv2.resize(frame_raw, (320, 240))
        frame_height, frame_width, _ = frame.shape

        self.frame_center_x = frame_width / 2
        self.frame_center_y = frame_height / 2

        # Deadband 10%
        self.pixel_deadband = 0.10 * self.frame_center_x

        image_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        yolo_results = self.yolo_model.track(image_rgb, classes=0, conf=self.yolo_conf_threshold, persist=True, verbose=False)

        detected_people = []
        participants_profile = []
        metric_pixel_error = -1
        metric_on_target = 0

        # --- [AUDIO] Speech cue for this frame (always None in Baseline) ---
        active_audio_cue = self.get_active_audio_cue()
        audio_matched_any_person = False
        audio_n_matched = 0

        if yolo_results[0].boxes is not None and yolo_results[0].boxes.id is not None:
            boxes = yolo_results[0].boxes.xyxy.cpu().numpy()
            ids = yolo_results[0].boxes.id.cpu().numpy().astype(int)

            for box, track_id in zip(boxes, ids):
                x1, y1, x2, y2 = map(int, box)
                padding = 10
                x1_pad, y1_pad = max(0, x1 - padding), max(0, y1 - padding)
                x2_pad, y2_pad = min(frame_width, x2 + padding), min(frame_height, y2 + padding)

                person_crop_rgb = image_rgb[y1_pad:y2_pad, x1_pad:x2_pad]
                if person_crop_rgb.size == 0: continue

                results = self.holistic.process(person_crop_rgb)
                cues, lip_distance = self.extract_cues(results)

                detected_people.append({
                    'id': int(track_id),
                    'cues': cues,
                    'bbox_yolo': (x1, y1, x2, y2),
                    'crop_bbox': (x1_pad, y1_pad, x2_pad, y2_pad),
                    'score': 0,
                    'results_mp': results,
                    'lip_distance': lip_distance
                })

        if detected_people:
            all_areas = [(p['bbox_yolo'][2] - p['bbox_yolo'][0]) * (p['bbox_yolo'][3] - p['bbox_yolo'][1]) for p in detected_people]
            max_area = max(all_areas) if all_areas else 1

            for p in detected_people:
                area = (p['bbox_yolo'][2] - p['bbox_yolo'][0]) * (p['bbox_yolo'][3] - p['bbox_yolo'][1])
                p['cues']['proximity'] = area / max_area

                x1, _, x2, _ = p['bbox_yolo']
                person_center_x = (x1 + x2) / 2
                angle_value = abs(person_center_x - (frame_width / 2)) / (frame_width / 2)
                p['cues']['angle'] = min(angle_value, 1.0)

                p_id = p['id']
                if p_id not in self.person_histories:
                    self.person_histories[p_id] = deque(maxlen=10)
                self.person_histories[p_id].append(p['lip_distance'])

                if len(self.person_histories[p_id]) == 10:
                    variance = np.var(list(self.person_histories[p_id]))
                    visual_speech = 1 if variance > 0.00008 else 0
                else:
                    visual_speech = 0

                # --- [AUDIO] Match this person's direction against the audio DoA ---
                audio_speech = 0
                p['azimuth_deg'] = self.person_azimuth_deg(person_center_x, frame_width)
                if active_audio_cue is not None:
                    diff = self.angle_diff_deg(p['azimuth_deg'], active_audio_cue.direction_deg)
                    if diff <= self.audio_match_tolerance_deg:
                        audio_speech = 1
                        audio_n_matched += 1

                p['cues']['visual_speech'] = visual_speech
                p['cues']['audio_speech'] = audio_speech
                # Fused input to the UNCHANGED FIS. In Baseline audio_speech is
                # always 0, so this is exactly the original visual-only value.
                p['cues']['speech'] = 1 if (visual_speech or audio_speech) else 0

                self.fis_controller.input['proximity'] = p['cues']['proximity']
                self.fis_controller.input['speech_status'] = p['cues']['speech']
                self.fis_controller.input['pointing_gesture'] = p['cues']['pointing']
                self.fis_controller.input['waving_gesture'] = p['cues']['waving']
                self.fis_controller.input['body_orientation'] = p['cues']['body_orientation']
                self.fis_controller.input['direct_gaze'] = p['cues']['direct_gaze']
                self.fis_controller.input['angle'] = p['cues']['angle']

                self.fis_controller.compute()
                raw_score = self.fis_controller.output['priority']

                if p_id not in self.score_history:
                    self.score_history[p_id] = raw_score
                else:
                    self.score_history[p_id] = (self.alpha_score * raw_score) + ((1 - self.alpha_score) * self.score_history[p_id])
                p['score'] = self.score_history[p_id]

            sorted_people = sorted(detected_people, key=lambda p: p['score'], reverse=True)

            for p in sorted_people:
                x1, _, x2, _ = p['bbox_yolo']
                p_center_x = (x1 + x2) / 2
                norm_x = (p_center_x / frame_width) * 2.0 - 1.0
                participants_profile.append({
                    "id": int(p['id']),
                    "norm_x": round(norm_x, 3),
                    "score": round(p['score'], 3),
                    "is_speaking": bool(p['cues'].get('speech', 0)),
                    "visual_speech": bool(p['cues'].get('visual_speech', 0)),
                    "audio_speech": bool(p['cues'].get('audio_speech', 0)),
                    "azimuth_deg": round(p.get('azimuth_deg', 0.0), 1)
                })

            audio_matched_any_person = audio_n_matched > 0

            # [HYST] disabled -> sorted_people[0], persis seperti sebelumnya
            chosen_id = self.target_selector.select(
                [(p['id'], p['score']) for p in sorted_people], self.current_target_id, time.time())
            potential_winner = next(p for p in sorted_people if p['id'] == chosen_id)
            # [TALK] Selama percakapan aktif, jangan pindah ke orang lain
            # selama lawan bicara yang sekarang masih terlihat.
            if self.talk_lock_target and self.talk_active_now():
                held = next((p for p in sorted_people if p['id'] == self.current_target_id), None)
                if held is not None:
                    potential_winner = held
            if self.publish_target_bearing:
                self.target_bearing_pub.publish(Float32(data=float(potential_winner['azimuth_deg'])))
            current_time = time.time()

            # Reset status jika target berubah
            if self.current_target_id != potential_winner['id']:
                self.current_target_id = potential_winner['id']
                self.last_target_switch_time = current_time
                self.tracking_start_time = current_time
                # Reset status nodding
                self.stable_start_time = current_time
                self.is_stable_now = False
                self.has_nodded_for_target = False

            for rank, p in enumerate(sorted_people):
                x1, y1, x2, y2 = p['bbox_yolo']
                is_target = (p['id'] == self.current_target_id)
                color = (0, 0, 255) if is_target else (PRIORITY_COLORS[rank] if rank < len(PRIORITY_COLORS) else DEFAULT_COLOR)

                self.draw_landmarks_with_overlay(frame, p['results_mp'], p['crop_bbox'])
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

                label = f"ID:{p['id']} | S:{p['score']:.2f}"

                if is_target:
                    label = f"TARGET | S:{p['score']:.2f}"

                    face_center_x = None
                    face_center_y = None

                    if p['results_mp'].face_landmarks:
                        nose = p['results_mp'].face_landmarks.landmark[1]
                        crop_x1, crop_y1, crop_x2, crop_y2 = p['crop_bbox']
                        face_center_x = crop_x1 + (nose.x * (crop_x2 - crop_x1))
                        face_center_y = crop_y1 + (nose.y * (crop_y2 - crop_y1))
                        cv2.circle(frame, (int(face_center_x), int(face_center_y)), 4, (0, 255, 255), -1)

                    if face_center_x is None:
                        face_center_x = (x1 + x2) / 2.0
                        face_center_y = y1 + (y2 - y1) * 0.2
                        cv2.circle(frame, (int(face_center_x), int(face_center_y)), 4, (255, 0, 255), -1)

                    # Metrik Error
                    err_x_px = face_center_x - self.frame_center_x
                    err_y_px = face_center_y - self.frame_center_y
                    metric_pixel_error = math.sqrt(err_x_px**2 + err_y_px**2)
                    metric_on_target = 1 if metric_pixel_error <= self.pixel_deadband else 0

                    # LOGIKA DETEKSI POSISI STABIL 2 DETIK
                    if metric_on_target == 1:
                        # Jika masuk Deadband (Stabil)
                        if not self.is_stable_now:
                            self.is_stable_now = True
                            self.stable_start_time = current_time
                            self.last_shift_time_ms = (current_time - self.last_target_switch_time) * 1000.0
                            self.get_logger().info(f"Target Stabil di Tengah. Waktu Transisi: {self.last_shift_time_ms:.2f} ms")
                        else:
                            # Jika sudah stabil, cek durasi
                            if (current_time - self.stable_start_time > 2.0) and not self.has_nodded_for_target:
                                self.get_logger().warn(">>> TARGET STABIL 2 DETIK! MENGANGGUK... <<<")
                                self.is_nodding = True
                                self.nod_start_time = current_time
                                self.nod_base_tilt = self.current_tilt
                                self.has_nodded_for_target = True
                    else:
                        # Jika keluar Deadband (Bergerak)
                        if self.is_stable_now:
                            self.get_logger().info("Target Bergerak. Timer Reset.")
                        self.is_stable_now = False

                    raw_norm_x = (face_center_x / frame_width) * 2.0 - 1.0
                    raw_norm_y = (face_center_y / frame_height) * 2.0 - 1.0

                    # [FILTER TAHAP 1: Koordinat Wajah]
                    a_c = self.alpha_coord if self.motion is None else self.smooth_coord_alpha
                    smooth_x = (a_c * raw_norm_x) + ((1 - a_c) * self.prev_norm_x)
                    smooth_y = (a_c * raw_norm_y) + ((1 - a_c) * self.prev_norm_y)

                    self.prev_norm_x, self.prev_norm_y = smooth_x, smooth_y

                    self.publish_coordinates(smooth_x, smooth_y, 0.0, msg.header)
                    if self.audio_search.locked:
                        pass  # [SEARCH] kepala sedang dikunci ke arah suara
                    elif self.motion is None:
                        self.track_face_smooth(smooth_x, smooth_y)
                    else:
                        self.set_goal_from_face(smooth_x, smooth_y, msg.header.stamp)

                (w, h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)
                cv2.rectangle(frame, (x1, y1 - h - 10), (x1 + w, y1), color, -1)
                cv2.putText(frame, label, (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)

        # --- [AUDIO] Turn toward off-camera speech (fusion_search only) ---
        # Speech was heard but matches NO visible person. Runs after normal
        # tracking, so unmatched speech takes priority for the pan joint.
        should_search = (
            self.audio_mode == 'fusion_search'
            and active_audio_cue is not None
            and not audio_matched_any_person
        )
        if self.audio_search.enabled and self.audio_mode == 'fusion_search':
            # [SEARCH] versi arah terkunci + dwell. Semua sudut ke kerangka badan.
            head_az = self.head_azimuth_deg()
            to_body = 0.0 if self.mic_mount == 'body' else head_az
            cue_deg = active_audio_cue.direction_deg + to_body if should_search else None
            prev_lock = self.audio_search.lock_deg
            lock = self.audio_search.update(
                time.time(), cue_deg,
                [p['azimuth_deg'] + to_body for p in detected_people], head_az,
                [p['azimuth_deg'] + to_body for p in detected_people
                 if p['cues'].get('audio_speech')])
            for ev in self.audio_search.events:
                ref = self.audio_search.last_lock_deg
                wait = (f'menyapu +-{self.audio_search.sweep_deg:.0f} deg'
                        if self.audio_search.sweep_deg > 0
                        else f'menunggu orang {self.audio_search.dwell_sec:.2f} s')
                self.get_logger().info({
                    'lock': f'[SEARCH] Suara di {ref:.1f} deg -> arah dikunci, menoleh.',
                    'relock': f'[SEARCH] Suara lain di {ref:.1f} deg (kunci lama '
                              f'{prev_lock if prev_lock is not None else float("nan"):.1f}) -> kunci ulang.',
                    'speaker': f'[SEARCH] Pembicara sudah terlihat di kamera -> pencarian ke '
                               f'{ref:.1f} deg dilepas, tracking biasa.',
                    'arrive': f'[SEARCH] Sampai di {ref:.1f} deg -> {wait}.',
                    'turn_timeout': f'[SEARCH] Belum sampai di {ref:.1f} deg setelah '
                                    f'{self.audio_search.turn_timeout_sec:.1f} s -> mulai menunggu.',
                    'found': f'[SEARCH] Orang ditemukan di dekat {ref:.1f} deg -> tracking biasa.',
                    'timeout': f'[SEARCH] Tidak ada orang di {ref:.1f} deg -> mendengarkan lagi.',
                }[ev])
            self.audio_search_active = lock is not None
            if lock is not None:
                self.pan_search_toward_audio(lock, body_frame=True)
        elif should_search:
            if not self.audio_search_active:
                self.get_logger().info(
                    f'[AUDIO SEARCH] Menoleh ke suara di {active_audio_cue.direction_deg:.1f} deg.')
                self.audio_search_active = True
            self.pan_search_toward_audio(active_audio_cue.direction_deg)
        elif self.audio_search_active:
            self.get_logger().info('[AUDIO SEARCH] Selesai -> kembali ke tracking normal.')
            self.audio_search_active = False

        if self.is_recording:
            proc_end = time.perf_counter()
            latency_ms = (proc_end - proc_start) * 1000
            fps = 1.0 / (proc_end - proc_start) if (proc_end - proc_start) > 0 else 0

            timestamp = time.time() - self.rec_start_time

            metrics = {
                "timestamp_sec": round(timestamp, 3),
                "ai_latency_ms": round(latency_ms, 2),
                "fps": round(fps, 2),
                "error_px": round(metric_pixel_error, 2) if metric_pixel_error != -1 else None,
                "is_on_target": bool(metric_on_target),
                "gaze_shifting_time_ms": round(self.last_shift_time_ms, 2) if metric_on_target else None,
                "command_pan": round(self.current_pan, 4),
                "command_tilt": round(self.current_tilt, 4),
                "actual_pan": round(self.actual_pan, 4),
                "actual_tilt": round(self.actual_tilt, 4),
                "participants": participants_profile,
                # --- [AUDIO] Condition label + audio state (present in every mode,
                #     so Baseline and Proposed bags share one schema) ---
                "simulation_mode": self.simulation_mode,
                "audio_mode": self.audio_mode,
                "mic_mount": self.mic_mount,
                "audio_active": active_audio_cue is not None,
                "audio_direction_deg": round(active_audio_cue.direction_deg, 1) if active_audio_cue is not None else None,
                "audio_min_confidence": self.audio_min_confidence,
                "audio_low_conf_dropped": self.audio_low_conf_dropped,
                "audio_matched_any": audio_matched_any_person,
                "audio_n_matched": audio_n_matched,
                "audio_search_active": self.audio_search_active,
                # [SEARCH] 'idle' juga saat dwell=0 (perilaku lama)
                "audio_search_state": self.audio_search.state,
                "audio_search_lock_deg": round(self.audio_search.lock_deg, 1) if self.audio_search.lock_deg is not None else None,
                "audio_search_dwell_sec": self.audio_search.dwell_sec,
                "audio_search_sweep_deg": self.audio_search.sweep_deg,
                "audio_search_events": list(self.audio_search.events),
                "head_azimuth_deg": round(self.head_azimuth_deg(), 1),
                "pan_limit_deg": round(math.degrees(self.pan_limit), 1),
                # --- [SMOOTH] selalu ada ('legacy' = perilaku lama) ---
                "motion_profile": self.motion_profile,
                "goal_pan": round(self.motion.pan.goal, 4) if self.motion is not None else None,
                "goal_tilt": round(self.motion.tilt.goal, 4) if self.motion is not None else None,
                # [EVAL] ID YOLO target yang sedang ditatap (log saja; dipakai
                # analyze_runs.py untuk ketepatan target, gaze lag, perpindahan semu)
                "target_id": self.current_target_id,
                # --- [HYST] selalu ada (enabled=false = perilaku lama) ---
                "hysteresis_enabled": self.target_selector.enabled,
                "hysteresis_delta": self.target_selector.delta,
                "hysteresis_hold_sec": self.target_selector.hold_sec,
                "hyst_blocked": self.target_selector.blocked,
                "hyst_challenger_id": self.target_selector.challenger_id,
                # --- [TALK] selalu ada (false saat talk_sync=false) ---
                "talk_sync": self.talk_sync,
                "talk_speaking": self.talk_speaking_now(),
                "talk_active": self.talk_active_now()
            }

            msg_metrics = String()
            msg_metrics.data = json.dumps(metrics)
            self.gaze_metrics_pub.publish(msg_metrics)

        try:
            # --- [MODIFIKASI] Brightness untuk tampilan RQT ---
            # Meningkatkan kecerahan secara signifikan (beta=60) agar terlihat jelas di RQT
            frame_viz = cv2.convertScaleAbs(frame, alpha=1.0, beta=self.viz_brightness)

            annotated_msg = self.bridge.cv2_to_imgmsg(frame_viz, 'bgr8')
            annotated_msg.header = msg.header
            self.image_publisher.publish(annotated_msg)
        except Exception as e:
            pass

    # [MODIFIKASI] Animasi Mengangguk Lebih Terlihat & Cepat
    # [MODIFIKASI] Animasi Mengangguk Lebih Kuat & Smooth
    def process_nodding_animation(self):
        """Fungsi khusus animasi anggukan yang smooth"""
        if self.motion is not None:
            self.smooth_nod_step()
            return
        elapsed = time.time() - self.nod_start_time

        # Fase 1: Mengangguk ke bawah (Arah negatif adalah ke bawah: -0.6 rad)
        if elapsed < 0.5:
            self.target_tilt = self.nod_base_tilt - 0.6
        # Fase 2: Kembali naik
        elif elapsed < 1.0:
            self.target_tilt = self.nod_base_tilt
        else:
            self.is_nodding = False
            self.get_logger().info("--- Selesai Mengangguk (Kuat & Smooth) ---")
            return

        # Gunakan filter eksponensial (sama dengan Gaze) agar gerakannya se-smooth Gaze!
        self.current_tilt = (self.servo_alpha * self.target_tilt) + ((1 - self.servo_alpha) * self.current_tilt)

        # Clamp batas aman
        self.current_tilt = max(self.tilt_center - self.tilt_range_down, min(self.tilt_center + self.tilt_range_up, self.current_tilt))

        # Kirim ke motor
        msg = JointState()
        msg.header = Header()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.name = ['head_pan', 'head_tilt']
        msg.position = [float(self.current_pan), float(self.current_tilt)]
        self.head_pub.publish(msg)
        self.publish_sim_head(self.current_pan, self.current_tilt)  # [SIM]

    def track_face_smooth(self, error_x, error_y):
        error_magnitude = math.sqrt(error_x**2 + error_y**2)

        # [TUNING 4: BALANCE] DEADBAND 10%
        DEADBAND = 0.10
        if error_magnitude < DEADBAND:
            return

        # [TUNING 3: SPEED] GAIN ASLI (QoS depth=1 sudah mengatasi overshoot)
        MIN_GAIN = 0.03
        MAX_GAIN = 0.20

        base_gain = MIN_GAIN + (error_magnitude * (MAX_GAIN - MIN_GAIN))
        base_gain = min(base_gain, MAX_GAIN)

        # Ramp-Up (0.3 detik, hampir instan)
        elapsed = time.time() - self.tracking_start_time
        if elapsed < self.ramp_duration:
            ramp_factor = 0.2 + (0.8 * (elapsed / self.ramp_duration))
        else:
            ramp_factor = 1.0

        final_gain = base_gain * ramp_factor

        pan_step = (error_x * final_gain * self.pan_dir)
        # [SPEED UP TILT]: Dikalikan 1.5x agar tilt lebih responsif dan gesit mengejar wajah
        tilt_step = (error_y * final_gain * self.tilt_dir) * 1.5

        self.target_pan = self.current_pan + pan_step
        self.target_tilt = self.current_tilt + tilt_step

        # [FILTER TAHAP 2] Output Smoothing (Filter eksponensial)
        self.current_pan = (self.servo_alpha * self.target_pan) + ((1 - self.servo_alpha) * self.current_pan)
        self.current_tilt = (self.servo_alpha * self.target_tilt) + ((1 - self.servo_alpha) * self.current_tilt)

        # Clamp batas aman
        self.current_pan = max(-self.pan_limit, min(self.pan_limit, self.current_pan))
        self.current_tilt = max(self.tilt_center - self.tilt_range_down, min(self.tilt_center + self.tilt_range_up, self.current_tilt))

        self.target_pan = self.current_pan
        self.target_tilt = self.current_tilt

        # Kirim posisi Absolut ke C++ Module
        joint_msg = JointState()
        joint_msg.header = Header()
        joint_msg.header.stamp = self.get_clock().now().to_msg()
        joint_msg.name = ['head_pan', 'head_tilt']
        joint_msg.position = [float(self.current_pan), float(self.current_tilt)]

        self.head_pub.publish(joint_msg)
        self.publish_sim_head(self.current_pan, self.current_tilt)  # [SIM]

    # --- [AUDIO] Pan toward unmatched speech ---
    def pan_search_toward_audio(self, direction_deg, body_frame=False):
        """Move the pan joint toward a speech direction nobody visible matches.
        Tilt is untouched: a horizontal mic array gives no elevation.
        body_frame=True: direction_deg is already in the body frame ([SEARCH])."""
        if self.mic_mount == 'body' or body_frame:
            # DoA is already in the body frame -> absolute pan target.
            target_pan = -math.radians(direction_deg)
        else:
            # DoA is relative to where the head points -> offset from the current pose.
            target_pan = self.actual_pan - math.radians(direction_deg)
        target_pan = max(-self.pan_limit, min(self.pan_limit, target_pan))

        if self.motion is not None:
            # [SMOOTH] Langsung jadikan goal; profil yang mengatur kecepatan.
            if abs(target_pan - self.motion.pan.goal) >= 0.03:
                self.motion.pan.set_goal(target_pan)
            return

        error = target_pan - self.current_pan
        if abs(error) < 0.03:  # ~1.7 deg: close enough, hold instead of jittering
            return

        self.current_pan += error * self.audio_search_gain
        self.current_pan = max(-self.pan_limit, min(self.pan_limit, self.current_pan))
        self.target_pan = self.current_pan

        joint_msg = JointState()
        joint_msg.header = Header()
        joint_msg.header.stamp = self.get_clock().now().to_msg()
        joint_msg.name = ['head_pan', 'head_tilt']
        joint_msg.position = [float(self.current_pan), float(self.current_tilt)]
        self.head_pub.publish(joint_msg)
        self.publish_sim_head(self.current_pan, self.current_tilt)  # [SIM]

    # --- [SMOOTH] motion_profile=smooth (tidak dipakai di 'legacy') ---
    SMOOTH_DEADBAND = 0.10     # sama dengan DEADBAND legacy (normalised)
    NOD_DEPTH = 0.6            # rad, sama dengan legacy

    def clamp_pan(self, pan):
        return max(-self.pan_limit, min(self.pan_limit, pan))

    def clamp_tilt(self, tilt):
        return max(self.tilt_center - self.tilt_range_down,
                   min(self.tilt_center + self.tilt_range_up, tilt))

    def set_goal_from_face(self, norm_x, norm_y, stamp):
        """Ubah posisi wajah di gambar menjadi GOAL sudut pan/tilt.

        goal = pose kepala saat frame diambil + sudut wajah relatif kamera.
        Pose saat frame diambil (bukan saat ini) karena vision makan ~150 ms;
        kalau kepala sedang bergerak, pose sekarang sudah berbeda."""
        if math.hypot(norm_x, norm_y) < self.SMOOTH_DEADBAND:
            return  # cukup dekat tengah: pertahankan goal, kepala mendarat
        if self.simulation_mode:
            pan_cap, tilt_cap = self.current_pan, self.current_tilt
        else:
            pose = self._pose_hist.at(Time.from_msg(stamp).nanoseconds * 1e-9)
            pan_cap, tilt_cap = pose if pose is not None else (self.actual_pan, self.actual_tilt)
        g = self.smooth_goal_gain
        d_pan = self.pan_dir * offset_angle(norm_x, self.camera_hfov_deg) * g
        d_tilt = self.tilt_dir * offset_angle(norm_y, self.camera_vfov_deg) * g
        self.motion.pan.set_goal(self.clamp_pan(pan_cap + d_pan))
        self.motion.tilt.set_goal(self.clamp_tilt(tilt_cap + d_tilt))

    def smooth_nod_step(self):
        """Angguk: goal tilt turun NOD_DEPTH, lalu kembali; profil yang membuat
        gerakannya halus. Dipanggil per frame kamera selama is_nodding."""
        elapsed = time.time() - self.nod_start_time
        tilt = self.motion.tilt
        down = self.clamp_tilt(self.nod_base_tilt - self.NOD_DEPTH)
        if self._nod_phase == 0:
            tilt.set_goal(down)
            self._nod_phase = 1
        elif self._nod_phase == 1:
            if abs(tilt.pos - down) < 0.05 or elapsed > 0.8:
                tilt.set_goal(self.nod_base_tilt)
                self._nod_phase = 2
        elif not tilt.moving or elapsed > 2.0:
            self._nod_phase = 0
            self.is_nodding = False
            self.get_logger().info("--- Selesai Mengangguk (smooth profile) ---")

    def goal_joint_callback(self, msg):
        try:
            self._goal_joint = (msg.position[msg.name.index('head_pan')],
                                msg.position[msg.name.index('head_tilt')])
        except (ValueError, IndexError):
            pass

    def smooth_motion_tick(self):
        """Timer smooth_rate_hz: satu langkah profil, lalu kirim ke kepala."""
        if not self.is_initialized:
            return
        now = time.perf_counter()
        dt = 0.0 if self._smooth_last_tick is None else min(now - self._smooth_last_tick, 0.1)
        self._smooth_last_tick = now

        pan, tilt = self.motion.step(dt)
        self.current_pan = self.target_pan = pan
        self.current_tilt = self.target_tilt = tilt

        if self._smooth_sent is not None and abs(pan - self._smooth_sent[0]) < 1e-4 \
                and abs(tilt - self._smooth_sent[1]) < 1e-4:
            return  # diam: tidak perlu kirim apa-apa

        if self.simulation_mode:
            self.publish_sim_head(pan, tilt)
            self._smooth_sent = (pan, tilt)
            return

        joint_msg = JointState()
        joint_msg.header = Header()
        joint_msg.header.stamp = self.get_clock().now().to_msg()
        joint_msg.name = ['head_pan', 'head_tilt']

        if self.smooth_output == 'absolute':
            joint_msg.position = [float(pan), float(tilt)]
            self.head_pub.publish(joint_msg)
        else:
            if self._goal_joint is None:
                self._hc_report('SMOOTH', ('nogoal',
                    'Tidak ada /robotis/goal_joint_states -> offset tidak bisa dihitung, '
                    'kepala TIDAK digerakkan. op3_manager jalan? Atau pakai '
                    '-p smooth_output:=absolute.'))
                return
            self._hc_report('SMOOTH', None, '/robotis/goal_joint_states diterima')
            # Offset relatif ke goal C++ yang SEBENARNYA (bukan perintah
            # sebelumnya) supaya sisa trajektori tidak hilang dan menumpuk.
            joint_msg.position = [float(pan - self._goal_joint[0]),
                                  float(tilt - self._goal_joint[1])]
            self.head_offset_pub.publish(joint_msg)
        self._smooth_sent = (pan, tilt)

    # --- [SIM] Mirror a head command to Webots (does nothing on the real robot) ---
    def publish_sim_head(self, pan, tilt):
        if not self.simulation_mode:
            return
        self.sim_pan_pub.publish(Float64(data=float(pan)))
        self.sim_tilt_pub.publish(Float64(data=float(tilt)))

    def publish_coordinates(self, x, y, z, header):
        msg = CircleSetStamped()
        msg.header.stamp = header.stamp
        msg.header.frame_id = header.frame_id
        circle_point = Point()
        circle_point.x, circle_point.y, circle_point.z = float(x), float(y), float(z)
        msg.circles.append(circle_point)
        self.center_pub_.publish(msg)

    # --- Helper Methods Fuzzy (Tetap Sama) ---
    def create_fuzzy_controller(self):
        proximity = ctrl.Antecedent(np.arange(0, 1.01, 0.01), 'proximity')
        speech_status = ctrl.Antecedent(np.arange(0, 2, 1), 'speech_status')
        pointing_gesture = ctrl.Antecedent(np.arange(0, 2, 1), 'pointing_gesture')
        body_orientation = ctrl.Antecedent(np.arange(0, 2, 1), 'body_orientation')
        direct_gaze = ctrl.Antecedent(np.arange(0, 2, 1), 'direct_gaze')
        angle = ctrl.Antecedent(np.arange(0, 1.01, 0.01), 'angle')
        waving_gesture = ctrl.Antecedent(np.arange(0, 2, 1), 'waving_gesture')
        priority = ctrl.Consequent(np.arange(0, 1.01, 0.01), 'priority')

        proximity['Far'] = fuzz.trimf(proximity.universe, [0, 0, 0.6])
        proximity['Close'] = fuzz.trimf(proximity.universe, [0.5, 1.0, 1.0])
        speech_status['Not_Speaking'] = fuzz.trimf(speech_status.universe, [0, 0, 1])
        speech_status['Speaking'] = fuzz.trimf(speech_status.universe, [0, 1, 1])
        pointing_gesture['Not_Pointing'] = fuzz.trimf(pointing_gesture.universe, [0, 0, 1])
        pointing_gesture['Pointing'] = fuzz.trimf(pointing_gesture.universe, [0, 1, 1])
        waving_gesture['Not_Waving'] = fuzz.trimf(waving_gesture.universe, [0, 0, 1])
        waving_gesture['Waving'] = fuzz.trimf(waving_gesture.universe, [0, 1, 1])
        body_orientation['Away'] = fuzz.trimf(body_orientation.universe, [0, 0, 1])
        body_orientation['Facing'] = fuzz.trimf(body_orientation.universe, [0, 1, 1])
        direct_gaze['Indirect'] = fuzz.trimf(direct_gaze.universe, [0, 0, 1])
        direct_gaze['Direct'] = fuzz.trimf(direct_gaze.universe, [0, 1, 1])
        angle['Center'] = fuzz.trimf(angle.universe, [0, 0, 0.3])
        angle['Mid'] = fuzz.trimf(angle.universe, [0.2, 0.5, 0.8])
        angle['Edge'] = fuzz.trimf(angle.universe, [0.7, 1.0, 1.0])
        priority['Very_Low'] = fuzz.trimf(priority.universe, [0, 0, 0.2])
        priority['Low'] = fuzz.trimf(priority.universe, [0.1, 0.3, 0.5])
        priority['Medium'] = fuzz.trimf(priority.universe, [0.4, 0.6, 0.8])
        priority['High'] = fuzz.trimf(priority.universe, [0.7, 0.85, 1.0])
        priority['Very_High'] = fuzz.trimf(priority.universe, [0.9, 1.0, 1.0])

        rules = [
            ctrl.Rule(proximity['Close'] & (body_orientation['Away'] | direct_gaze['Indirect']), priority['Low']),
            ctrl.Rule(direct_gaze['Direct'], priority['Medium']),
            ctrl.Rule(speech_status['Speaking'], priority['Very_High']),
            ctrl.Rule(speech_status['Speaking'] & proximity['Close'], priority['Very_High']),
            ctrl.Rule((pointing_gesture['Pointing'] | waving_gesture['Waving']) & proximity['Close'], priority['High']),
            ctrl.Rule(proximity['Close'] & direct_gaze['Direct'] & angle['Center'], priority['High']),
            ctrl.Rule(pointing_gesture['Pointing'] | waving_gesture['Waving'], priority['Medium']),
            ctrl.Rule(proximity['Close'] & body_orientation['Facing'], priority['Medium']),
            ctrl.Rule(direct_gaze['Direct'] | angle['Center'], priority['Low']),
            ctrl.Rule(body_orientation['Facing'], priority['Low']),
            ctrl.Rule(proximity['Far'] & (body_orientation['Away'] | angle['Edge']), priority['Very_Low']),
            ctrl.Rule(proximity['Far'] | proximity['Close'], priority['Very_Low'])
        ]
        return ctrl.ControlSystemSimulation(ctrl.ControlSystem(rules))

    def extract_cues(self, person_results):
        cues = {"speech": 0, "pointing": 0, "waving": 0, "body_orientation": 0, "direct_gaze": 0}
        if not person_results.pose_landmarks or person_results.pose_landmarks.landmark[0].visibility < 0.5:
            return cues, 0

        pose_lm = person_results.pose_landmarks.landmark
        left_shoulder, right_shoulder = pose_lm[mp_pose.PoseLandmark.LEFT_SHOULDER], pose_lm[mp_pose.PoseLandmark.RIGHT_SHOULDER]
        if left_shoulder.visibility > 0.6 and right_shoulder.visibility > 0.6 and abs(left_shoulder.y - right_shoulder.y) < 0.15:
            cues["body_orientation"] = 1

        lip_distance = 0
        if person_results.face_landmarks:
            face_lm = person_results.face_landmarks.landmark
            nose = face_lm[1]
            if 0.2 < nose.x < 0.8: cues["direct_gaze"] = 1
            lip_distance = abs(face_lm[13].y - face_lm[14].y)

        for hand_id, hand_landmarks in enumerate([person_results.left_hand_landmarks, person_results.right_hand_landmarks]):
            if hand_landmarks:
                lm = hand_landmarks.landmark
                if lm[8].y < lm[6].y and lm[12].y > lm[10].y:
                    cues["pointing"] = 1

                shoulder_lm = pose_lm[mp_pose.PoseLandmark.LEFT_SHOULDER] if hand_id == 0 else pose_lm[mp_pose.PoseLandmark.RIGHT_SHOULDER]
                if shoulder_lm.visibility > 0.5:
                    if (lm[0].y < shoulder_lm.y) and (lm[8].y < lm[6].y and lm[20].y < lm[18].y):
                        cues["waving"] = 1
        return cues, lip_distance

    def draw_landmarks_with_overlay(self, main_frame, mp_results, crop_bbox):
        x1, y1, x2, y2 = crop_bbox
        if x1 >= x2 or y1 >= y2: return
        frame_crop = main_frame[y1:y2, x1:x2]
        if frame_crop.size == 0: return

        for landmark_type, connections in [
            ('pose_landmarks', mp_holistic.POSE_CONNECTIONS),
            ('left_hand_landmarks', mp_holistic.HAND_CONNECTIONS),
            ('right_hand_landmarks', mp_holistic.HAND_CONNECTIONS)
        ]:
            landmarks = getattr(mp_results, landmark_type)
            if landmarks and connections:
                mp_drawing.draw_landmarks(
                    image=frame_crop, landmark_list=landmarks, connections=connections,
                    landmark_drawing_spec=mp_drawing.DrawingSpec(color=(230, 216, 173), thickness=1, circle_radius=1),
                    connection_drawing_spec=mp_drawing.DrawingSpec(color=(255, 255, 255), thickness=1))

        if mp_results.face_landmarks:
            mp_drawing.draw_landmarks(
                image=frame_crop, landmark_list=mp_results.face_landmarks, connections=mp_holistic.FACEMESH_TESSELATION,
                landmark_drawing_spec=None,
                connection_drawing_spec=mp_drawing.DrawingSpec(color=(130, 255, 130), thickness=1, circle_radius=1))
        main_frame[y1:y2, x1:x2] = frame_crop

    # --- [HEALTH] Failure signs (logging only) ---
    def _hc_report(self, name, fault, ok_message=''):
        now = time.time()
        if fault is None:
            if name in self._hc_faults:
                del self._hc_faults[name]
                self.get_logger().info(f'[{name} OK] pulih' + (f': {ok_message}' if ok_message else ''))
            return
        key, message = fault
        prev = self._hc_faults.get(name)
        if prev is None or prev[0] != key or now - prev[1] >= 10.0:
            self.get_logger().error(f'[{name} GAGAL] {message}')
            self._hc_faults[name] = (key, now)

    def health_check(self):
        now = time.time()
        up = now - self._hc_start

        # Camera: without frames image_callback never runs -> no tracking AND
        # no audio search (that also runs inside image_callback).
        cam = None
        if self._hc_last_image_time is None:
            if up > 5.0:
                cam = ('nodata', 'Tidak ada frame di /image_raw -> usb_cam belum jalan atau '
                                 'kamera tidak terdeteksi (`ls /dev/video*`). Tanpa kamera robot '
                                 'TIDAK bergerak sama sekali, termasuk menoleh ke suara.')
        elif now - self._hc_last_image_time > 3.0:
            cam = ('stalled', f'/image_raw berhenti ({now - self._hc_last_image_time:.0f} s). '
                              'Kamera dicabut / usb_cam mati? Robot berhenti bergerak.')
        self._hc_report('KAMERA', cam, 'frame kamera masuk lagi')

        # Head / op3_manager: until is_initialized, image_callback returns
        # immediately, so the robot does nothing.
        head = None
        if not self.is_initialized and up > 10.0:
            if self._hc_last_joint_time is None:
                head = ('nojoint', 'Tidak ada /robotis/present_joint_states -> op3_manager belum '
                                   'jalan, atau terminal sudo-nya beda ROS_DOMAIN_ID/RMW. Gaze '
                                   'menunggu dan robot TIDAK bergerak.')
            elif now - self._hc_last_joint_time > 3.0:
                head = ('stalled', '/robotis/present_joint_states berhenti sebelum sinkronisasi. '
                                   'Cek terminal op3_manager.')
            else:
                head = ('zero', 'Joint state masuk tapi pan/tilt masih 0.0 (motor belum terbaca / '
                                'torque off?). Gaze menunggu posisi motor yang valid.')
        elif self.is_initialized and self._hc_last_joint_time is not None \
                and now - self._hc_last_joint_time > 3.0:
            head = ('stalled', f'/robotis/present_joint_states berhenti '
                               f'({now - self._hc_last_joint_time:.0f} s). op3_manager mati?')
        self._hc_report('KEPALA', head, 'joint state OP3 diterima')

        # Audio: cues stop -> fusion silently falls back to visual-only.
        if self.audio_mode != 'off':
            aud = None
            if self.latest_audio_cue is None:
                if up > 5.0:
                    aud = ('nodata', f'audio_mode={self.audio_mode} tapi tidak ada /audio/cue -> '
                                     'gcc_phat_node / real_mic_array_node belum jalan atau mic '
                                     'tidak terdeteksi. Robot hanya memakai visual (tidak '
                                     'menoleh ke suara).')
            elif now - self.latest_audio_cue_time > 2.0:
                aud = ('stalled', f'/audio/cue berhenti ({now - self.latest_audio_cue_time:.0f} s). '
                                  'Cek terminal gcc_phat_node / real_mic_array_node.')
            self._hc_report('AUDIO', aud, '/audio/cue diterima')

        # Talk sync: without talk_bridge_node the echo gate is silently off.
        if self.talk_sync:
            talk = None
            if self._talk_speaking_time == 0.0:
                if up > 5.0:
                    talk = ('nodata', 'talk_sync=true tapi tidak ada /brone/talk/speaking -> '
                                      'talk_bridge_node belum jalan. Kepala BISA menoleh ke '
                                      'suara speaker robot sendiri.')
            elif now - self._talk_speaking_time > self.talk_signal_timeout_sec:
                talk = ('stalled', '/brone/talk/speaking basi -> talk_bridge_node mati? '
                                   'Gating suara robot nonaktif.')
            self._hc_report('TALK-SYNC', talk, '/brone/talk/speaking diterima')

    def destroy_node(self):
        self.holistic.close()
        super().destroy_node()

def main(args=None):
    rclpy.init(args=args)
    try:
        node = FuzzyGazeNode()
        rclpy.spin(node)
    except FileNotFoundError:
        print('Gagal menemukan file model YOLO. Node berhenti.')
    except KeyboardInterrupt:
        pass
    finally:
        if 'node' in locals() and rclpy.ok():
            node.destroy_node()
            rclpy.shutdown()

if __name__ == '__main__':
    main()
