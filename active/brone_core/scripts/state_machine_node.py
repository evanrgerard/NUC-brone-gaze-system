#!/home/brone/brone/07_shared/ros_venv/bin/python3

"""
=============================================================================
  BRONE State Machine Node — BOS v4.0
=============================================================================
  Node pusat pengatur status (Cerebrum) pada arsitektur BOS.
  Mengorkestrasikan Robotis OP3 Framework, Vision (Jetson), dan Locomotion.

  COMMAND SET v4.0:
  ─────────────────────────────────────────────────────────────────
  init        : Berdirikan robot (Action Page 5) + wajah happy
  talk        : Mode percakapan (STT → LLM → TTS) LOKAL di NUC (brone-talk.service)
  talkgaze    : talk + kepala menatap lawan bicara (gaze node + audio fusion,
                dijalankan manual dengan -p talk_sync:=true; lihat
                docs/TALK_GAZE_INTEGRATION.md)
  eyefollow   : Mode pelacakan wajah — Gaze node dijalankan manual
  fer         : Mode cermin ekspresi wajah (FER v2 di Jetson)
  wave        : Lambaian tangan manual (Action Page 6)
  expression  : Mode ekspresi manual — ubah wajah Brone dari CLI
  anya        : Civitas UB detection + auto wave sekali saat terdeteksi
  010 / 011   : Jalankan Action Page 10 / 11 (hasil op3_action_editor)
  page <n>    : Jalankan Action Page sembarang nomor
  stop        : Hentikan semua program aktif (KECUALI posisi init)
  ─────────────────────────────────────────────────────────────────

  CHANGELOG v4.0:
  [NEW] Command `init` sekarang menjalankan PAGE_INIT (page 5) untuk
        berdirikan robot. Sebelumnya hanya reset state tanpa gerakan.
  [NEW] Mekanisme `_cleanup_current_mode()` sebagai fault tolerance —
        dipanggil sebelum SETIAP pergantian mode untuk memastikan
        semua program mode lama dimatikan dengan bersih.
  [NEW] Command `wave` untuk lambaian tangan manual (PAGE_WAVE = 6).
  [NEW] Command `expression` — CLI masuk sub-prompt interaktif untuk
        mengubah ekspresi wajah Brone secara manual.
  [NEW] Command `anya` untuk Civitas UB detection. Auto wave satu kali
        saat civitas terdeteksi, lalu tidak wave lagi sampai mode berganti.
  [FIX] Command `stop` kini mematikan SEMUA program subsistem aktif
        tanpa mereset posisi robot (bukan init).
  [DEL] Gaze Node (brone_gaze_node) dikeluarkan dari alur CLI.
        Dijalankan secara manual oleh operator.
=============================================================================
"""

import os
import json
import time
import signal
import collections
import threading
import subprocess

import paho.mqtt.client as mqtt

import rclpy
from rclpy.node import Node
from rclpy.timer import Timer
from enum import Enum, auto
from std_msgs.msg import String, Int32
from geometry_msgs.msg import Point, Twist


# ─────────────────────────────────────────────────────────────────
#  STATE DEFINITIONS
# ─────────────────────────────────────────────────────────────────

class State(Enum):
    BOOT            = auto()
    IDLE            = auto()
    INIT            = auto()   # Robot berdiri, semua standby
    TALK_MODE       = auto()   # Mode percakapan STT→LLM→TTS
    TALK_GAZE_MODE  = auto()   # Percakapan + gaze (head_control_module aktif)
    EYE_FOLLOW_MODE = auto()   # Mode eyefollow (FER di Jetson)
    FER_MODE        = auto()   # Mode cermin ekspresi
    WAVE_MODE       = auto()   # Sedang melambai
    ACTION_MODE     = auto()   # Menjalankan Action Page manual dari CLI
    EXPRESSION_MODE = auto()   # Mode ekspresi manual
    ANYA_MODE       = auto()   # Mode civitas detection


# ─────────────────────────────────────────────────────────────────
#  STATE MACHINE NODE
# ─────────────────────────────────────────────────────────────────

class BroneStateMachine(Node):

    # --- KONSTANTA HALAMAN AKSI (ACTION PAGES) ---
    PAGE_STOP = -1
    PAGE_INIT = 5   # Robot berdiri
    PAGE_WAVE = 6   # Lambaian tangan (placeholder — set di Action Editor)

    # Halaman aksi manual yang bisa dipanggil langsung dari CLI.
    # Nomor page mengikuti motion_4095.bin yang diedit via op3_action_editor.
    ACTION_PAGES = {
        10: 'Action Page 10',
        11: 'Action Page 11',
    }
    ACTION_PAGE_DURATION = 5.0   # Estimasi durasi animasi (detik)

    # --- DAFTAR EKSPRESI YANG DIDUKUNG DISPLAY ---
    VALID_EXPRESSIONS = frozenset([
        'happy', 'happier', 'sad', 'cry', 'shock', 'shy', 'speaking', 'idle', 'load'
    ])

    def __init__(self):
        super().__init__('brone_state_machine')

        self.current_state: State = State.BOOT
        self.init_done:     bool  = False

        # Flag one-shot wave untuk mode anya
        self._anya_has_waved: bool = False

        # ─── KONFIGURASI MQTT (Jetson Display) ───────────────────
        self.JETSON_IP       = '192.168.100.2'
        self.MQTT_BROKER_PORT = 1883
        self.MQTT_EXPR_TOPIC  = 'robot/expression'
        self.MQTT_MODE_TOPIC  = 'robot/mode'
        self.MQTT_POWER_TOPIC = 'robot/power'
        # Telemetri dari brone-talk.service (NUC)
        self.MQTT_VOICE_STATUS_TOPIC = 'robot/voice_status'
        self.MQTT_VOICE_STAGE_TOPIC  = 'robot/voice_stage'

        # Umpan balik engine talk. Tanpa ini _handle_talk() hanya tahu bahwa
        # systemd MENERIMA perintah start, bukan bahwa engine siap menjawab.
        self.talk_ready:  bool = False
        self.talk_detail: str  = ''
        self.talk_stage:  str  = '-'
        self._talk_watchdog = None

        self.mqtt_connected: bool = False
        self.mqtt_client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2
        )
        self.mqtt_client.on_disconnect = self._on_mqtt_disconnect
        self.mqtt_client.on_connect    = self._on_mqtt_connect
        self.mqtt_client.on_message    = self._on_mqtt_message

        try:
            self.mqtt_client.connect(self.JETSON_IP, self.MQTT_BROKER_PORT, 60)
            self.mqtt_client.loop_start()
        except Exception as e:
            self.get_logger().error(f'[MQTT] Gagal terhubung ke Jetson: {e}')

        # ─── PUBLISHERS (Robotis Framework — NUC) ─────────────────
        self.module_pub = self.create_publisher(
            String, '/robotis/enable_ctrl_module', 10)
        self.action_pub = self.create_publisher(
            Int32, '/robotis/action/page_num', 10)

        # ─── PUBLISHERS (Locomotion — OrangePi) ───────────────────
        self.cmd_vel_pub = self.create_publisher(Twist, '/cmd_vel', 10)

        # ─── PUBLISHERS (Jetson via DDS) ──────────────────────────
        self.jetson_cmd_pub = self.create_publisher(
            String, '/brone/jetson_cmd', 10)

        # ─── SUBSCRIBERS ──────────────────────────────────────────
        self.command_sub = self.create_subscription(
            String, '/brone/command', self.command_callback, 10)

        self.set_expr_sub = self.create_subscription(
            String, '/brone/set_expression', self.set_expression_callback, 10)

        self.civitas_sub = self.create_subscription(
            String, '/brone/perception/civitas', self.civitas_callback, 10)

        self.status_sub = self.create_subscription(
            String, '/robotis/movement_done', self.movement_done_callback, 10)

        # Timer internal & antrean DDS
        self._dds_timer:      Timer | None = None
        self._init_timer:     Timer | None = None
        self._wave_timer:     Timer | None = None
        self._action_timer:   Timer | None = None
        self._dds_queue:      collections.deque[str] = collections.deque()
        self._pending_timers: list[threading.Timer] = []
        self._timers_lock = threading.Lock()
        self._shutdown_done = False

        self.get_logger().info('=' * 60)
        self.get_logger().info('  BOS v4.0: BRONE State Machine AKTIF')
        self.get_logger().info('  Memulai Auto-Init Sequence...')
        self.get_logger().info('=' * 60)

        # Timer boot — menunggu op3_manager siap
        self.setup_timer: Timer = self.create_timer(3.0, self._boot_check)

    # ================================================================
    #  MQTT CALLBACKS
    # ================================================================

    def _on_mqtt_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self.mqtt_connected = True
            self.get_logger().info(
                f'[MQTT] Terhubung ke Jetson di {self.JETSON_IP}')
            client.subscribe([(self.MQTT_VOICE_STATUS_TOPIC, 1),
                              (self.MQTT_VOICE_STAGE_TOPIC, 0)])
        else:
            self.get_logger().error(f'[MQTT] Koneksi ditolak (rc={rc})')

    def _on_mqtt_disconnect(self, client, userdata, rc, properties=None):
        self.mqtt_connected = False
        self.get_logger().warn(
            f'[MQTT] Koneksi ke Jetson terputus (rc={rc}). '
            'Display tidak bisa dikontrol hingga reconnect.')

    # ================================================================
    #  AUTO-BOOT SEQUENCE
    # ================================================================

    def _boot_check(self) -> None:
        """Cek kesiapan op3_manager sebelum mengambil alih kontrol."""
        topic_list = self.get_topic_names_and_types()
        manager_ready = any(
            '/robotis/enable_ctrl_module' in t[0] for t in topic_list
        )

        if not manager_ready:
            self.get_logger().warn(
                '[BOOT] op3_manager belum terdeteksi. Coba lagi dalam 5 detik...')
            self.setup_timer.timer_period_ns = 5_000_000_000
            return

        self.setup_timer.cancel()
        self.get_logger().info('[BOOT] op3_manager terdeteksi! Melanjutkan...')

        # Suruh Jetson menyalakan display web server
        self._send_jetson_cmd('start_display')

        # Aktifkan action_module sebagai modul default
        self.set_module('action_module')

        # Beri jeda 1.5 detik lalu selesaikan inisialisasi
        self._init_timer = self.create_timer(1.5, self._finish_boot)

    def _finish_boot(self) -> None:
        """Selesaikan boot: nyalakan wajah, tandai sistem siap."""
        self._init_timer.cancel()
        self._init_timer = None

        self.set_face('happy')

        # Kirim power ON berulang agar display pasti menerima
        self._power_on_count = 0
        self._power_on_timer = self.create_timer(1.0, self._send_power_on_repeat)

        self.current_state = State.IDLE
        self.init_done     = True

        self.get_logger().info(
            '[BOOT] Sistem siap. Wajah aktif, menunggu perintah...')
        self.get_logger().info(
            '[BOOT] Ketik "init" untuk berdirikan robot.')

    def _send_power_on_repeat(self) -> None:
        """Kirim power ON berulang agar display pasti menerima."""
        self._power_on_count += 1
        self.set_display_power('on')
        if self._power_on_count >= 5:
            self._power_on_timer.cancel()
            self.get_logger().info('[BOOT] Display power ON dikirim (5x).')

    # ================================================================
    #  FAULT TOLERANCE — CLEANUP PER MODE
    # ================================================================

    def _schedule_timer(self, delay: float, fn) -> threading.Timer:
        """Jadwalkan threading.Timer yang terlacak agar bisa dibatalkan saat cleanup/stop."""
        holder: list[threading.Timer] = []

        def _wrapped():
            with self._timers_lock:
                t = holder[0] if holder else None
                if t is None or t not in self._pending_timers:
                    return
                self._pending_timers.remove(t)
            fn()

        timer = threading.Timer(delay, _wrapped)
        timer.daemon = True
        holder.append(timer)
        with self._timers_lock:
            self._pending_timers.append(timer)
        timer.start()
        return timer

    def _cancel_pending_timers(self) -> None:
        """Batalkan semua threading.Timer tertunda agar tidak mengeksekusi mode lama."""
        with self._timers_lock:
            timers = list(self._pending_timers)
            self._pending_timers.clear()
        for t in timers:
            t.cancel()

    def _cleanup_current_mode(self) -> None:
        """
        Matikan semua program yang berjalan pada mode aktif SEBELUM
        berpindah ke mode baru. Ini adalah mekanisme fault tolerance
        utama agar tidak ada program yang tumpang tindih.
        """
        self._cancel_pending_timers()
        state = self.current_state

        self.get_logger().info(
            f'[CLEANUP] Membersihkan mode: {state.name}')

        if state == State.TALK_MODE:
            self._stop_talk_engine()

        elif state == State.TALK_GAZE_MODE:
            self._stop_talk_engine()
            # Lepas head_control_module agar gaze node tidak lagi menggerakkan kepala
            self.set_module('action_module')

        elif state in (State.EYE_FOLLOW_MODE, State.FER_MODE):
            self._send_jetson_cmd('stop_fer')
            # Kembalikan modul ke action_module (melepas head_control_module)
            self.set_module('action_module')

        elif state == State.ANYA_MODE:
            self._send_jetson_cmd('stop_fer')
            self._send_jetson_cmd('stop_civitas')
            self._anya_has_waved = False

        elif state == State.WAVE_MODE:
            # Wave seharusnya selesai sendiri; batalkan timer jika ada
            if self._wave_timer is not None:
                self._wave_timer.cancel()
                self._wave_timer = None

        elif state == State.ACTION_MODE:
            # Action page seharusnya selesai sendiri; batalkan timer jika ada
            if self._action_timer is not None:
                self._action_timer.cancel()
                self._action_timer = None

        # Reset tampilan display ke default
        self.set_display_mode('default')
        self.set_face('happy')

        self.get_logger().info(f'[CLEANUP] Mode {state.name} dibersihkan.')

    # ================================================================
    #  COMMAND HANDLER
    # ================================================================

    def command_callback(self, msg: String) -> None:
        """
        Router utama perintah dari CLI.

        Guard `init_done`: perintah apapun (kecuali 'stop') akan
        diabaikan jika sistem belum selesai boot. Ini mencegah state
        tidak konsisten saat op3_manager belum sepenuhnya siap.
        """
        command = msg.data.lower().strip()
        self.get_logger().info(
            f'[CMD] Input: "{command}" | State: {self.current_state.name}')

        # Safety guard — tolak semua perintah sebelum boot selesai
        if not self.init_done and command != 'stop':
            self.get_logger().warn(
                f'[CMD] Sistem belum siap. Abaikan: "{command}"')
            return

        # ─── ROUTING ────────────────────────────────────────────
        if command == 'init':
            self._handle_init()

        elif command == 'talk':
            self._handle_talk()

        elif command == 'talkgaze':
            self._handle_talk_gaze()

        elif command == 'eyefollow':
            self._handle_eyefollow()

        elif command == 'fer':
            self._handle_fer()

        elif command == 'wave':
            self._handle_wave()

        elif command == 'expression':
            self._handle_expression()

        elif command == 'anya':
            self._handle_anya()

        elif command == 'stop':
            self._handle_stop()

        elif command.startswith('page:'):
            self._handle_action_page(command[5:])

        else:
            self.get_logger().warn(
                f'[CMD] Perintah tidak dikenal: "{command}"')

    # ================================================================
    #  COMMAND IMPLEMENTATIONS
    # ================================================================

    def _handle_init(self) -> None:
        """
        Berdirikan robot menggunakan Action Page 5.
        Matikan semua program aktif sebelum bergerak.
        """
        self._cleanup_current_mode()
        self.current_state = State.INIT

        # Aktifkan action_module agar bisa menjalankan gerakan
        self.set_module('action_module')

        # Beri jeda 0.5 detik agar modul siap, lalu jalankan gerakan berdiri
        def _do_stand():
            self.play_action(self.PAGE_INIT)
            self.set_face('happy')
            self.set_display_mode('default')
            self.get_logger().info('[INIT] Robot sedang berdiri (Page 5)...')

        self._schedule_timer(0.5, _do_stand)

    def _handle_talk(self) -> None:
        """Mode percakapan: STT -> LLM -> TTS, dijalankan LOKAL di NUC.

        P13: dulu perintah ini dikirim ke Jetson ('start_voice') yang
        menjalankan brone-sst-tts/main.py di sana. Pipeline itu mencari mic
        bernama 'Logitech'/'BRIO', tapi BRIO secara fisik terpasang di NUC,
        bukan di Jetson -- jadi selalu peak_rms=0 (mic tak pernah ketemu).
        brone-talk.service (NUC) sudah menggantikan pipeline itu sepenuhnya
        dan memang punya akses langsung ke BRIO, jadi start di sini saja.
        """
        self._cleanup_current_mode()
        self.current_state = State.TALK_MODE

        self.set_module('action_module')
        self.set_display_mode('conversation')
        self.talk_ready = False
        self.talk_stage = '-'
        self._start_talk_engine()

        self._cancel_talk_watchdog()
        self._talk_watchdog = self.create_timer(
            self.TALK_READY_TIMEOUT, self._talk_watchdog_fire)

        self.get_logger().info(
            '[TALK] brone-talk.service dimulai — menunggu warmup selesai...')

    # Unit systemd --user brone-talk. Varian (mis. brone-talk-v4.service)
    # dipilih lewat env BRONE_TALK_SERVICE tanpa mengubah kode.
    TALK_SERVICE = os.getenv('BRONE_TALK_SERVICE', 'brone-talk.service')

    TALK_GAZE_HEAD_DELAY = 1.0   # detik sebelum head_control_module diaktifkan

    def _handle_talk_gaze(self) -> None:
        """Mode gabungan: percakapan + kepala menatap lawan bicara.

        brone-talk.service dinyalakan seperti `talk`, tapi modul kepala
        diserahkan ke head_control_module supaya brone_gaze_node (dijalankan
        operator dengan -p talk_sync:=true, plus talk_bridge_node) bisa
        menggerakkan kepala. FER Jetson TIDAK dinyalakan: kepala hanya
        boleh punya satu pengendali, yaitu gaze node di NUC.
        """
        self._cleanup_current_mode()
        self.current_state = State.TALK_GAZE_MODE

        self.set_display_mode('conversation')
        self.talk_ready = False
        self.talk_stage = '-'
        self._start_talk_engine()

        def _enable_head():
            # Mode bisa sudah berganti sebelum timer jalan; jangan rebut kepala.
            if self.current_state == State.TALK_GAZE_MODE:
                self.set_module('head_control_module')
        self._schedule_timer(self.TALK_GAZE_HEAD_DELAY, _enable_head)

        self._cancel_talk_watchdog()
        self._talk_watchdog = self.create_timer(
            self.TALK_READY_TIMEOUT, self._talk_watchdog_fire)

        self.get_logger().info(
            '[TALKGAZE] brone-talk.service dimulai + head_control_module. '
            'Pastikan talk_bridge_node dan brone_gaze_node (talk_sync:=true) jalan.')

    # ================================================================
    #  UMPAN BALIK ENGINE TALK (MQTT dari brone-talk.service)
    # ================================================================

    TALK_READY_TIMEOUT = 60.0   # detik; warmup terukur ~14-21s

    def _on_mqtt_message(self, client, userdata, msg) -> None:
        """Terjemahkan telemetri brone-talk menjadi status yang bisa dilihat operator."""
        try:
            payload = json.loads(msg.payload.decode())
        except (json.JSONDecodeError, UnicodeDecodeError):
            return

        if msg.topic == self.MQTT_VOICE_STATUS_TOPIC:
            status = payload.get('status', '?')
            detail = payload.get('detail', '')
            self.talk_detail = detail

            if status == 'ready':
                if not self.talk_ready:
                    self.get_logger().info(
                        f'[TALK] Engine SIAP ({detail}) — Brone siap menjawab.')
                self.talk_ready = True
                self._cancel_talk_watchdog()
            elif status == 'warming':
                self.talk_ready = False
                self.get_logger().info(f'[TALK] Warmup: {detail}')
            elif status == 'error':
                self.talk_ready = False
                self.get_logger().error(f'[TALK] Engine error: {detail}')

        elif msg.topic == self.MQTT_VOICE_STAGE_TOPIC:
            stage = payload.get('stage', '?')
            state = payload.get('state', '')
            self.talk_stage = f'{stage}/{state}'

            if stage == 'listening' and state == 'timeout':
                peak = payload.get('peak_rms') or 0
                if peak < 1:
                    self.get_logger().warn(
                        '[TALK] TIDAK ADA AUDIO (peak_rms=0) — cek mikrofon / device ALSA.')
            elif stage == 'listening' and state == 'low_energy':
                self.get_logger().warn(
                    f"[TALK] Suara terlalu pelan (rms={payload.get('rms')}), diabaikan.")
            elif stage == 'stt' and state == 'done':
                text = payload.get('text') or '(kosong)'
                self.get_logger().info(
                    f"[TALK] STT {(payload.get('ms') or 0) / 1000:.1f}s: {text}")
            elif stage == 'llm' and state == 'done':
                self.get_logger().info(
                    f"[TALK] LLM {(payload.get('ms') or 0) / 1000:.1f}s "
                    f"({payload.get('gen_tokens')} tok)")
            elif stage == 'error':
                self.get_logger().error(
                    f"[TALK] Error di {state}: {payload.get('detail', '')}")

    def _cancel_talk_watchdog(self) -> None:
        if self._talk_watchdog is not None:
            self._talk_watchdog.cancel()
            self._talk_watchdog = None

    def _talk_watchdog_fire(self) -> None:
        """One-shot: peringatkan kalau engine tak kunjung siap."""
        self._cancel_talk_watchdog()
        if self.current_state in (State.TALK_MODE, State.TALK_GAZE_MODE) and not self.talk_ready:
            self.get_logger().error(
                f'[TALK] Engine belum siap setelah {self.TALK_READY_TIMEOUT:.0f}s '
                f'(tahap terakhir: {self.talk_stage}). '
                f'Cek: journalctl --user -u brone-talk -n 50')

    def _start_talk_engine(self) -> None:
        """Nyalakan brone-talk.service (systemd --user) di NUC ini."""
        try:
            result = subprocess.run(
                ['systemctl', '--user', 'start', self.TALK_SERVICE],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                self.get_logger().error(
                    f'[TALK] Gagal start {self.TALK_SERVICE}: {result.stderr.strip()}')
        except Exception as exc:
            self.get_logger().error(f'[TALK] Exception saat start brone-talk.service: {exc}')

    def _stop_talk_engine(self) -> None:
        """Matikan brone-talk.service (systemd --user) di NUC ini."""
        self.talk_ready = False
        self.talk_stage = '-'
        self._cancel_talk_watchdog()
        try:
            result = subprocess.run(
                ['systemctl', '--user', 'stop', self.TALK_SERVICE],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                self.get_logger().error(
                    f'[TALK] Gagal stop {self.TALK_SERVICE}: {result.stderr.strip()}')
        except Exception as exc:
            self.get_logger().error(f'[TALK] Exception saat stop brone-talk.service: {exc}')

    def _handle_eyefollow(self) -> None:
        """
        Mode pelacakan wajah.
        FER dijalankan di Jetson untuk tracking.
        Gaze Node dijalankan manual oleh operator (di luar BOS CLI).
        """
        self._cleanup_current_mode()
        self.current_state = State.EYE_FOLLOW_MODE

        self.set_display_mode('eyefollow')
        self._send_jetson_cmd('start_fer')

        # Aktifkan head_control_module setelah 4 detik (beri waktu FER startup)
        self._schedule_timer(4.0, lambda: self.set_module('head_control_module'))

        self.get_logger().info(
            '[EYEFOLLOW] FER aktif di Jetson. '
            'Jalankan gaze_node secara manual. '
            'head_control_module akan aktif dalam 4 detik.')

    def _handle_fer(self) -> None:
        """Mode cermin ekspresi wajah: FER v2 di Jetson."""
        self._cleanup_current_mode()
        self.current_state = State.FER_MODE

        self.set_display_mode('mirror')
        self._send_jetson_cmd('start_fer')

        # Aktifkan head_control_module setelah 4 detik
        self._schedule_timer(4.0, lambda: self.set_module('head_control_module'))

        self.get_logger().info('[FER] Mode cermin ekspresi aktif.')

    def _handle_wave(self) -> None:
        """
        Lambaian tangan manual. Jalankan ACTION PAGE_WAVE (6).
        Setelah animasi selesai (estimasi 3 detik), kembali ke INIT.
        """
        self._cleanup_current_mode()
        self.current_state = State.WAVE_MODE

        self.set_module('action_module')
        self.set_face('happier')

        def _do_wave():
            self.play_action(self.PAGE_WAVE)
            self.get_logger().info('[WAVE] Lambaian tangan dijalankan (Page 6).')

            # Kembali ke state INIT setelah animasi selesai (~3 detik)
            def _wave_done():
                self.current_state = State.INIT
                self.set_face('happy')
                self.set_display_mode('default')
                self.get_logger().info('[WAVE] Selesai. Kembali ke INIT.')

            self._wave_timer = self.create_timer(3.0, _wave_done)
            # One-shot: batalkan setelah sekali jalan
            orig = self._wave_timer
            def _cancel_wave_timer():
                orig.cancel()
                self._wave_timer = None

            self._schedule_timer(3.1, _cancel_wave_timer)

        self._schedule_timer(0.5, _do_wave)

    def _handle_action_page(self, raw_page: str) -> None:
        """
        Jalankan Action Page manual dari CLI (mis. command `010` / `011`).
        Setelah animasi selesai (ACTION_PAGE_DURATION), kembali ke INIT.
        """
        try:
            page_num = int(raw_page)
        except ValueError:
            self.get_logger().warn(
                f'[ACTION] Nomor page tidak valid: "{raw_page}"')
            return

        if page_num < 0 or page_num > 255:
            self.get_logger().warn(
                f'[ACTION] Page {page_num} di luar jangkauan (0-255).')
            return

        label = self.ACTION_PAGES.get(page_num, f'Action Page {page_num}')

        self._cleanup_current_mode()
        self.current_state = State.ACTION_MODE

        self.set_module('action_module')
        # Wajah 'happier' selama animasi berjalan
        self.set_face('happier')

        def _do_action():
            self.play_action(page_num)
            self.get_logger().info(
                f'[ACTION] {label} dijalankan (Page {page_num}) — wajah happier.')

            def _action_done():
                self.current_state = State.INIT
                # Animasi selesai → wajah kembali ke 'idle'
                self.set_face('idle')
                self.set_display_mode('default')
                self.get_logger().info(
                    f'[ACTION] Page {page_num} selesai. Wajah idle, kembali ke INIT.')

            self._action_timer = self.create_timer(
                self.ACTION_PAGE_DURATION, _action_done)

            # One-shot: batalkan setelah sekali jalan
            orig = self._action_timer

            def _cancel_action_timer():
                orig.cancel()
                self._action_timer = None

            self._schedule_timer(
                self.ACTION_PAGE_DURATION + 0.1, _cancel_action_timer)

        self._schedule_timer(0.5, _do_action)

    def _handle_expression(self) -> None:
        """
        Mode ekspresi manual.
        CLI akan masuk ke sub-prompt interaktif secara mandiri.
        """
        self._cleanup_current_mode()
        self.current_state = State.EXPRESSION_MODE

        self.set_display_mode('default')
        self.get_logger().info(
            '[EXPR] Mode ekspresi aktif. Menunggu perintah dari CLI...')

    def _handle_anya(self) -> None:
        """
        Mode Anya: Civitas UB detection di Jetson.
        Auto wave SATU KALI saat civitas terdeteksi.
        """
        self._cleanup_current_mode()
        self.current_state = State.ANYA_MODE

        self._anya_has_waved = False  # Reset flag one-shot

        self.set_display_mode('default')
        self.set_face('happy')

        # Jalankan kamera + FER + civitas node di Jetson
        self._send_jetson_cmd('start_fer')
        self._send_jetson_cmd('start_civitas')

        self.get_logger().info(
            '[ANYA] Civitas detection aktif. '
            'Menunggu deteksi Civitas UB untuk wave...')

    def _handle_stop(self) -> None:
        """
        Hentikan SEMUA program aktif.
        Tidak mereset posisi robot (tidak memanggil PAGE_INIT).
        """
        self.get_logger().info('[STOP] Menghentikan semua subsistem...')

        # Bersihkan mode aktif terlebih dahulu
        self._cleanup_current_mode()

        # Kirim stop ke seluruh Jetson
        self._send_jetson_cmd('stop_all')

        # Hentikan pergerakan roda
        self.cmd_vel_pub.publish(Twist())

        self.current_state = State.IDLE
        self.set_face('sad')
        self.set_display_mode('default')

        self.get_logger().info('[STOP] Semua subsistem dihentikan. State: IDLE.')

    # ================================================================
    #  EXPRESSION MODE CALLBACK (dari CLI sub-prompt)
    # ================================================================

    def set_expression_callback(self, msg: String) -> None:
        """
        Menerima perintah ekspresi spesifik dari CLI sub-prompt.
        Hanya diproses saat berada di EXPRESSION_MODE.
        """
        if self.current_state != State.EXPRESSION_MODE:
            self.get_logger().warn(
                '[EXPR] Perintah ekspresi diterima tapi bukan di EXPRESSION_MODE. '
                'Abaikan.')
            return

        expression = msg.data.lower().strip()

        if expression not in self.VALID_EXPRESSIONS:
            self.get_logger().warn(
                f'[EXPR] Ekspresi "{expression}" tidak dikenal. '
                f'Tersedia: {sorted(self.VALID_EXPRESSIONS)}')
            return

        self.set_face(expression)
        self.get_logger().info(f'[EXPR] Ekspresi diubah ke: {expression}')

    # ================================================================
    #  CIVITAS DETECTION CALLBACK (Mode Anya)
    # ================================================================

    def civitas_callback(self, msg: String) -> None:
        """
        Menerima data civitas detection dari Jetson.
        Jika civitas terdeteksi dan belum pernah wave, lakukan wave satu kali.
        """
        if self.current_state != State.ANYA_MODE:
            return

        if self._anya_has_waved:
            return  # Sudah wave, tidak perlu lagi

        try:
            data   = json.loads(msg.data)
            status = data.get('status', '')
            score  = float(data.get('score', 0.0))
        except (json.JSONDecodeError, ValueError) as e:
            self.get_logger().warn(f'[ANYA] Gagal parse civitas data: {e}')
            return

        # Threshold: civitas terdeteksi dengan confidence >= 0.7
        CIVITAS_THRESHOLD = 0.7

        if status == 'Civitas UB' and score >= CIVITAS_THRESHOLD:
            self._anya_has_waved = True  # Set flag SEBELUM wave agar tidak race condition

            self.get_logger().info(
                f'[ANYA] Civitas UB terdeteksi! (score={score:.2f}) '
                'Melakukan wave satu kali...')

            self.set_face('happier')
            self.set_module('action_module')

            def _do_anya_wave():
                self.play_action(self.PAGE_WAVE)
                self.get_logger().info('[ANYA] Wave selesai. Kembali ke mode Anya.')
                # Setelah wave, kembali ke ekspresi normal mode anya
                self._schedule_timer(3.5, lambda: self.set_face('happy'))

            self._schedule_timer(0.5, _do_anya_wave)

    # ================================================================
    #  HELPERS — JETSON DDS
    # ================================================================

    def _send_jetson_cmd(self, cmd_str: str, repeat: int = 3) -> None:
        """
        Kirim perintah ke Jetson Manager via DDS, diulang untuk reliability.
        Perintah pertama dikirim langsung; sisa pengulangan masuk antrean
        agar pemanggilan beruntun tidak saling menimpa.
        """
        if rclpy.ok():
            msg = String()
            msg.data = cmd_str
            self.jetson_cmd_pub.publish(msg)

        for _ in range(max(0, repeat - 1)):
            self._dds_queue.append(cmd_str)

        if self._dds_queue and self._dds_timer is None:
            self._dds_timer = self.create_timer(0.3, self._dds_repeat_callback)

        self.get_logger().info(
            f'[DDS] Mengirim "{cmd_str}" ke Jetson ({repeat}x)...')

    def _dds_repeat_callback(self) -> None:
        """Timer callback pengiriman DDS berulang dari antrean."""
        if not self._dds_queue:
            if self._dds_timer is not None:
                self._dds_timer.cancel()
                self._dds_timer = None
            return

        cmd_str = self._dds_queue.popleft()
        if rclpy.ok():
            msg = String()
            msg.data = cmd_str
            self.jetson_cmd_pub.publish(msg)

        if not self._dds_queue and self._dds_timer is not None:
            self._dds_timer.cancel()
            self._dds_timer = None

    # ================================================================
    #  HELPERS — ROBOTIS FRAMEWORK
    # ================================================================

    def set_module(self, module_name: str) -> None:
        """Switch Robotis control module."""
        msg      = String()
        msg.data = module_name
        self.module_pub.publish(msg)
        self.get_logger().info(f'[SYS] Modul diaktifkan: {module_name}')

    def play_action(self, page_num: int) -> None:
        """Trigger eksekusi halaman aksi pada Action Editor."""
        msg      = Int32()
        msg.data = page_num
        self.action_pub.publish(msg)
        self.get_logger().info(f'[SYS] Menjalankan Action Page: {page_num}')

    # ================================================================
    #  HELPERS — MQTT DISPLAY
    # ================================================================

    def set_face(self, expression: str) -> None:
        """
        Kirim perintah ekspresi ke Jetson via MQTT (QoS=1).
        Selalu berhasil meski MQTT tidak terhubung (log error saja).
        """
        try:
            payload = json.dumps({'expression': expression})
            self.mqtt_client.publish(self.MQTT_EXPR_TOPIC, payload, qos=1)
            self.get_logger().info(
                f'[DISPLAY] Ekspresi: {expression}')
        except Exception as e:
            self.get_logger().warn(f'[MQTT] Gagal kirim ekspresi: {e}')

    def set_display_mode(self, mode: str) -> None:
        """Ubah mode display via MQTT (QoS=1)."""
        try:
            payload = json.dumps({
                'mode': mode,
                'timestamp_ms': int(time.time() * 1000)
            })
            self.mqtt_client.publish(self.MQTT_MODE_TOPIC, payload, qos=1)
            self.get_logger().info(f'[DISPLAY] Mode: {mode}')
        except Exception as e:
            self.get_logger().error(f'[MQTT] Gagal kirim mode: {e}')

    def set_display_power(self, onoff: str) -> None:
        """Nyalakan/matikan display via MQTT (QoS=1)."""
        try:
            payload = json.dumps({
                'power': onoff,
                'timestamp_ms': int(time.time() * 1000)
            })
            self.mqtt_client.publish(self.MQTT_POWER_TOPIC, payload, qos=1)
            self.get_logger().info(f'[DISPLAY] Power: {onoff.upper()}')
        except Exception as e:
            self.get_logger().error(f'[MQTT] Gagal kirim power: {e}')

    # ================================================================
    #  CALLBACKS
    # ================================================================

    def movement_done_callback(self, msg: String) -> None:
        """Menerima notifikasi dari Robotis saat gerakan fisik selesai."""
        self.get_logger().info(f'[STATUS] Gerakan selesai: {msg.data}')

    # ================================================================
    #  SHUTDOWN HOOK
    # ================================================================

    def shutdown_hook(self) -> None:
        """
        Pembersihan akhir sebelum node dihancurkan (idempoten).
        Matikan mode aktif, semua subsistem Jetson, dan hentikan roda.
        """
        if self._shutdown_done:
            return
        self._shutdown_done = True

        self.get_logger().info('[SHUTDOWN] Membersihkan semua subsistem...')

        self._cancel_pending_timers()
        self._dds_queue.clear()
        if self._dds_timer is not None:
            self._dds_timer.cancel()
            self._dds_timer = None

        try:
            self._cleanup_current_mode()
        except Exception:
            pass

        # Kirim stop ke Jetson berulang kali agar pasti sampai
        if rclpy.ok():
            msg = String()
            msg.data = 'stop_all'
            for _ in range(5):
                try:
                    self.jetson_cmd_pub.publish(msg)
                except Exception:
                    break
                time.sleep(0.1)

        # Reset display
        self.set_display_mode('default')
        self.set_display_power('off')

        # Hentikan roda
        if rclpy.ok():
            for _ in range(3):
                try:
                    self.cmd_vel_pub.publish(Twist())
                except Exception:
                    break
                time.sleep(0.1)

        self.get_logger().info('[SHUTDOWN] Cleanup selesai.')


# ─────────────────────────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────────────────────────

def main(args=None) -> None:
    rclpy.init(args=args)
    stop_requested = False

    def _handle_sigterm(signum, frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _handle_sigterm)
    node = BroneStateMachine()
    executor = rclpy.executors.SingleThreadedExecutor()
    executor.add_node(node)

    try:
        while not stop_requested and rclpy.ok():
            executor.spin_once(timeout_sec=0.2)
        if stop_requested:
            node.get_logger().info('[SYS] BOS menerima SIGTERM, memulai cleanup...')
    except KeyboardInterrupt:
        node.get_logger().info('[SYS] BOS dihentikan oleh user (Ctrl+C).')
    finally:
        try:
            node.shutdown_hook()
        except Exception:
            pass
        try:
            executor.shutdown()
        except Exception:
            pass
        try:
            node.destroy_node()
        except Exception:
            pass
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()