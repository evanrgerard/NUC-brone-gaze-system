#!/usr/bin/env python3
"""Kalibrasi DoA otomatis + interaktif (jalankan di NUC).

    source /opt/ros/jazzy/setup.bash; source ~/brone/03_gaze/gaze_ws/install/setup.bash
    python3 ~/brone/03_gaze/brone_gaze_tools/tools/doa_autocal.py
    python3 ~/brone/03_gaze/brone_gaze_tools/tools/doa_autocal.py --angles=-60,-30,0,30,60 --secs 10

Yang dikerjakan sendiri oleh skrip:
  1. backup real_audio_params.yaml, set mic_array_yaw_offset_deg = 0;
  2. menyalakan real_mic_array_node + gcc_phat_node (robot/op3/gaze TIDAK perlu);
  3. MEMINTA kamu menaruh sumber suara di tiap sudut, lalu merekam /audio/cue;
  4. fit measured = slope*true + offset. slope -1 (terbalik) -> urutan kanal
     dibalik ([0,1,2,3] <-> [0,3,2,1]) dan putaran diulang;
  5. menulis yaw yang benar ke YAML, restart node, verifikasi di 3 sudut;
  6. bila hasil verifikasi buruk -> tanya simpan / kembalikan backup.
Catatan ditambahkan ke data/calibration/calibration_notes.txt.

Konvensi sudut (sama dengan AudioCue.direction_deg): 0 = depan robot,
+ = KANAN robot, - = KIRI robot (dilihat dari sudut pandang robot).
Jangan jalankan bersamaan dengan session brone (mic dipakai dua kali).
"""
import argparse
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibrate_doa import circ_mean_deg, circ_std_deg, fit_mapping, wrap180  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_DIR = os.path.join(HERE, '..', 'data', 'calibration')
YAML = os.path.expanduser('~/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml')
FLIP = {'[0, 1, 2, 3]': '[0, 3, 2, 1]', '[0, 3, 2, 1]': '[0, 1, 2, 3]'}
RESET_INT = ('import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); '
             'os.execvp(sys.argv[1], sys.argv[1:])')


class Tee:
    """Layar + file: seluruh percakapan kalibrasi tersimpan di data/calibration."""
    def __init__(self, path):
        self.f, self.out = open(path, 'a'), sys.stdout

    def write(self, s):
        self.out.write(s)
        self.f.write(s)
        self.f.flush()

    def flush(self):
        self.out.flush()


def rms_for(pairs, slope):
    resid = [wrap180(m - slope * t) for t, m in pairs]
    off = circ_mean_deg(resid)
    return math.sqrt(sum(wrap180(r - off) ** 2 for r in resid) / len(resid))


def say(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


# ---------- YAML ----------
def yaml_get(key):
    m = re.search(rf'^\s*{key}:\s*([^#\n]+)', open(YAML).read(), re.M)
    return m.group(1).strip() if m else None


def yaml_set(key, value):
    s = open(YAML).read()
    s2, n = re.subn(rf'^(\s*{key}:\s*)[^#\n]*?(\s*(#.*)?)$', rf'\g<1>{value}\g<2>', s, count=1, flags=re.M)
    if n != 1:
        sys.exit(f'GAGAL: {key} tidak ditemukan di {YAML}')
    open(YAML, 'w').write(s2)


def norm_channels(v):
    return '[' + ', '.join(x.strip() for x in v.strip('[] ').split(',')) + ']'


# ---------- audio nodes ----------
class Audio:
    def __init__(self, ts):
        self.procs, self.ts, self.n = [], ts, 0

    def start(self):
        self.n += 1
        for name in ('real_mic_array_node', 'gcc_phat_node'):
            log = open(os.path.join(CAL_DIR, f'{self.ts}_autocal_{self.n}_{name}.log'), 'w')
            p = subprocess.Popen([sys.executable, '-c', RESET_INT, 'ros2', 'run', 'audio_gaze', name,
                                  '--ros-args', '--params-file', YAML],
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            self.procs.append(p)
            time.sleep(3)

    def stop(self):
        for sig in (signal.SIGINT, signal.SIGKILL):
            for p in self.procs:
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    pass
            time.sleep(2.5 if sig == signal.SIGINT else 0.2)
        self.procs = []

    def restart(self):
        self.stop()
        self.start()


def already_running():
    out = subprocess.run(['pgrep', '-af', 'real_mic_array_node|gcc_phat_node'],
                         capture_output=True, text=True).stdout
    return [l for l in out.splitlines() if 'doa_autocal' not in l and 'pgrep' not in l]


# ---------- measuring ----------
def side(deg):
    if abs(deg) < 1:
        return 'tepat di DEPAN robot'
    return f'{abs(deg):.0f} deg ke {"KANAN" if deg > 0 else "KIRI"} robot (dari sudut pandang robot)'


def wait_for_cues(ros, timeout=40):
    say('Menunggu /audio/cue dari gcc_phat_node ...')
    ros['any'] = 0
    t0 = time.time()
    while time.time() - t0 < timeout:
        ros['rclpy'].spin_once(ros['node'], timeout_sec=0.2)
        if ros['any'] > 5:
            say('Audio siap.')
            return True
    return False


def record(ros, secs, min_conf):
    ros['rows'] = []
    end = time.time() + secs
    while time.time() < end:
        ros['rclpy'].spin_once(ros['node'], timeout_sec=0.1)
        left = end - time.time()
        print(f'\r   merekam ... {max(left, 0):4.1f} s   frame bicara: {len(ros["rows"]):3d}', end='', flush=True)
    print()
    return [(d, c) for d, c in ros['rows'] if c >= min_conf]


def measure_round(ros, angles, args, title):
    say(f'===== {title} =====')
    pairs = []
    for true_deg in angles:
        while True:
            ans = input(f'\n>> Taruh sumber suara {side(true_deg)}, jarak +-1,5 m, setinggi mic.\n'
                        f'   Nyalakan suara (bicara / putar suara dari HP), lalu tekan Enter '
                        f'[s = lewati sudut ini]: ').strip().lower()
            if ans == 's':
                print('   dilewati.')
                break
            rows = record(ros, args.secs, args.min_conf)
            if len(rows) < 5:
                print(f'   hanya {len(rows)} frame -> terlalu sedikit (suara kurang keras / bukan '
                      f'bicara?). Ulangi.')
                continue
            dirs = [r[0] for r in rows]
            mean, std = circ_mean_deg(dirs), circ_std_deg(dirs)
            print(f'   benar {true_deg:+6.1f}  terukur {mean:+7.1f}  sebaran {std:5.1f}  frame {len(rows)}')
            if std > 25:
                if input('   sebaran besar (pantulan / bising?). Ulangi sudut ini? [Y/n]: ').strip().lower() != 'n':
                    continue
            pairs.append((true_deg, mean))
            break
    return pairs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--angles', default='-90,-60,-30,0,30,60,90',
                    help='pakai --angles=-90,... (tanda minus di depan)')
    ap.add_argument('--verify', default='-60,0,60', help='sudut verifikasi setelah yaw dipasang')
    ap.add_argument('--secs', type=float, default=8.0, help='lama rekam per sudut')
    ap.add_argument('--min-conf', type=float, default=0.3)
    ap.add_argument('--max-err', type=float, default=10.0, help='batas galat rata-rata verifikasi (deg)')
    args = ap.parse_args()
    angles = [float(a) for a in args.angles.split(',')]
    verify = [float(a) for a in args.verify.split(',')] if args.verify else []

    if not os.path.isfile(YAML):
        sys.exit(f'GAGAL: {YAML} tidak ada.')
    running = already_running()
    if running:
        print('Node audio masih jalan (session brone / kalibrasi lain):\n  ' + '\n  '.join(running))
        sys.exit('Matikan dulu: tmux kill-session -t brone   (atau pkill -f real_mic_array_node; '
                 'pkill -f gcc_phat_node), lalu jalankan lagi.')

    os.makedirs(CAL_DIR, exist_ok=True)
    fix_script = os.path.join(HERE, 'fix_audio_profile.sh')
    if os.path.isfile(fix_script):
        say('Memastikan profil audio XVF dan node brone-mic-raw4 ...')
        rc = subprocess.call(['bash', fix_script])
        if rc != 0:
            sys.exit('GAGAL: fix_audio_profile.sh tidak berhasil (profil XVF / node brone-mic-raw4). '
                     'Perbaiki dulu sebelum kalibrasi.')
    ts = time.strftime('%Y%m%d_%H%M%S')
    sys.stdout = Tee(os.path.join(CAL_DIR, f'{ts}_autocal.txt'))
    backup = f'{YAML}.pre_autocal_{ts}'
    shutil.copy2(YAML, backup)
    ch0, yaw0 = norm_channels(yaml_get('raw_channel_indices')), yaml_get('mic_array_yaw_offset_deg')
    say(f'Backup YAML: {backup}')
    say(f'Sebelum: raw_channel_indices {ch0}, mic_array_yaw_offset_deg {yaw0}')
    print('\nKonvensi: 0 = depan robot, + = KANAN robot, - = KIRI robot (dari sudut pandang robot).')
    print(f'Sudut: {", ".join(f"{a:+.0f}" for a in angles)}; {args.secs:.0f} s per sudut.')

    import rclpy
    from audio_gaze_msgs.msg import AudioCue
    rclpy.init()
    ros = {'rclpy': rclpy, 'node': rclpy.create_node('doa_autocal'), 'rows': [], 'any': 0}

    def on_cue(msg):
        ros['any'] += 1
        if msg.is_speech:
            ros['rows'].append((msg.direction_deg, msg.confidence))
    ros['node'].create_subscription(AudioCue, '/audio/cue', on_cue, 10)

    audio = Audio(ts)
    result, keep = 'dibatalkan', False

    def restore():
        shutil.copy2(backup, YAML)
        say(f'YAML dikembalikan dari backup ({ch0}, yaw {yaw0}).')

    try:
        channels = ch0
        yaml_set('mic_array_yaw_offset_deg', '0.0')
        fit = None
        for attempt in (1, 2):
            yaml_set('raw_channel_indices', channels)
            say(f'Putaran {attempt}: raw_channel_indices {channels}, yaw 0')
            audio.restart()
            if not wait_for_cues(ros):
                restore()
                sys.exit(f'GAGAL: tidak ada /audio/cue. Lihat log di {CAL_DIR}/{ts}_autocal_*.log')
            pairs = measure_round(ros, angles, args, f'PUTARAN {attempt} (kanal {channels})')
            if len(pairs) < 3:
                restore()
                result = f'putaran {attempt}: hanya {len(pairs)} sudut terukur'
                sys.exit(f'GAGAL: putaran {attempt} hanya punya {len(pairs)} sudut terukur (minimal 3); '
                         f'sudut yang di-skip (s) tidak dihitung. YAML dikembalikan.')
            fit = fit_mapping(pairs)
            say(f"fit: terukur = {fit['slope']:+.0f} * benar {fit['offset']:+.1f} deg "
                f"(sisa rms {fit['rms']:.1f} deg; normal rms {rms_for(pairs, 1):.1f}, "
                f"terbalik rms {rms_for(pairs, -1):.1f})")
            if fit['slope'] > 0:
                break
            if channels not in FLIP or attempt == 2:
                restore()
                result = 'tetap terbalik setelah kanal dibalik'
                sys.exit('GAGAL: hasil tetap terbalik setelah urutan kanal dibalik. '
                         'Cek kiri/kanan saat menaruh sumber, atau pemasangan mic.')
            channels = FLIP[channels]
            say(f'TERBALIK (mirror) -> urutan kanal dibalik ke {channels}. Ini BELUM selesai: '
                f'semua sudut diukur SEKALI LAGI dengan kanal baru.')

        yaw = round(wrap180(0.0 - fit['offset']), 1)
        yaml_set('raw_channel_indices', channels)
        yaml_set('mic_array_yaw_offset_deg', f'{yaw}')
        say(f'Dipasang: raw_channel_indices {channels}, mic_array_yaw_offset_deg {yaw}')
        if fit['rms'] > 15:
            say(f"PERINGATAN: sisa rms {fit['rms']:.1f} deg besar (pantulan / bising / sudut salah).")

        mae = None
        if verify:
            audio.restart()
            if not wait_for_cues(ros):
                restore()
                sys.exit('GAGAL: tidak ada /audio/cue saat verifikasi.')
            vp = measure_round(ros, verify, args, 'VERIFIKASI (yaw baru)')
            if vp:
                errs = [abs(wrap180(m - t)) for t, m in vp]
                mae = sum(errs) / len(errs)
                say('Galat verifikasi: ' + ', '.join(f'{t:+.0f}->{e:.1f}' for (t, _), e in zip(vp, errs))
                    + f'  | rata-rata {mae:.1f} deg (batas {args.max_err:.0f})')
        if mae is None or mae <= args.max_err:
            keep = True
        else:
            keep = input(f'Galat rata-rata {mae:.1f} deg > {args.max_err:.0f}. Tetap simpan? [y/N]: ') \
                .strip().lower() == 'y'
        if keep:
            result = (f'channels {channels} yaw {yaw} (fit slope {fit["slope"]:+.0f}, rms {fit["rms"]:.1f}; '
                      f'verifikasi MAE {"-" if mae is None else f"{mae:.1f}"} deg)')
            say('SELESAI. Disimpan di YAML. Session brone berikutnya otomatis memakainya.')
        else:
            restore()
            result = f'DITOLAK (verifikasi MAE {mae:.1f}); YAML dikembalikan'
    except KeyboardInterrupt:
        print()
        restore()
        result = 'dibatalkan (Ctrl+C); YAML dikembalikan'
    finally:
        audio.stop()
        ros['node'].destroy_node()
        rclpy.try_shutdown()
        with open(os.path.join(CAL_DIR, 'calibration_notes.txt'), 'a') as f:
            f.write(f'{time.strftime("%Y-%m-%dT%H:%M:%S%z")}  autocal {ts}  before: {ch0} yaw {yaw0}  '
                    f'-> {result}  (secs {args.secs:g}, min-conf {args.min_conf:g}; backup {backup})\n')
        say(f'Catatan: {os.path.join(CAL_DIR, "calibration_notes.txt")}')


if __name__ == '__main__':
    main()
