#!/usr/bin/env python3
"""Live 3-panel view of what the gaze node is doing (run it ON the NUC desktop).

    source /opt/ros/jazzy/setup.bash; source ~/robotis_ws/install/setup.bash
    python3 tools/live_plot.py [--window 60] [--hz 10]

Panels (rolling, last --window seconds):
  1. Head direction (deg)    /robotis/present_joint_states  (= -deg(head_pan):
                             negative = robot's LEFT, positive = robot's RIGHT)
                             + black dots when an audio search starts
  2. Face detected (ya/tidak) /experiment/gaze_metrics participants
  3. DoA (deg)               /audio/cue direction_deg while is_speech
Blue bands = speech detected by the VAD (/audio/cue is_speech).

/experiment/gaze_metrics (faces, search) is only published after the trigger;
head and DoA show immediately. Keys: space = pause/resume, s = save PNG to
data/reports/live_<time>.png, q = quit. Read-only: it never moves the robot.
"""
import argparse
import json
import math
import os
import threading
import time
from collections import deque

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import JointState
from std_msgs.msg import String

try:
    from audio_gaze_msgs.msg import AudioCue
except ImportError:  # robotis_ws not sourced: run without the DoA panel data
    AudioCue = None

HEAD, SPEECH, FACE, SEARCH, DOA = '#f47230', '#257de0', '#00b894', '#1f1f1f', '#257de0'


class Collector(Node):
    def __init__(self, keep):
        super().__init__('live_plot')
        self.t0 = time.time()
        self.lock = threading.Lock()
        n = int(keep * 150)
        self.head = deque(maxlen=n)        # (t, deg)
        self.face = deque(maxlen=n)        # (t, 0/1)
        self.search = deque(maxlen=200)    # t of search start
        self.doa = deque(maxlen=n)         # (t, deg)
        self.speech = deque(maxlen=n)      # (t, 0/1)
        self._searching = False
        self.create_subscription(JointState, '/robotis/present_joint_states', self.on_joint, 10)
        self.create_subscription(String, '/experiment/gaze_metrics', self.on_metrics, 10)
        if AudioCue is not None:
            self.create_subscription(AudioCue, '/audio/cue', self.on_cue, 10)
        else:
            self.get_logger().warn('audio_gaze_msgs not found: source ~/robotis_ws/install/setup.bash for the DoA panel')

    def now(self):
        return time.time() - self.t0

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
            self.face.append((t, 1 if d.get('participants') else 0))
            s = bool(d.get('audio_search_active'))
            if s and not self._searching:
                self.search.append(t)
            self._searching = s

    def on_cue(self, m):
        t = self.now()
        with self.lock:
            self.speech.append((t, 1 if m.is_speech else 0))
            if m.is_speech:
                self.doa.append((t, ((m.direction_deg + 180) % 360) - 180))

    def snapshot(self):
        with self.lock:
            return (list(self.head), list(self.face), list(self.search), list(self.doa), list(self.speech))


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
    a = ap.parse_args()

    rclpy.init()
    node = Collector(a.window)
    ex = MultiThreadedExecutor(num_threads=2)
    ex.add_node(node)
    threading.Thread(target=ex.spin, daemon=True).start()

    plt.rcParams.update({'axes.grid': True, 'grid.color': '#e3e3e3', 'axes.spines.top': False,
                         'axes.spines.right': False, 'font.size': 10})
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(11, 6.5), sharex=True,
                                        gridspec_kw={'height_ratios': [2.2, 1, 1.4]})
    fig.canvas.manager.set_window_title('BRONE live gaze')
    (l_head,) = ax1.plot([], [], color=HEAD, lw=2)
    (p_search,) = ax1.plot([], [], ls='none', marker='o', ms=7, color=SEARCH, label='menoleh ke suara (audio search)')
    (l_face,) = ax2.step([], [], where='post', color=FACE, lw=2)
    (p_doa,) = ax3.plot([], [], ls='none', marker='.', ms=6, color=DOA)
    for ax in (ax1, ax3):
        ax.axhline(0, color='#1f1f1f', lw=0.8, ls='--')
    ax1.set_ylabel('arah kepala (deg)\n− kiri / + kanan robot')
    ax1.legend(loc='upper right', frameon=False)
    ax2.set_ylim(-0.15, 1.15); ax2.set_yticks([0, 1], ['tidak', 'ya']); ax2.set_ylabel('wajah')
    ax3.set_ylim(-180, 180); ax3.set_yticks([-180, -90, 0, 90, 180]); ax3.set_ylabel('DoA (deg)')
    ax3.set_xlabel('waktu (s)')
    status = fig.text(0.01, 0.005, '', fontsize=9, color='#5c5c5c')
    state = {'paused': False, 'patches': []}

    def update(_):
        if state['paused']:
            return
        head, face, search, doa, speech = node.snapshot()
        t1 = node.now(); t0 = max(0.0, t1 - a.window)
        for p in state['patches']:
            p.remove()
        state['patches'] = [ax.axvspan(s, e, color=SPEECH, alpha=0.12, lw=0)
                            for s, e in bands(speech, t0) for ax in (ax1, ax2, ax3)]
        win = lambda xs: [p for p in xs if p[0] >= t0]
        h = win(head); f = win(face); d = win(doa)
        l_head.set_data([p[0] for p in h], [p[1] for p in h])
        l_face.set_data([p[0] for p in f], [p[1] for p in f])
        p_doa.set_data([p[0] for p in d], [p[1] for p in d])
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
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    try:
        plt.show()
    finally:
        ex.shutdown(); node.destroy_node(); rclpy.try_shutdown()


if __name__ == '__main__':
    main()
