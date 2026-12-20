#!/usr/bin/env python3
"""Live view (camera, top view, 3 time panels) of what the gaze node is doing (run it ON the NUC desktop).

    source /opt/ros/jazzy/setup.bash; source ~/brone/03_gaze/gaze_ws/install/setup.bash
    ~/brone/07_shared/ros_venv/bin/python3 tools/live_plot.py [--window 60] [--hz 10] [--camera TOPIC|none] [--params YAML]

    (system python3 on the NUC cannot import matplotlib: ~/.local numpy 2.x vs the
    system matplotlib; the gaze node's ~/ros_venv has matching matplotlib/numpy.)

Panels (rolling, last --window seconds):
  1. Head direction (deg)    /robotis/present_joint_states  (= -deg(head_pan):
                             negative = robot's LEFT, positive = robot's RIGHT)
                             + black dots when an audio search starts
  2. Face detected (ya/tidak) /experiment/gaze_metrics participants
  3. DoA (deg)               /audio/cue direction_deg while is_speech, coloured by
                             what happened to each cue (same rules as the nodes):
       biru        dipakai gaze sebagai input (arah baru, conf DoA >= min_doa_confidence)
       biru muda o dipakai, tapi arah WARISAN: conf DoA < min_doa_confidence, gcc_phat
                   mengirim ulang arah bagus terakhir (bukan hasil ukur baru)
       abu-abu     diabaikan gaze: conf < audio_min_confidence (--audio-conf)
       merah x     diabaikan gaze: robot sendiri sedang bicara (talk_sync)
       abu muda    tidak dipakai: gaze memakai audio_mode 'off' (kondisi V)
     min_doa_confidence dibaca dari --params (real_audio_params.yaml); ambang
     gaze dan status talk dari /experiment/gaze_metrics terakhir (sebelum trigger
     dianggap ambang 0, tanpa talk).
Blue bands = speech detected by the VAD (/audio/cue is_speech).
Top view (bottom-left): the robot seen from above, facing UP. Orange arrow = where
the head points, orange wedge = camera field of view (±39°), blue arrow = latest
speech direction (DoA, shown for 1 s). Angles: 0° = front, − = robot's LEFT
(your right when you face the robot), + = robot's RIGHT, ±180° = behind.
Left: live camera, default /gaze_model/annotated_image (the gaze node's view with
person boxes, TARGET label and FIS score); --camera /image_raw for the raw
camera, --camera none to hide it. Images are subscribed BEST_EFFORT, depth 1:
a RELIABLE image subscriber stalled the gaze node's publisher in testing.

/experiment/gaze_metrics (faces, search) is only published after the trigger;
head and DoA show immediately. State line (top) + terminal print on every change:
TRACK / ATTEND target, SEARCH (ikuti suara / terkunci), DWELL / SWEEP, IDLE, plus
audio (BICARA arah, cocok / tidak cocok) and number of people. Keys: space = pause/resume, s = save PNG to
data/reports/live_<time>.png, q = quit. Read-only: it never moves the robot.
"""
import argparse
import json
import math
import os
import re
import threading
import time
from collections import deque

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
import numpy as np
import matplotlib.gridspec as gridspec
from sensor_msgs.msg import JointState
from std_msgs.msg import String

try:
    from audio_gaze_msgs.msg import AudioCue
except ImportError:  # robotis_ws not sourced: run without the DoA panel data
    AudioCue = None

HEAD, SPEECH, FACE, SEARCH, DOA = '#f47230', '#257de0', '#00b894', '#1f1f1f', '#257de0'
# [CUE] kelompok titik suara: kunci -> (label legend, warna, marker, ukuran, terisi)
CUE_CLS = {
    'pakai':   ('dipakai (input)',               '#257de0', 'o', 4.5, True),
    'warisan': ('dipakai · arah warisan',        '#7fb3ef', 'o', 5.5, False),
    'conf':    ('diabaikan: conf < ambang gaze', '#8c8c8c', 'o', 4.5, True),
    'talk':    ('diabaikan: robot bicara',       '#d64545', 'x', 6.0, True),
    'off':     ('tidak dipakai: audio off',      '#c4c4c4', 'o', 4.0, True),
}
CUE_WHY = {'warisan': 'arah warisan', 'conf': 'DIABAIKAN: conf rendah',
           'talk': 'DIABAIKAN: robot bicara', 'off': 'tidak dipakai: audio off'}


def read_min_doa_conf(path, default=0.3):
    """min_doa_confidence of gcc_phat_node from real_audio_params.yaml (no yaml import needed)."""
    try:
        with open(os.path.expanduser(path)) as f:
            m = re.search(r'^\s*min_doa_confidence:\s*([0-9.]+)', f.read(), re.M)
        return float(m.group(1)) if m else default
    except OSError:
        return default


class Collector(Node):
    def __init__(self, keep, camera, min_doa_conf=0.3):
        super().__init__('live_plot')
        self.min_doa_conf = min_doa_conf
        self.image = None
        self.t0 = time.time()
        self.lock = threading.Lock()
        n = int(keep * 150)
        self.head = deque(maxlen=n)        # (t, deg)
        self.face = deque(maxlen=n)        # (t, 0/1)
        self.search = deque(maxlen=200)    # t of search start
        self.doa = deque(maxlen=n)         # (t, deg, kelompok CUE_CLS)
        self.speech = deque(maxlen=n)      # (t, 0/1)
        self._searching = False
        self.gz = {}        # latest /experiment/gaze_metrics (for the state line)
        self.gz_t = -1e9
        self.people = []    # latest participants [{id, azimuth_deg, score, is_speaking, ...}]
        self.target_id = None
        self.cue = None     # latest (t, is_speech, direction_deg, confidence, kelompok)
        self.create_subscription(JointState, '/robotis/present_joint_states', self.on_joint, 10)
        self.create_subscription(String, '/experiment/gaze_metrics', self.on_metrics, 10)
        if camera and camera != 'none':
            qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT,
                             durability=DurabilityPolicy.VOLATILE)
            self.create_subscription(Image, camera, self.on_image, qos)
        if AudioCue is not None:
            self.create_subscription(AudioCue, '/audio/cue', self.on_cue, 10)
        else:
            self.get_logger().warn('audio_gaze_msgs not found: source ~/brone/03_gaze/gaze_ws/install/setup.bash for the DoA panel')

    def now(self):
        return time.time() - self.t0

    def on_image(self, m):
        try:
            buf = np.frombuffer(m.data, dtype=np.uint8).reshape(m.height, m.step)
            if m.encoding in ('bgr8', 'rgb8'):
                img = buf[:, :m.width * 3].reshape(m.height, m.width, 3)
                img = img[:, :, ::-1] if m.encoding == 'bgr8' else img
            elif m.encoding == 'mono8':
                img = np.repeat(buf[:, :m.width, None], 3, axis=2)
            elif m.encoding in ('yuv422_yuy2', 'yuyv'):  # usb_cam raw: show luma only
                img = np.repeat(buf[:, :m.width * 2:2, None], 3, axis=2)
            else:
                return
            if img.shape[1] > 640:  # keep drawing cheap
                k = int(np.ceil(img.shape[1] / 640)); img = img[::k, ::k]
            with self.lock:
                self.image = np.ascontiguousarray(img)
        except ValueError:
            pass

    def on_joint(self, m):
        if 'head_pan' in m.name:
            with self.lock:
                self.head.append((self.now(), -math.degrees(m.position[m.name.index('head_pan')])))

    def on_metrics(self, m):
        try:
            d = json.loads(m.data)
        except ValueError:
            return
        t = self.now()
        with self.lock:
            self.gz, self.gz_t = d, t
            self.people = d.get('participants') or []
            self.target_id = d.get('target_id')
            self.face.append((t, 1 if d.get('participants') else 0))
            s = bool(d.get('audio_search_active'))
            if s and not self._searching:
                self.search.append(t)
            self._searching = s

    def classify(self, conf):
        """Kelompok satu cue bicara, dengan aturan yang sama seperti gaze node
        (get_active_audio_cue) dan gcc_phat_node (min_doa_confidence). Dipanggil di bawah lock."""
        gz = self.gz if self.now() - self.gz_t <= 1.5 else {}
        if gz.get('audio_mode') == 'off':
            return 'off'
        if gz.get('talk_speaking'):
            return 'talk'
        if conf < float(gz.get('audio_min_confidence') or 0.0):
            return 'conf'
        return 'warisan' if conf < self.min_doa_conf else 'pakai'

    def on_cue(self, m):
        t = self.now()
        deg = ((m.direction_deg + 180) % 360) - 180
        with self.lock:
            cls = self.classify(float(m.confidence)) if m.is_speech else None
            self.cue = (t, bool(m.is_speech), deg, float(m.confidence), cls)
            self.speech.append((t, 1 if m.is_speech else 0))
            if m.is_speech:
                self.doa.append((t, deg, cls))

    def state(self):
        """(label, colour, detail) of what the system is doing right now."""
        with self.lock:
            d, age, cue = dict(self.gz), self.now() - self.gz_t, self.cue
        now = self.now()
        sd = lambda v: f'{v:+.0f}°'
        if cue is None or now - cue[0] > 1.0:
            audio = 'audio: tidak ada /audio/cue'
        elif cue[1]:
            audio = f'audio: BICARA {sd(cue[2])} (conf {cue[3]:.2f})'
            if cue[4] in CUE_WHY:
                audio += f' [{CUE_WHY[cue[4]]}]'
        else:
            audio = 'audio: diam'
        if age > 1.5:
            return ('GAZE BELUM AKTIF' if self.gz_t < 0 else 'GAZE BERHENTI', '#8a8a8a',
                    audio + '   ·   gaze_metrics belum ada (tunggu trigger)' if self.gz_t < 0 else audio)
        people = d.get('participants') or []
        tgt = d.get('target_id')
        st, lock = d.get('audio_search_state') or 'idle', d.get('audio_search_lock_deg')
        if st == 'turning':
            lab, col = f'SEARCH → {sd(lock)} (terkunci)', '#7b4fd1'
        elif st == 'dwell':
            w = d.get('audio_search_sweep_deg') or 0
            lab, col = (f'SWEEP ±{w:.0f}° di {sd(lock)}' if w else f'DWELL di {sd(lock)}'), '#5a3ba6'
        elif d.get('audio_search_active'):
            lab, col = f'SEARCH ikuti suara {sd(d.get("audio_direction_deg") or 0)}', '#7b4fd1'
        elif not people:
            lab, col = 'IDLE · tidak ada orang', '#8a8a8a'
        elif d.get('is_on_target'):
            lab, col = f'TRACK target {tgt}', '#3e5c8f'
        else:
            lab, col = f'ATTEND target {tgt} (menoleh)', '#2459d6'
        if d.get('audio_active'):
            audio += ' · cocok dgn orang' if d.get('audio_matched_any') else ' · TIDAK cocok'
        pinfo = '  '.join(f'[{"★" if p["id"] == tgt else " "}{p["id"]} S:{p["score"]:.2f}'
                          f'{" BIC" if p.get("is_speaking") else ""}]'
                          for p in people) if people else 'tidak ada'
        det = (f'{len(people)} orang: {pinfo} · {audio} · kepala {d.get("head_azimuth_deg", 0):+.1f}°'
               f' · mode {d.get("audio_mode")}')
        return lab, col, det

    def snapshot(self):
        with self.lock:
            return (list(self.head), list(self.face), list(self.search), list(self.doa), list(self.speech),
                    self.image, list(self.people), self.target_id)


def bands(samples, t_lo):
    """(start, end) intervals where the 0/1 series is 1."""
    out, start = [], None
    for t, v in samples:
        if v and start is None:
            start = t
        elif not v and start is not None:
            out.append((start, t)); start = None
    if start is not None and samples:
        out.append((start, samples[-1][0]))
    return [(a, b) for a, b in out if b >= t_lo]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--window', type=float, default=60.0)
    ap.add_argument('--hz', type=float, default=10.0)
    ap.add_argument('--camera', default='/gaze_model/annotated_image',
                    help="image topic for the left panel, or 'none'")
    ap.add_argument('--params', default='~/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml',
                    help='real_audio_params.yaml, for min_doa_confidence of gcc_phat_node')
    ap.add_argument('--cam-scale', type=float, default=1.0,
                    help='camera panel size, 1.0 = default; e.g. 1.8 for a bigger image')
    a = ap.parse_args()
    k = max(0.5, a.cam_scale)

    rclpy.init()
    min_doa = read_min_doa_conf(a.params)
    node = Collector(a.window, a.camera, min_doa)
    print(f'min_doa_confidence = {min_doa:.2f} (dari {a.params}; titik di bawahnya = arah warisan)', flush=True)
    ex = MultiThreadedExecutor(num_threads=2)
    ex.add_node(node)
    threading.Thread(target=ex.spin, daemon=True).start()

    plt.rcParams.update({'axes.grid': True, 'grid.color': '#e3e3e3', 'axes.spines.top': False,
                         'axes.spines.right': False, 'font.size': 10})
    cam = a.camera and a.camera != 'none'
    fig = plt.figure(figsize=(16 + 6 * (k - 1) if cam else 16, 8 + 3 * (k - 1) if cam else 6.5))
    outer = gridspec.GridSpec(1, 2, width_ratios=[k, 1.45] if cam else [0.6, 1.45], wspace=0.14, figure=fig)
    right = gridspec.GridSpecFromSubplotSpec(3, 1, subplot_spec=outer[0, 1],
                                             height_ratios=[2.2, 1, 1.4], hspace=0.12)
    left = gridspec.GridSpecFromSubplotSpec(3 if cam else 2, 1, subplot_spec=outer[0, 0],
                                            height_ratios=[1.4 * k - 0.4, 1.25, 0.32] if cam else [1, 0.32], hspace=0.42)
    ax1 = fig.add_subplot(right[0]); ax2 = fig.add_subplot(right[1], sharex=ax1); ax3 = fig.add_subplot(right[2], sharex=ax1)
    axc = None; im_art = None
    # top view of the robot: 0 deg up, clockwise positive (= robot's right)
    axp = fig.add_subplot(left[1 if cam else 0], projection='polar')
    axp.set_theta_zero_location('N'); axp.set_theta_direction(-1)
    axp.set_thetagrids([0, 45, 90, 135, 180, 225, 270, 315],
                       ['0°\ndepan', '+45°', '+90°\nKANAN robot', '+135°', '±180°\nbelakang', '−135°',
                        '−90°\nKIRI robot', '−45°'], fontsize=8)
    axp.set_ylim(0, 1.25); axp.set_yticks([]); axp.grid(color='#e3e3e3')
    axp.scatter([0], [0], s=900, color='#d9d9d9', edgecolor='#5c5c5c', zorder=3)
    axp.text(0, 0, 'robot', ha='center', va='center', fontsize=8, zorder=4)
    (l_dir,) = axp.plot([], [], color=HEAD, lw=3, solid_capstyle='round', label='arah kepala', zorder=5)
    (l_doa,) = axp.plot([], [], color=DOA, lw=2.5, ls='--', label='arah suara (DoA)', zorder=5)
    (p_doa2,) = axp.plot([], [], 'o', color=DOA, ms=8, zorder=6)
    axp.fill_between([], [], color=HEAD, alpha=0.15, label='pandangan kamera ±39°')
    axp.set_title('Dilihat dari atas · robot menghadap ke atas', fontsize=9, color='#1f1f1f', pad=12)
    # text strip under the top view: current direction, legend, meaning of +/-
    axt = fig.add_subplot(left[2 if cam else 1]); axt.set_axis_off()
    t_dir = axt.text(0.5, 0.95, '', transform=axt.transAxes, ha='center', va='top', fontsize=9.5, fontweight='bold')
    axt.legend(*axp.get_legend_handles_labels(), loc='center', bbox_to_anchor=(0.5, 0.45), ncol=3, fontsize=8,
               frameon=False, handlelength=1.6, columnspacing=1.0)
    axt.text(0.5, 0.0, '− = kiri robot (kananmu bila berhadapan dengan robot)   ·   + = kanan robot',
             transform=axt.transAxes, ha='center', va='bottom', fontsize=8, color='#5c5c5c')
    if cam:
        axc = fig.add_subplot(left[0]); axc.set_axis_off(); axc.set_title(a.camera, fontsize=9, color='#5c5c5c')
        im_art = axc.imshow(np.zeros((240, 320, 3), dtype=np.uint8))
        axc.text(0.5, 0.5, 'menunggu gambar ...', transform=axc.transAxes, ha='center', color='#9c9c9c')
    fig.canvas.manager.set_window_title('BRONE live gaze')
    (l_head,) = ax1.plot([], [], color=HEAD, lw=2)
    (p_search,) = ax1.plot([], [], ls='none', marker='o', ms=7, color=SEARCH, label='menoleh ke suara (audio search)')
    (l_face,) = ax2.step([], [], where='post', color=FACE, lw=2)
    p_cls = {}
    for k, (lbl, c, mk, ms, filled) in CUE_CLS.items():
        (p_cls[k],) = ax3.plot([], [], ls='none', marker=mk, ms=ms, color=c, label=lbl,
                               markerfacecolor=c if filled else 'white', markeredgewidth=1.2 if mk == 'x' or not filled else 0.6,
                               zorder=4 if k == 'pakai' else 3)
    leg3 = ax3.legend(loc='upper left', bbox_to_anchor=(0.0, 1.02), ncol=5, fontsize=7.5, frameon=False,
                      handletextpad=0.3, columnspacing=0.9, markerscale=1.2)
    for ax in (ax1, ax3):
        ax.axhline(0, color='#1f1f1f', lw=0.8, ls='--')
    ax1.set_ylabel('arah kepala (deg)\n− kiri / + kanan robot')
    ax1.legend(loc='upper right', frameon=False)
    ax2.set_ylim(-0.15, 1.15); ax2.set_yticks([0, 1], ['tidak', 'ya']); ax2.set_ylabel('wajah')
    ax3.set_ylim(-180, 180); ax3.set_yticks([-180, -90, 0, 90, 180]); ax3.set_ylabel('DoA (deg)')
    ax3.set_xlabel('waktu (s)')
    status = fig.text(0.01, 0.005, '', fontsize=9, color='#5c5c5c')
    # state line (top): what the gaze node is doing now; also printed to the terminal on change
    t_state = fig.text(0.43, 0.982, '', fontsize=11, fontweight='bold', color='white', va='top',
                       bbox=dict(boxstyle='round,pad=0.35', fc='#8a8a8a', ec='none'))
    t_state_det = fig.text(0.43 + 0.005, 0.945, '', fontsize=9, color='#3c3c3c', va='top')
    state = {'paused': False, 'patches': [], 'wedge': None, 'last_state': None, 'person_arts': []}

    def update(_):
        if state['paused']:
            return
        head, face, search, doa, speech, image, people, target_id = node.snapshot()
        lab, col, det = node.state()
        t_state.set_text(lab); t_state.get_bbox_patch().set_facecolor(col); t_state_det.set_text(det)
        if lab != state['last_state']:
            print(f'[{time.strftime("%H:%M:%S")}] {lab:<32} | {det}', flush=True)
            state['last_state'] = lab
        if im_art is not None and image is not None:
            if im_art.get_array().shape != image.shape:
                im_art.set_extent((0, image.shape[1], image.shape[0], 0)); axc.set_xlim(0, image.shape[1]); axc.set_ylim(image.shape[0], 0)
            for t in list(axc.texts):  # drop the 'waiting' note once a frame arrived
                t.remove()
            im_art.set_data(image)
        t1 = node.now(); t0 = max(0.0, t1 - a.window)
        # top view: head arrow, camera wedge, latest DoA (only if speech in the last 1 s)
        if state['wedge'] is not None:
            state['wedge'].remove(); state['wedge'] = None
        txt = []
        if head:
            hd = head[-1][1]; th = math.radians(hd)
            l_dir.set_data([th, th], [0, 1.0])
            ws = np.radians(np.linspace(hd - 39, hd + 39, 40))
            state['wedge'] = axp.fill_between(ws, 0, 1.0, color=HEAD, alpha=0.15, lw=0)
            side = 'depan' if abs(hd) < 3 else ('KIRI robot' if hd < 0 else 'KANAN robot')
            txt.append(f'kepala {hd:+.1f}° ({side})')
        if doa and t1 - doa[-1][0] <= 1.0:
            dd, dc = doa[-1][1], doa[-1][2]; td = math.radians(dd)
            ccol = CUE_CLS.get(dc, CUE_CLS['pakai'])[1]
            l_doa.set_data([td, td], [0, 1.15]); p_doa2.set_data([td], [1.15])
            l_doa.set_color(ccol); p_doa2.set_color(ccol)
            txt.append(f'suara {dd:+.0f}°' + (f' ({CUE_WHY[dc]})' if dc in CUE_WHY else ''))
        else:
            l_doa.set_data([], []); p_doa2.set_data([], [])
            txt.append('suara: –')
        for art in state['person_arts']:
            art.remove()
        state['person_arts'] = []
        for p in people:
            az = p.get('azimuth_deg', 0.0)
            sc = p.get('score', 0.0)
            pid = p.get('id', '?')
            is_tgt = pid == target_id
            clr = '#e03030' if is_tgt else '#00b894'
            th = math.radians(az)
            mk = axp.scatter([th], [0.75], s=120 + sc * 200, color=clr,
                             edgecolor='#1f1f1f' if is_tgt else clr, linewidths=1.5 if is_tgt else 0.5, zorder=7)
            lb = axp.text(th, 0.95, f'{pid}:{sc:.2f}' + (' BIC' if p.get('is_speaking') else ''),
                          ha='center', va='center', fontsize=7, fontweight='bold' if is_tgt else 'normal',
                          color=clr, zorder=8)
            state['person_arts'].extend([mk, lb])
        t_dir.set_text('   ·   '.join(txt))
        for p in state['patches']:
            p.remove()
        state['patches'] = [ax.axvspan(s, e, color=SPEECH, alpha=0.12, lw=0)
                            for s, e in bands(speech, t0) for ax in (ax1, ax2, ax3)]
        win = lambda xs: [p for p in xs if p[0] >= t0]
        h = win(head); f = win(face); d = win(doa)
        l_head.set_data([p[0] for p in h], [p[1] for p in h])
        l_face.set_data([p[0] for p in f], [p[1] for p in f])
        for i, (k, art) in enumerate(p_cls.items()):
            pts = [p for p in d if p[2] == k]
            art.set_data([p[0] for p in pts], [p[1] for p in pts])
            leg3.get_texts()[i].set_text(f'{CUE_CLS[k][0]} ({len(pts)})')
        # search dots sit on the head curve at the moment the search started
        st = [s for s in search if s >= t0]
        def head_at(t):
            near = min(h, key=lambda p: abs(p[0] - t)) if h else (t, 0)
            return near[1]
        p_search.set_data(st, [head_at(s) for s in st])
        ax1.set_xlim(t0, max(t0 + a.window, t1))
        if h:
            lo, hi = min(p[1] for p in h), max(p[1] for p in h)
            pad = max(5.0, 0.15 * (hi - lo))
            ax1.set_ylim(lo - pad, hi + pad)
        status.set_text(f'head {len(head)} · gaze_metrics {len(face)} · audio/cue {len(speech)} pesan'
                        + ('' if face else '  (gaze_metrics muncul setelah trigger)')
                        + '   [spasi] jeda  [s] simpan PNG  [q] keluar')

    def on_key(ev):
        if ev.key == ' ':
            state['paused'] = not state['paused']
        elif ev.key == 's':
            out = os.path.join(os.path.dirname(__file__), '..', 'data', 'reports')
            os.makedirs(out, exist_ok=True)
            path = os.path.abspath(os.path.join(out, time.strftime('live_%Y%m%d_%H%M%S.png')))
            fig.savefig(path, dpi=300, bbox_inches='tight')
            print('saved', path)
    fig.canvas.mpl_connect('key_press_event', on_key)

    anim = FuncAnimation(fig, update, interval=int(1000 / a.hz), cache_frame_data=False)  # noqa: F841
    fig.subplots_adjust(left=0.06, right=0.98, top=0.90, bottom=0.08)
    try:
        plt.show()
    finally:
        ex.shutdown(); node.destroy_node(); rclpy.try_shutdown()


if __name__ == '__main__':
    main()
