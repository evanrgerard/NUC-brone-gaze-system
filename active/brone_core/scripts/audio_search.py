"""[SEARCH] Pencarian suara dengan arah terkunci + waktu tunggu (dwell).

Dipakai brone_gaze_node.py di audio_mode 'fusion_search' bila
audio_search_dwell_sec > 0 atau audio_search_sweep_deg > 0. Bila keduanya 0
(default) node memakai perilaku lama: kepala mengikuti cue suara tiap frame
dan berhenti begitu cue basi (> 0,5 s).

State:
  idle    -> ada suara yang tidak cocok dengan orang terlihat: kunci arahnya
             (lock_deg, kerangka badan) lalu ke 'turning'.
  turning -> kepala menuju lock_deg. Jeda bicara diabaikan. Sampai
             (|kepala - lock| <= arrive_tol_deg) atau turn_timeout habis
             -> 'dwell'.
  dwell   -> menunggu orang di sekitar lock_deg:
             - sweep_deg = 0: kepala diam di lock_deg selama dwell_sec;
             - sweep_deg > 0: kepala menyapu lock-sweep -> lock+sweep -> lock
               (berbasis SUDUT, bukan detik); selesai setelah titik terakhir.
             Ada orang dalam match_tol_deg dari lock -> 'idle' (found,
             tracking biasa mengambil alih). Waktu / sapuan habis -> 'idle'
             (timeout, mendengarkan lagi).

Interupsi (berlaku di turning dan dwell, supaya pencarian tidak "mengunci mati"):
  speaker   (interrupt_speaker=True) -> ada orang TERLIHAT yang suaranya cocok
             dan letaknya jauh dari lock (> match_tol_deg): yang bicara sudah
             ada di kamera -> lepas, FIS/tracking biasa yang memilih.
  relock    (relock_deg > 0) -> suara tak-cocok dari arah lain (> relock_deg
             dari lock) bertahan relock_sec -> kunci arah baru, mulai menoleh
             lagi. Suara sesaat (ketukan, satu frame salah) tidak memindahkan.

Semua sudut dalam derajat, kerangka badan: 0 = depan, + = kanan robot.
Murni Python (tanpa ROS) supaya bisa dites.
"""


class AudioSearch:
    IDLE, TURNING, DWELL = 'idle', 'turning', 'dwell'

    def __init__(self, dwell_sec=0.0, turn_timeout_sec=10.0, arrive_tol_deg=5.0,
                 match_tol_deg=15.0, max_az_deg=80.2, sweep_deg=0.0,
                 interrupt_speaker=True, relock_deg=30.0, relock_sec=0.5):
        self.dwell_sec = float(dwell_sec)
        self.turn_timeout_sec = float(turn_timeout_sec)
        self.arrive_tol_deg = float(arrive_tol_deg)
        self.match_tol_deg = float(match_tol_deg)
        self.max_az_deg = float(max_az_deg)
        self.sweep_deg = float(sweep_deg)
        self.interrupt_speaker = bool(interrupt_speaker)
        self.relock_deg = float(relock_deg)
        self.relock_sec = float(relock_sec)
        self.state = self.IDLE
        self.lock_deg = None
        self.last_lock_deg = None   # untuk log setelah kembali ke idle
        self.state_since = 0.0
        self.waypoints = []         # sisa titik sapuan (sweep_deg > 0)
        self._other_since = None    # sejak kapan suara dari arah lain terdengar
        self.events = []            # kejadian pada panggilan update() terakhir (untuk log)

    @property
    def enabled(self):
        return self.dwell_sec > 0.0 or self.sweep_deg > 0.0

    @property
    def locked(self):
        return self.state != self.IDLE

    @staticmethod
    def _diff(a, b):
        return abs((a - b + 180.0) % 360.0 - 180.0)

    def _clamp(self, az):
        return max(-self.max_az_deg, min(self.max_az_deg, az))

    def _go(self, state, now, event):
        self.state, self.state_since = state, now
        self.events.append(event)
        if state == self.IDLE:
            self.lock_deg, self.waypoints, self._other_since = None, [], None

    def _lock(self, now, deg, event):
        self.lock_deg = self.last_lock_deg = float(deg)
        self.waypoints, self._other_since = [], None
        self._go(self.TURNING, now, event)
        return self.lock_deg

    def _start_dwell(self, now, event):
        self._go(self.DWELL, now, event)
        if self.sweep_deg > 0:
            pts = [self._clamp(self.lock_deg - self.sweep_deg),
                   self._clamp(self.lock_deg + self.sweep_deg),
                   self._clamp(self.lock_deg)]
            self.waypoints = [p for i, p in enumerate(pts) if i == 0 or abs(p - pts[i - 1]) > 1e-6]

    def update(self, now, unmatched_cue_deg, person_az_deg, head_az_deg, speaker_az_deg=()):
        """Satu langkah per frame.

        unmatched_cue_deg: arah suara yang TIDAK cocok dengan orang terlihat
                           (None bila tidak ada / cocok / basi).
        person_az_deg:     arah semua orang terlihat (kerangka badan).
        head_az_deg:       arah kepala sekarang (kerangka badan, terukur).
        speaker_az_deg:    arah orang terlihat yang suaranya COCOK dengan cue.
        Mengembalikan arah yang harus dituju kepala, atau None bila tidak
        sedang mencari.
        """
        self.events = []
        if self.state == self.IDLE:
            if unmatched_cue_deg is None:
                return None
            return self._lock(now, unmatched_cue_deg, 'lock')

        # --- interupsi ---
        if self.interrupt_speaker and any(
                self._diff(az, self.lock_deg) > self.match_tol_deg for az in speaker_az_deg):
            self._go(self.IDLE, now, 'speaker')
            return None
        if self.relock_deg > 0 and unmatched_cue_deg is not None \
                and self._diff(unmatched_cue_deg, self.lock_deg) > self.relock_deg:
            if self._other_since is None:
                self._other_since = now
            if now - self._other_since >= self.relock_sec:
                return self._lock(now, unmatched_cue_deg, 'relock')
        else:
            self._other_since = None

        # kepala tidak bisa melewati batas pan -> "sampai" diukur ke titik terjauh
        reach = self._clamp(self.lock_deg)

        if self.state == self.TURNING:
            if self._diff(head_az_deg, reach) <= self.arrive_tol_deg:
                self._start_dwell(now, 'arrive')
            elif now - self.state_since >= self.turn_timeout_sec:
                self._start_dwell(now, 'turn_timeout')
            else:
                return self.lock_deg

        # DWELL (termasuk yang baru masuk pada frame ini)
        if any(self._diff(az, self.lock_deg) <= self.match_tol_deg for az in person_az_deg):
            self._go(self.IDLE, now, 'found')
            return None
        if self.sweep_deg > 0:
            while self.waypoints and self._diff(head_az_deg, self.waypoints[0]) <= self.arrive_tol_deg:
                self.waypoints.pop(0)
            # turn_timeout juga membatasi seluruh sapuan (kepala macet / batas pan)
            if not self.waypoints or now - self.state_since >= self.turn_timeout_sec:
                self._go(self.IDLE, now, 'timeout')
                return None
            return self.waypoints[0]
        if now - self.state_since >= self.dwell_sec:
            self._go(self.IDLE, now, 'timeout')
            return None
        return self.lock_deg
