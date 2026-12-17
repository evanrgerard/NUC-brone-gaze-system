#!/usr/bin/env python3
"""Patokan VAD (SA2) dan DoA (SA4) dari run audio_test.sh, plus grid VAD offline.

    source /opt/ros/jazzy/setup.bash; source ~/brone/03_gaze/gaze_ws/install/setup.bash
    ~/brone/07_shared/ros_venv/bin/python3 tools/vad_eval.py data/runs/<RUN>... [--out data/reports/audio_X]

Input per run (folder dari audio_test.sh): info.txt, events.csv, timeline.csv,
real_audio_params.yaml, bag/ dengan /audio/cue dan /audio/mic_array_raw.
Jenis run dibaca dari nama: ..._SA2N0-diam_t1, -bicara, -bising, ..._SA4N0-30deg_t1.

KEBENARAN per frame (64 ms):
  bicara  label dari klip WAV itu sendiri: frame "bicara" bila energi klip (300-2500 Hz)
          di frame itu > puncak klip - 30 dB. Jeda alami antar kata/kalimat = BUKAN
          bicara, jadi tidak dihitung sebagai VAD gagal. Posisi klip di rekaman dicari
          dengan korelasi selubung energi (geser -0,5..+1,0 s dari "S mulai").
  bising  seluruh jendela klip = bising non-bicara.
  diam    seluruh jendela skenario = hening.
  SA4     frame bicara (seperti di atas) dari klip di sudut pos S timeline.

PATOKAN (TEST_SCENARIOS.md SA2/SA4, docs/KONFIGURASI.md):
  SA2 N0  diam < 5 %, bicara (TPR) >= 70 %, bising < 20 % frame is_speech;
          latensi onset median <= 300 ms (usulan); fragmentasi dilaporkan.
  SA4 N0  bias |rata-rata galat| <= 5 deg, MAE <= 8 deg (dokumen), akurasi +-25 deg >= 70 %
          (toleransi cocok gaze). Galat dihitung pada frame bicara is_speech dengan
          conf >= min_doa_confidence (arah segar, bukan warisan).

GRID OFFLINE (butuh run SA2 bicara; diam / bising dipakai bila ada): sinyal mic mentah
diputar ulang lewat VAD yang SAMA dengan gcc_phat_node (audio_gaze.dsp.noise.band_rms,
ambang SNR, derau dasar yang hanya diperbarui saat hening, gerbang arah doa_fov_deg),
dengan variasi:
  vad_snr_threshold_db  2 3 4 5 6 8 10
  noise_floor_alpha     0.95 0.98 0.99 0.995   (konstanta waktu 1,3 / 3,2 / 6,4 / 12,8 s)
  mode derau dasar      sim (naik = turun) | asym (turun cepat 0.9, naik = alpha)
  hangover              0 / 128 / 256 ms     (status bicara ditahan setelah energi turun)
  gerbang arah          110 deg | mati
Derau dasar awal = median energi 1 s pertama rekaman (node live sudah lama berjalan).
Arah untuk gerbang dihitung SEKALI per frame dengan konfigurasi live (bobot pita + SNR,
min_doa_confidence -> arah warisan), lalu dipakai untuk semua konfigurasi.
Validasi: konfigurasi live diputar ulang dan dibandingkan dengan is_speech live (kecocokan %).

Keluaran: <out>.md (laporan), <out>_grid.csv, <out>_vad.png (derau dasar vs waktu,
bila matplotlib ada). Tanpa --out: data/reports/audio_<waktu>.
"""
import argparse
import csv
import math
import os
import re
import sys
import time
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'active', 'audio_gaze'))
from audio_gaze.dsp.noise import band_rms, band_weight, NoiseSpectrumTracker  # noqa: E402
from audio_gaze.dsp.beamformer import srp_phat_doa  # noqa: E402

CRIT = {'diam': 5.0, 'tpr': 70.0, 'bising': 20.0, 'onset_ms': 300.0,
        'bias': 5.0, 'mae': 8.0, 'acc25': 70.0}
GRID = {'thr': [2, 3, 4, 5, 6, 8, 10], 'alpha': [0.95, 0.98, 0.99, 0.995],
        'mode': ['sim', 'asym'], 'hang_ms': [0, 128, 256], 'fov': [110, None]}
ALPHA_DOWN_ASYM = 0.9


# ------------------------------------------------------------------ input
def wrap180(a):
    return (np.asarray(a) + 180.0) % 360.0 - 180.0


def read_params(path):
    import yaml
    with open(path) as f:
        y = yaml.safe_load(f)
    p = dict(y.get('gcc_phat_node', {}).get('ros__parameters', {}))
    d = {'mic_array_radius_m': 0.07, 'mic_start_angle_deg': 0.0, 'mic_array_yaw_offset_deg': 0.0,
         'speed_of_sound_mps': 343.0, 'doa_grid_step_deg': 2.0, 'doa_fov_deg': 110.0,
         'vad_snr_threshold_db': 9.0, 'noise_floor_alpha': 0.95, 'min_doa_confidence': 0.3,
         'noise_floor_warmup_sec': 1.5, 'band_low_hz': 300.0, 'band_high_hz': 4000.0,
         'snr_weighting': True}
    d.update(p)
    return d


def read_events(path):
    ev = []
    if os.path.isfile(path):
        with open(path) as f:
            for r in csv.DictReader(f):
                try:
                    ev.append((float(r['epoch_sec']), r['event'].strip()))
                except (KeyError, TypeError, ValueError):
                    pass
    return sorted(ev)


def read_timeline(path):
    pos, rows = {}, []
    if not os.path.isfile(path):
        return pos, rows
    for line in open(path):
        c = [x.strip() for x in line.strip().split(',')]
        if not c or not c[0] or c[0].startswith('#') or c[0].lower() in ('t_sec', 'end'):
            continue
        if c[0] == 'pos' and len(c) >= 3:
            pos[c[1]] = float(c[2])
            continue
        try:
            rows.append({'t': float(c[0]), 'dur': float(c[1]), 'spk': c[2], 'file': c[3] if len(c) > 3 else ''})
        except ValueError:
            pass
    return pos, rows


def read_bag_audio(run):
    from bag_to_csv import read_bag
    frames, stamps, keys, cues = [], [], [], {}
    sr = None
    for topic, msg, _t, _ep in read_bag(os.path.join(run, 'bag')):
        if topic not in ('/audio/mic_array_raw', '/audio/cue'):
            continue
        key = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec   # kunci eksak (ns)
        st = key * 1e-9
        if topic == '/audio/mic_array_raw':
            sr = msg.sample_rate
            frames.append(np.asarray(msg.data, np.float64).reshape(msg.frame_size, msg.num_channels))
            stamps.append(st)
            keys.append(key)
        elif topic == '/audio/cue':
            cues[key] = (bool(msg.is_speech), float(msg.direction_deg), float(msg.confidence))
    return sr, frames, np.asarray(stamps), keys, cues


def read_clip(path, sr):
    with wave.open(path) as w:
        fs, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), '<i2').astype(np.float64) / 32768.0
    x = x.reshape(-1, ch).mean(axis=1)
    if fs != sr:
        x = np.interp(np.arange(int(len(x) * sr / fs)) * fs / sr, np.arange(len(x)), x)
    return x


# ------------------------------------------------------------------ truth
def clip_envelope(clip, sr, flen, lo, hi, hop_s=0.01):
    """dB energy of the clip in a frame of flen samples, every hop_s seconds (frame START times)."""
    hop = int(hop_s * sr)
    starts = np.arange(0, max(1, len(clip) - flen), hop)
    env = np.array([20 * math.log10(band_rms(clip[s:s + flen], sr, lo, hi) + 1e-9) for s in starts])
    return starts / sr, env


def align_and_label(run, frames, stamps, sr, P, clip_path, t_play, dur, lag_range=(-0.5, 1.0)):
    """Truth per recorded frame from the clip. Returns (truth bool array, inside-clip bool, lag_s)."""
    flen = frames[0].shape[0]
    clip = read_clip(clip_path, sr)[: int(dur * sr)]
    ct, cenv = clip_envelope(clip, sr, flen, P['band_low_hz'], P['band_high_hz'])
    rec = np.array([20 * math.log10(band_rms(f[:, 0], sr, P['band_low_hz'], P['band_high_hz']) + 1e-12)
                    for f in frames])
    # frame k covers [stamp_k - flen/sr, stamp_k] (stamped when the block is published)
    fstart = stamps - flen / sr
    best = (-2.0, 0.0)
    for lag in np.arange(lag_range[0], lag_range[1] + 1e-4, 0.01):
        rel = fstart - (t_play + lag)
        m = (rel >= 0) & (rel <= ct[-1])
        if m.sum() < 20:
            continue
        ce = np.interp(rel[m], ct, cenv)
        r = np.corrcoef(ce, rec[m])[0, 1]
        if np.isfinite(r) and r > best[0]:
            best = (r, lag)
    corr, lag = best
    rel = fstart - (t_play + lag)
    inside = (rel >= 0) & (rel <= ct[-1])
    ce = np.interp(np.clip(rel, 0, ct[-1]), ct, cenv)
    truth = inside & (ce > cenv.max() - 30.0)
    return truth, inside, lag, corr


# ------------------------------------------------------------------ offline VAD
def doa_track(frames, sr, P, live_speech_energy):
    """Direction per frame as gcc_phat_node would report it (incl. last-known-good on low conf).
    The noise spectrum (SNR weighting) is updated on the frames the LIVE config calls silence."""
    ns = NoiseSpectrumTracker(alpha=P['noise_floor_alpha'])
    bw = None
    last, out, conf = 0.0, np.zeros(len(frames)), np.zeros(len(frames))
    for k, f in enumerate(frames):
        if not live_speech_energy[k]:
            ns.update(f)
            out[k] = last
            continue
        if bw is None:
            bw = band_weight(2 * f.shape[0], sr, P['band_low_hz'], P['band_high_hz'])
        w = bw * ns.weight(f) if P['snr_weighting'] else bw
        d, c, _, _ = srp_phat_doa(f, sr, P['mic_array_radius_m'], P['speed_of_sound_mps'],
                                  grid_step_deg=P['doa_grid_step_deg'],
                                  mic_start_angle_deg=P['mic_start_angle_deg'],
                                  yaw_offset_deg=P['mic_array_yaw_offset_deg'], freq_weight=w)
        if c >= P['min_doa_confidence']:
            last = d
        out[k], conf[k] = last, c
    return out, conf


def vad_replay(rms, flen_s, cfg, doa=None):
    """Same decision as gcc_phat_node.frame_callback (+ optional hangover / asym floor).
    Returns (is_speech, floor_db)."""
    n = len(rms)
    floor = float(np.median(rms[: max(1, int(1.0 / flen_s))]))
    a_up = cfg['alpha']
    a_dn = ALPHA_DOWN_ASYM if cfg['mode'] == 'asym' else cfg['alpha']
    hang_n = int(math.ceil(cfg['hang_ms'] / 1000.0 / flen_s)) if cfg['hang_ms'] else 0
    hang = 0
    out, fl = np.zeros(n, bool), np.zeros(n)
    for k in range(n):
        fl[k] = 20 * math.log10(floor)
        energy = 20 * math.log10(rms[k] / floor) > cfg['thr']
        sp = energy
        if sp and cfg['fov'] is not None and doa is not None and abs(doa[k]) > cfg['fov']:
            sp = False
        if sp:
            hang = hang_n
        elif hang > 0:
            sp, hang = True, hang - 1
        out[k] = sp
        if not energy and not (hang_n and out[k]):
            a = a_up if rms[k] > floor else a_dn
            floor = a * floor + (1 - a) * rms[k]
    return out, fl


# ------------------------------------------------------------------ metrics
def segments(mask, min_gap):
    """(start, end) index ranges of True, gaps shorter than min_gap frames merged."""
    segs, s, gap = [], None, 0
    for k, v in enumerate(mask):
        if v:
            if s is None:
                s = k
            gap = 0
            e = k
        elif s is not None:
            gap += 1
            if gap > min_gap:
                segs.append((s, e)); s = None
    if s is not None:
        segs.append((s, e))
    return segs


def pct(x):
    x = np.asarray(x, bool)
    return float(100.0 * x.mean()) if x.size else float('nan')


def speech_metrics(live, truth, inside, stamps, flen_s):
    m = {'tpr': pct(live[truth]), 'fp_pause': pct(live[inside & ~truth]),
         'n_truth': int(truth.sum())}
    segs = segments(truth, int(0.3 / flen_s))
    lat, hit = [], 0
    for s, _e in segs:
        w = np.where(live[s: s + int(1.0 / flen_s) + 1])[0]
        if len(w):
            hit += 1
            lat.append(1000.0 * w[0] * flen_s)
    m['onset_ms'] = float(np.median(lat)) if lat else float('nan')
    m['onset_hit'] = 100.0 * hit / len(segs) if segs else float('nan')
    breaks = sum(1 for s, e in segs for k in range(s + 1, e + 1) if live[k - 1] and not live[k])
    m['frag_per10s'] = 10.0 * breaks / (truth.sum() * flen_s) if truth.sum() else float('nan')
    return m


# ------------------------------------------------------------------ per run
def kind_of(run):
    m = re.search(r'_(SA[24])(N\d)-([^_]+)_t', os.path.basename(run.rstrip('/')))
    return (m.group(1), m.group(2), m.group(3)) if m else (None, None, None)


def load(run):
    test, nlev, item = kind_of(run)
    P = read_params(os.path.join(run, 'real_audio_params.yaml'))
    sr, frames, stamps, keys, cues = read_bag_audio(run)
    if not frames:
        raise SystemExit(f'{run}: tidak ada /audio/mic_array_raw di bag')
    flen_s = frames[0].shape[0] / sr
    live = np.array([cues.get(k, (False, 0, 0))[0] for k in keys])
    ldir = np.array([cues.get(k, (False, 0.0, 0.0))[1] for k in keys])
    lconf = np.array([cues.get(k, (False, 0.0, 0.0))[2] for k in keys])
    matched = sum(1 for k in keys if k in cues)
    ev = read_events(os.path.join(run, 'events.csv'))
    t_start = next((e for e, n in ev if n == 'scenario_start'), stamps[0])
    t_end = next((e for e, n in ev if n == 'scenario_end'), stamps[-1])
    pos, rows = read_timeline(os.path.join(run, 'timeline.csv'))
    R = dict(run=run, name=os.path.basename(run.rstrip('/')), test=test, n=nlev, item=item, P=P,
             sr=sr, frames=frames, stamps=stamps, flen_s=flen_s, live=live, ldir=ldir, lconf=lconf,
             cue_match=100.0 * matched / len(stamps))
    rms = np.array([band_rms(f[:, 0], sr, P['band_low_hz'], P['band_high_hz']) + 1e-12 for f in frames])
    R['rms'] = rms
    in_scen = (stamps >= t_start) & (stamps <= t_end)
    R['scen'] = in_scen
    clip_row = next((r for r in rows if r['file']), None)
    if clip_row is not None:
        clip = os.path.join(os.path.dirname(os.path.join(REPO, 'data', 'scenarios', 'x')), clip_row['file'])
        if not os.path.isfile(clip):
            clip = os.path.join(run, clip_row['file'])
        t_play = next((e for e, n in ev if n == f"{clip_row['spk']} mulai"), t_start + clip_row['t'])
        manual = any(n == 'playback_hp' for _e, n in ev)   # diputar dari HP: reaksi manusia
        truth, inside, lag, corr = align_and_label(run, frames, stamps, sr, P, clip, t_play, clip_row['dur'],
                                                   lag_range=(-1.0, 7.0) if manual else (-0.5, 1.0))
        R.update(truth=truth, inside=inside, lag=lag, corr=corr, pos=pos.get(clip_row['spk']))
    return R


def report_run(R):
    P, live, fl = R['P'], R['live'], R['flen_s']
    out = {'run': R['name'], 'test': R['test'], 'n': R['n'], 'item': R['item']}
    if R['item'] == 'diam':
        out['diam_pct'] = pct(live[R['scen']])
    elif R['item'] == 'bising':
        out['bising_pct'] = pct(live[R['inside']])
    elif 'truth' in R:
        out.update(speech_metrics(live, R['truth'], R['inside'], R['stamps'], fl))
    if R['test'] == 'SA4' and 'truth' in R and R.get('pos') is not None:
        sel = R['truth'] & live & (R['lconf'] >= P['min_doa_confidence'])
        err = wrap180(R['ldir'][sel] - R['pos'])
        out.update(angle=R['pos'], n_fresh=int(sel.sum()),
                   warisan_pct=pct(R['lconf'][R['truth'] & live] < P['min_doa_confidence']),
                   bias=float(np.mean(err)) if err.size else float('nan'),
                   mae=float(np.mean(np.abs(err))) if err.size else float('nan'),
                   rmse=float(np.sqrt(np.mean(err ** 2))) if err.size else float('nan'),
                   acc8=pct(np.abs(err) <= 8), acc15=pct(np.abs(err) <= 15), acc25=pct(np.abs(err) <= 25))
    return out


# ------------------------------------------------------------------ grid
def run_grid(runs):
    by = {r['item']: r for r in runs if r['test'] == 'SA2'}
    if 'bicara' not in by:
        return None, None
    live_cfg = {'thr': by['bicara']['P']['vad_snr_threshold_db'], 'alpha': by['bicara']['P']['noise_floor_alpha'],
                'mode': 'sim', 'hang_ms': 0, 'fov': by['bicara']['P'].get('doa_fov_deg', 110.0)}
    for r in by.values():  # direction per frame, once, with the live config
        e_live, _ = vad_replay(r['rms'], r['flen_s'], dict(live_cfg, fov=None))
        r['doa'], _ = doa_track(r['frames'], r['sr'], r['P'], e_live)
    rows = []
    cfgs = [dict(thr=t, alpha=a, mode=m, hang_ms=h, fov=f) for t in GRID['thr'] for a in GRID['alpha']
            for m in GRID['mode'] for h in GRID['hang_ms'] for f in GRID['fov']]
    cfgs.insert(0, live_cfg)
    for i, cfg in enumerate(cfgs):
        row = dict(cfg, live=(i == 0))
        for item, r in by.items():
            sp, _ = vad_replay(r['rms'], r['flen_s'], cfg, r['doa'])
            if item == 'diam':
                row['diam_pct'] = pct(sp[r['scen']])
            elif item == 'bising':
                row['bising_pct'] = pct(sp[r['inside']])
            else:
                row.update(speech_metrics(sp, r['truth'], r['inside'], r['stamps'], r['flen_s']))
        ok = [row.get('tpr', 0) >= CRIT['tpr'],
              row.get('diam_pct', 0) < CRIT['diam'], row.get('bising_pct', 0) < CRIT['bising']]
        row['lulus'] = all(ok)
        short = (max(0, CRIT['tpr'] - row.get('tpr', 0)) + max(0, row.get('diam_pct', 0) - CRIT['diam'])
                 + max(0, row.get('bising_pct', 0) - CRIT['bising']))
        row['kurang'] = short
        rows.append(row)
    # validation: replayed live config vs live is_speech
    val = {}
    for item, r in by.items():
        sp, fl = vad_replay(r['rms'], r['flen_s'], live_cfg, r['doa'])
        k = r['scen'] | r.get('inside', r['scen'])
        val[item] = pct(sp[k] == r['live'][k])
        r['floor_live_cfg'] = fl
    return rows, val


def best_cfg(rows):
    ok = [r for r in rows if r['lulus']]
    if ok:
        return max(ok, key=lambda r: (r['tpr'], -r.get('bising_pct', 0), -r.get('diam_pct', 0)))
    return min(rows, key=lambda r: r['kurang'])


def cfg_txt(r):
    return (f"ambang {r['thr']:g} dB, alpha {r['alpha']:g}, {r['mode']}, hangover {r['hang_ms']} ms, "
            f"gerbang {'mati' if r['fov'] is None else str(int(r['fov'])) + '°'}")


# ------------------------------------------------------------------ output
def fmt(v, d=1):
    return '—' if v is None or (isinstance(v, float) and not math.isfinite(v)) else f'{v:.{d}f}'


def mark(v, lim, below=True):
    if v is None or not math.isfinite(v):
        return '—'
    return '✅' if (v < lim if below else v >= lim) else '❌'


def plot(runs, path, best):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except Exception:
        return None
    r = next((x for x in runs if x['test'] == 'SA2' and x['item'] == 'bicara'), None)
    if r is None:
        return None
    t = r['stamps'] - r['stamps'][0]
    fig, ax = plt.subplots(2, 1, figsize=(12, 6), sharex=True)
    ax[0].plot(t, 20 * np.log10(r['rms']), color='#7a7a7a', lw=0.8, label='energi frame (dB)')
    if 'floor_live_cfg' in r:
        ax[0].plot(t, r['floor_live_cfg'], color='#d64545', lw=1.8, label='derau dasar (konfigurasi live)')
        ax[0].plot(t, r['floor_live_cfg'] + r['P']['vad_snr_threshold_db'], color='#d64545', lw=1, ls='--',
                   label='ambang efektif live')
    if best is not None:
        _, flb = vad_replay(r['rms'], r['flen_s'], best, r.get('doa'))
        ax[0].plot(t, flb, color='#257de0', lw=1.8, label='derau dasar (konfigurasi terbaik)')
    ax[0].set_ylabel('dB'); ax[0].legend(loc='lower right', fontsize=8)
    ax[0].set_title(f"{r['name']}: apakah derau dasar ikut naik saat bicara?", fontsize=10)
    ax[1].fill_between(t, 0, r['truth'].astype(float) * 2.2, color='#cfe1f7', step='mid', label='kebenaran: bicara')
    ax[1].step(t, r['live'].astype(float) * 2, color='#d64545', where='mid', label='is_speech live')
    if best is not None:
        sp, _ = vad_replay(r['rms'], r['flen_s'], best, r.get('doa'))
        ax[1].step(t, sp.astype(float) * 1 + 0.02, color='#257de0', where='mid', label='is_speech terbaik (offline)')
    ax[1].set_yticks([]); ax[1].set_xlabel('waktu sejak awal rekaman (s)'); ax[1].legend(loc='upper right', fontsize=8)
    fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--out', default=None)
    ap.add_argument('--no-grid', action='store_true')
    a = ap.parse_args()
    out = a.out or os.path.join(REPO, 'data', 'reports', time.strftime('audio_%Y%m%d_%H%M%S'))
    os.makedirs(os.path.dirname(out), exist_ok=True)

    runs = []
    for d in a.runs:
        if not os.path.isdir(os.path.join(d, 'bag')):
            print(f'lewati {d}: tidak ada bag/', file=sys.stderr)
            continue
        print(f'membaca {d} ...', flush=True)
        runs.append(load(d))
    if not runs:
        sys.exit('tidak ada run yang bisa dibaca')
    res = [report_run(r) for r in runs]
    P = runs[0]['P']

    L = ['# Uji audio: patokan VAD dan DoA', '',
         f"- **Run:** {', '.join(r['name'] for r in runs)}",
         f"- **Parameter live:** ambang {P['vad_snr_threshold_db']} dB, alpha {P['noise_floor_alpha']}, "
         f"pita {P['band_low_hz']:g}–{P['band_high_hz']:g} Hz, min_doa_confidence {P['min_doa_confidence']}, "
         f"yaw {P['mic_array_yaw_offset_deg']}°, gerbang arah ±{P.get('doa_fov_deg', 110)}°",
         f"- **Cue cocok dengan frame mentah:** {fmt(min(r['cue_match'] for r in runs))}% (harus ±100%)", '']
    for r in runs:
        if 'lag' in r:
            L.append(f"- Penjajaran klip {r['name']}: geser {r['lag'] * 1000:+.0f} ms, korelasi {r['corr']:.2f}"
                     + ('  ⚠️ korelasi rendah: label bicara kurang bisa dipercaya' if r['corr'] < 0.5 else ''))
    sa2 = {x['item']: x for x in res if x['test'] == 'SA2'}
    if sa2:
        L += ['', '## SA2: VAD (live)', '', '| Patokan | Hasil | Batas | |', '|---|---|---|---|']
        if 'diam' in sa2:
            v = sa2['diam']['diam_pct']; L.append(f'| Salah deteksi saat diam | {fmt(v)}% | < {CRIT["diam"]:g}% | {mark(v, CRIT["diam"])} |')
        if 'bicara' in sa2:
            s = sa2['bicara']
            L.append(f'| TPR bicara (frame berlabel bicara) | {fmt(s["tpr"])}% | ≥ {CRIT["tpr"]:g}% | {mark(s["tpr"], CRIT["tpr"], False)} |')
            L.append(f'| Latensi onset (median) | {fmt(s["onset_ms"], 0)} ms | ≤ {CRIT["onset_ms"]:g} ms | {mark(s["onset_ms"], CRIT["onset_ms"] + 1e-9)} |')
            L.append(f'| Onset terdeteksi dalam 1 s | {fmt(s["onset_hit"], 0)}% | dilaporkan | |')
            L.append(f'| Fragmentasi (putus per 10 s bicara) | {fmt(s["frag_per10s"])} | dilaporkan | |')
            L.append(f'| is_speech pada jeda antar kata | {fmt(s["fp_pause"])}% | dilaporkan | |')
        if 'bising' in sa2:
            v = sa2['bising']['bising_pct']; L.append(f'| Salah deteksi saat bising non-bicara | {fmt(v)}% | < {CRIT["bising"]:g}% | {mark(v, CRIT["bising"])} |')
    sa4 = [x for x in res if x['test'] == 'SA4' and 'angle' in x]
    if sa4:
        L += ['', '## SA4: DoA (live, frame bicara dengan arah segar)', '',
              '| Sudut | Frame | Warisan | Bias | MAE | RMSE | ±8° | ±15° | ±25° | TPR |', '|---|---|---|---|---|---|---|---|---|---|']
        allerr = []
        for x, r in sorted(zip(sa4, [r for r in runs if r['test'] == 'SA4' and 'truth' in r]), key=lambda z: z[0]['angle']):
            L.append(f"| {x['angle']:+.0f}° | {x['n_fresh']} | {fmt(x['warisan_pct'], 0)}% | {fmt(x['bias'])}° | {fmt(x['mae'])}° | "
                     f"{fmt(x['rmse'])}° | {fmt(x['acc8'], 0)}% | {fmt(x['acc15'], 0)}% | {fmt(x['acc25'], 0)}% | {fmt(x.get('tpr'), 0)}% |")
            sel = r['truth'] & r['live'] & (r['lconf'] >= r['P']['min_doa_confidence'])
            allerr += list(wrap180(r['ldir'][sel] - r['pos']))
        e = np.asarray(allerr)
        if e.size:
            bias, mae, acc25 = float(np.mean(e)), float(np.mean(np.abs(e))), pct(np.abs(e) <= 25)
            L += ['', '| Patokan (semua sudut) | Hasil | Batas | |', '|---|---|---|---|',
                  f'| Bias (rata-rata galat bertanda) | {bias:+.1f}° | ±{CRIT["bias"]:g}° | {mark(abs(bias), CRIT["bias"] + 1e-9)} |',
                  f'| MAE | {mae:.1f}° | ≤ {CRIT["mae"]:g}° | {mark(mae, CRIT["mae"] + 1e-9)} |',
                  f'| Akurasi ±25° | {acc25:.0f}% | ≥ {CRIT["acc25"]:g}% | {mark(acc25, CRIT["acc25"], False)} |',
                  '', 'Bias kecil tapi MAE besar = offset yaw sudah benar, sebarannya yang besar '
                  '(fisik: pantulan badan, posisi mic). Bias besar dan seragam di semua sudut = offset yaw perlu digeser.']

    rows = None
    if not a.no_grid:
        print('grid VAD offline ...', flush=True)
        rows, val = run_grid(runs)
    best = None
    if rows:
        best = best_cfg(rows)
        live = rows[0]
        L += ['', '## Grid VAD offline (rekaman yang sama, parameter berbeda)', '',
              'Validasi replay vs live (kecocokan is_speech per frame): '
              + ', '.join(f'{k} {v:.0f}%' for k, v in val.items())
              + '. Di bawah 90% berarti replay belum mewakili node live; hasil grid hanya indikatif.', '',
              f"**Konfigurasi live:** {cfg_txt(live)} → TPR {fmt(live.get('tpr'))}%, diam {fmt(live.get('diam_pct'))}%, "
              f"bising {fmt(live.get('bising_pct'))}%", '',
              f"**Terbaik:** {cfg_txt(best)} → TPR {fmt(best.get('tpr'))}%, diam {fmt(best.get('diam_pct'))}%, "
              f"bising {fmt(best.get('bising_pct'))}%, onset {fmt(best.get('onset_ms'), 0)} ms "
              + ('(**memenuhi semua patokan SA2**)' if best['lulus'] else '(**belum ada yang memenuhi semua patokan**; ini yang paling dekat)'), '']
        # what each knob does, holding the others at the live value
        L += ['### Pengaruh tiap parameter (yang lain tetap seperti live)', '']
        def one_knob(key, vals):
            seg = []
            for v in vals:
                m = [r for r in rows if r[key] == v and all(r[k] == live[k] for k in ('thr', 'alpha', 'mode', 'hang_ms', 'fov') if k != key)]
                if m:
                    r = m[0]
                    seg.append(f"{v if v is not None else 'mati'} → TPR {fmt(r.get('tpr'), 0)} / diam {fmt(r.get('diam_pct'), 0)} / bising {fmt(r.get('bising_pct'), 0)}")
            return seg
        for key, lbl in (('thr', 'Ambang SNR (dB)'), ('alpha', 'noise_floor_alpha'), ('mode', 'Mode derau dasar'),
                         ('hang_ms', 'Hangover (ms)'), ('fov', 'Gerbang arah')):
            s = one_knob(key, GRID[key])
            if s:
                L.append(f'- **{lbl}:** ' + ' · '.join(s))
        top = sorted(rows[1:], key=lambda r: (not r['lulus'], r['kurang'], -r.get('tpr', 0)))[:10]
        L += ['', '### 10 konfigurasi teratas', '',
              '| Ambang | Alpha | Mode | Hangover | Gerbang | TPR | Diam | Bising | Onset | Lulus |', '|---|---|---|---|---|---|---|---|---|---|']
        for r in top:
            L.append(f"| {r['thr']:g} | {r['alpha']:g} | {r['mode']} | {r['hang_ms']} | {'mati' if r['fov'] is None else int(r['fov'])} | "
                     f"{fmt(r.get('tpr'), 0)}% | {fmt(r.get('diam_pct'), 0)}% | {fmt(r.get('bising_pct'), 0)}% | {fmt(r.get('onset_ms'), 0)} | {'✅' if r['lulus'] else ''} |")
        L += ['', 'Hangover dan mode asym belum ada di gcc_phat_node; bila konfigurasi terbaik memakainya, '
              'node perlu ditambah opsi itu dulu. Ambang dan alpha cukup diubah di real_audio_params.yaml.']
        with open(out + '_grid.csv', 'w', newline='') as f:
            keys = ['live', 'thr', 'alpha', 'mode', 'hang_ms', 'fov', 'tpr', 'diam_pct', 'bising_pct', 'onset_ms',
                    'onset_hit', 'frag_per10s', 'fp_pause', 'lulus', 'kurang']
            w = csv.DictWriter(f, keys, extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    png = plot(runs, out + '_vad.png', best)
    if png:
        L += ['', f'![derau dasar dan is_speech]({os.path.basename(png)})',
              '', 'Garis merah naik setiap kali klip bicara diputar = derau dasar ikut menyerap bicara '
              '(VAD makin tuli). Garis datar = penyebab TPR rendah ada di tempat lain.']
    with open(out + '.md', 'w') as f:
        f.write('\n'.join(L) + '\n')
    with open(out + '_runs.csv', 'w', newline='') as f:
        keys = sorted({k for x in res for k in x})
        w = csv.DictWriter(f, keys); w.writeheader(); w.writerows(res)
    print('\n'.join(L))
    print(f'\nlaporan: {out}.md')


if __name__ == '__main__':
    main()
