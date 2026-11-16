#!/usr/bin/env python3
"""Generate thesis figures + tables (PNG and CSV) from what exists today.

Three kinds of content, always labelled on the figure itself:
  DATA ROBOT   measured on BRONE (currently only SA2, 2026-11-05)
  SIMULASI     computed with this repo's real DSP code on synthetic signals
  PREDIKSI     placeholder estimates, drawn in grey -- NOT measurements;
               replace them with real results before using them in the thesis

    python3 thesis_figures.py <evaluasi_runs_dir> <output_dir>
"""
import csv
import math
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'active', 'audio_gaze'))
from audio_gaze.dsp.array_geometry import (  # noqa: E402
    direction_deg_to_math_angle, math_angle_to_direction_deg, mic_positions,
    source_arrival_time, wrap180)
from audio_gaze.dsp.beamformer import srp_phat_doa  # noqa: E402
from audio_gaze.dsp.gcc_phat import gcc_phat  # noqa: E402

# ---- style (reference palette, light mode) ----
INK, INK2, MUTED, GRID, SURF = '#0b0b0b', '#52514e', '#8a8984', '#e4e3df', '#ffffff'
BLUE, ORANGE, AQUA = '#2a78d6', '#eb6834', '#1baf7a'
GREYS = ['#c9c8c3', '#9d9c96', '#6f6e69']           # predicted series, light -> dark
HATCH = ['', '//', 'xx']
plt.rcParams.update({
    'font.family': 'DejaVu Sans', 'font.size': 9, 'axes.edgecolor': MUTED,
    'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
    'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.6,
    'axes.spines.top': False, 'axes.spines.right': False, 'figure.facecolor': SURF,
    'axes.facecolor': SURF, 'legend.frameon': False, 'axes.titleweight': 'bold',
    'axes.titlesize': 10, 'axes.titlecolor': INK, 'savefig.dpi': 200,
})
TAG = {'robot': ('DATA ROBOT', BLUE), 'sim': ('SIMULASI', AQUA), 'pred': ('PREDIKSI - BUKAN DATA', '#6f6e69')}

FS, N, R, C = 16000, 1024, 0.0455, 343.0
rng = np.random.default_rng(7)


def tag(fig, kind, note):
    label, color = TAG[kind]
    fig.text(0.01, 0.995, f' {label} ', ha='left', va='top', fontsize=8, fontweight='bold',
             color='white', bbox=dict(boxstyle='round,pad=0.3', fc=color, ec='none'))
    fig.text(0.01, -0.02, note, ha='left', va='top', fontsize=7, color=INK2, wrap=True)


def save(fig, out, name):
    fig.savefig(os.path.join(out, name), bbox_inches='tight')
    plt.close(fig)
    print('  wrote', name)


def write_csv(out, name, header, rows):
    with open(os.path.join(out, name), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print('  wrote', name)


def table_png(out, name, kind, title, header, rows, note, grey_cols=()):
    fig, ax = plt.subplots(figsize=(min(1.25 * len(header) + 1.5, 11), 0.32 * len(rows) + 1.3))
    ax.axis('off')
    t = ax.table(cellText=rows, colLabels=header, loc='center', cellLoc='center')
    t.auto_set_font_size(False)
    t.set_fontsize(8)
    t.scale(1, 1.35)
    t.auto_set_column_width(list(range(len(header))))
    for (r, c), cell in t.get_celld().items():
        cell.set_edgecolor(GRID)
        if r == 0:
            cell.set_facecolor('#f1f0ec')
            cell.set_text_props(fontweight='bold', color=INK)
        elif c in grey_cols or kind == 'pred':
            cell.set_text_props(color='#6f6e69', fontstyle='italic')
    ax.set_title(title, loc='left')
    tag(fig, kind, note)
    save(fig, out, name)


# ---------------------------------------------------------------- simulation
def frame_for(directions, snr_db=None, gains=None):
    """4-mic frame for one or more far-field broadband sources (direction_deg)."""
    pos = mic_positions(4, R, 0.0)
    total = np.zeros((N, 4))
    k = np.arange(N) + 300
    for d, g in zip(directions, gains or [1.0] * len(directions)):
        theta = direction_deg_to_math_angle(d, 0.0)
        sig = rng.standard_normal(N + 600)
        for m, p in enumerate(pos):
            shift = source_arrival_time(p, theta, C) * FS
            total[:, m] += g * np.interp(k - shift, np.arange(sig.size), sig)  # arrives `shift` samples late
    if snr_db is not None:
        p_sig = np.mean(total ** 2)
        total += rng.standard_normal(total.shape) * math.sqrt(p_sig / 10 ** (snr_db / 10))
    return total


# ---------------------------------------------------------------- figures
def fig_sa2(runs, out):
    path = os.path.join(runs, '20261105_094326_SA2_t1', 'csv', 'audio_cue.csv')
    if not os.path.exists(path):
        print('  SA2 csv not found, skipping', path)
        return
    rows = list(csv.DictReader(open(path)))
    t = np.array([float(r['bag_time_sec']) for r in rows])
    conf = np.array([float(r['confidence']) for r in rows])
    sp = np.array([r['is_speech'] == 'True' for r in rows])
    d = np.array([float(r['direction_deg']) for r in rows])
    bins = np.arange(0, t.max() + 1, 1.0)
    idx = np.digitize(t, bins) - 1
    sp_frac = np.array([sp[idx == i].mean() if np.any(idx == i) else 0 for i in range(len(bins))])
    conf_mean = np.array([conf[idx == i].mean() if np.any(idx == i) else 0 for i in range(len(bins))])
    speech_bins = sp_frac >= 0.2

    fig, axs = plt.subplots(2, 1, figsize=(7.5, 4.4), sharex=True, height_ratios=[1, 1])
    for ax in axs:
        for i, on in enumerate(speech_bins):
            if on:
                ax.axvspan(bins[i], bins[i] + 1, color='#eef4fc', lw=0)
    axs[0].plot(bins + 0.5, conf_mean, color=BLUE, lw=2)
    axs[0].set_ylabel('confidence rata-rata / 1 s')
    axs[0].set_ylim(0, 1)
    axs[0].set_title('SA2 - sinyal audio: confidence /audio/cue saat bicara vs hening')
    axs[1].bar(bins + 0.5, sp_frac * 100, width=0.9, color=BLUE)
    axs[1].set_ylabel('frame is_speech (%)')
    axs[1].set_xlabel('waktu (s)')
    axs[1].set_ylim(0, 100)
    tag(fig, 'robot', 'BRONE, 2026-11-05, run 20261105_094326_SA2_t1 (91 s, 1425 frame /audio/cue). '
        'Latar biru = detik dengan >=20% frame is_speech.')
    save(fig, out, 'fig01_SA2_sinyal_audio.png')

    quiet = conf[~np.repeat(speech_bins, 1)[np.clip(idx, 0, len(bins) - 1)]]
    loud = conf[np.repeat(speech_bins, 1)[np.clip(idx, 0, len(bins) - 1)]]
    dirs = d[sp]
    rowsout = [
        ['Durasi rekaman (s)', f'{t.max():.1f}'],
        ['Frame /audio/cue', f'{len(rows)}'],
        ['Laju terbit (Hz)', f'{len(rows) / t.max():.1f}'],
        ['Confidence rata-rata saat bicara', f'{loud.mean():.3f}'],
        ['Confidence maks saat bicara', f'{loud.max():.3f}'],
        ['Confidence rata-rata saat hening', f'{quiet.mean():.3f}'],
        ['Frame is_speech saat bicara (%)', f'{100 * sp[np.isin(idx, np.where(speech_bins)[0])].mean():.1f}'],
        ['Frame is_speech saat hening (%)', f'{100 * sp[~np.isin(idx, np.where(speech_bins)[0])].mean():.1f}'],
        ['Median direction_deg saat bicara (belum kalibrasi)', f'{np.median(dirs):+.1f}'],
    ]
    table_png(out, 'tab01_SA2_ringkasan.png', 'robot', 'Tabel - ringkasan uji SA2 (sinyal audio)',
              ['Besaran', 'Nilai'], rowsout,
              'Kriteria protokol SA2: confidence > 0 saat bicara dan mendekati 0 saat hening -> LULUS. '
              'Arah belum dikalibrasi (yaw offset = 0).')
    write_csv(out, 'tab01_SA2_ringkasan.csv', ['besaran', 'nilai'], rowsout)


def fig_gccphat(out):
    fs_frame = frame_for([30.0])
    two = frame_for([30.0, -60.0])
    max_tau = 2 * R / C * 1.2
    fig, axs = plt.subplots(1, 2, figsize=(9.5, 3.4))
    raw_cc, raw_srp = [], []
    for frame, color, lab in ((fs_frame, BLUE, '1 sumber (+30°)'), (two, ORANGE, '2 sumber (+30°, −60°)')):
        _, cc = gcc_phat(frame[:, 2], frame[:, 0], FS, max_tau=max_tau, interp=16)
        lags = (np.arange(cc.size) - cc.size // 2) / (16 * FS) * 1e3
        raw_cc.append((lab, lags, cc))
        axs[0].plot(lags, cc / np.max(np.abs(cc)), color=color, lw=2, label=lab)
        _, _, grid, score = srp_phat_doa(frame, FS, R, C, grid_step_deg=1.0)
        dirs = np.array([math_angle_to_direction_deg(g) for g in grid])
        order = np.argsort(dirs)
        raw_srp.append((lab, dirs[order], score[order]))
        axs[1].plot(dirs[order], score[order] / score.max(), color=color, lw=2, label=lab)
    axs[0].set_title('GCC-PHAT pasangan mic 0-2')
    axs[0].set_xlabel('selisih waktu tiba τ (ms)')
    axs[0].set_ylabel('korelasi ternormalisasi')
    axs[1].set_title('SRP-PHAT: respons terarah 4 mic')
    axs[1].set_xlabel('arah (°, 0 = depan, + = kanan)')
    axs[1].set_ylabel('skor ternormalisasi')
    for a in (30, -60):
        axs[1].axvline(a, color=MUTED, lw=1, ls='--')
    axs[0].legend(loc='upper left')
    tag(fig, 'sim', 'Kode DSP repositori (gcc_phat, srp_phat_doa), larik persegi r = 45,5 mm, 16 kHz, '
        'derau pita lebar tanpa gema. Garis putus = arah sumber sebenarnya.')
    save(fig, out, 'fig02_GCC_PHAT_ilustrasi.png')
    raw = os.environ.get('BRONE_RAW_DIR')
    if raw:
        os.makedirs(raw, exist_ok=True)
        write_csv(raw, 'GCC_PHAT_pasangan_mic0_mic2_SIMULASI.csv', ['skenario', 'lag_ms', 'korelasi'],
                  [[lab, f'{l:.5f}', f'{c:.6f}'] for lab, ls, cs in raw_cc for l, c in zip(ls, cs)])
        write_csv(raw, 'SRP_PHAT_respons_arah_SIMULASI.csv', ['skenario', 'arah_deg', 'skor'],
                  [[lab, f'{d:.1f}', f'{v:.6f}'] for lab, ds, vs in raw_srp for d, v in zip(ds, vs)])


def fig_doa_sim(out):
    refs = list(range(0, 360, 30))
    conds = [('tenang (SNR 30 dB)', None), ('bising: pengganggu dari 135°, SIR 5 dB', 5)]
    res = {}
    for name, snr in conds:
        res[name] = []
        for r in refs:
            if snr is None:
                mk = lambda: frame_for([wrap180(r)], 30)
            else:  # directional babble-like interferer, fixed position
                mk = lambda: frame_for([wrap180(r), 135.0], 30, [1.0, 10 ** (-snr / 20)])
            errs = [abs(wrap180(srp_phat_doa(mk(), FS, R, C)[0] - wrap180(r))) for _ in range(20)]
            res[name].append(float(np.mean(errs)))
    x = np.arange(len(refs))
    fig, ax = plt.subplots(figsize=(8, 3.4))
    for i, ((name, _), col) in enumerate(zip(conds, (BLUE, ORANGE))):
        ax.bar(x + (i - 0.5) * 0.38, res[name], width=0.36, color=col, label=name)
    ax.axhline(10, color=INK2, lw=1, ls='--')
    ax.axhline(15, color=INK2, lw=1, ls=':')
    ax.text(len(refs) - 0.4, 10.3, 'NF-02 tenang 10°', ha='right', fontsize=7, color=INK2)
    ax.text(len(refs) - 0.4, 15.3, 'NF-02 bising 15°', ha='right', fontsize=7, color=INK2)
    ax.set_xticks(x, [f'{r}°' for r in refs])
    ax.set_xlabel('sudut acuan')
    ax.set_ylabel('galat absolut rata-rata (°)')
    ax.set_title('Galat DoA per sudut acuan (20 frame per sudut)')
    ax.legend(loc='upper left')
    tag(fig, 'sim', 'Simulasi medan bebas tanpa gema/difraksi badan, kode srp_phat_doa repositori, derau acak 30 dB; '
        'kondisi bising menambah sumber pengganggu tetap di 135°. Batas bawah optimis; hasil robot (SA4) diharapkan lebih besar.')
    save(fig, out, 'fig03_galat_DoA_simulasi.png')
    rows = [[f'{r}', f'{a:.1f}', f'{b:.1f}'] for r, a, b in zip(refs, res[conds[0][0]], res[conds[1][0]])]
    rows.append(['Rata-rata', f'{np.mean(res[conds[0][0]]):.1f}', f'{np.mean(res[conds[1][0]]):.1f}'])
    table_png(out, 'tab02_galat_DoA_simulasi.png', 'sim', 'Tabel - galat absolut rata-rata DoA (simulasi)',
              ['Sudut acuan (°)', 'Tenang (°)', 'Bising, pengganggu 135° SIR 5 dB (°)'], rows,
              'Ganti dengan hasil SA4 di robot (loudspeaker 1,5 m, 12 sudut) untuk Tabel 6.2.')
    write_csv(out, 'tab02_galat_DoA_simulasi.csv', ['sudut_acuan_deg', 'mae_tenang_deg', 'mae_bising_deg'], rows)


# ---- predicted placeholders (clearly marked) ----
SCEN = ['S1 Tunggal', 'S2 Bergantian', 'S3 Luar FoV', 'S4 Oklusi', 'S5 Cocktail', 'S6 Cepat']
PRED_TOT = {  # B anchored to Widana & Setyawan (2026) where a matching scenario exists
    'B': [70, 50, 10, 40, 28.2, 33.3],
    'V+H': [72, 54, 10, 45, 33, 36],
    'AV': [74, 64, 50, 52, 42, 45],
}
PRED_ACC = {'B': [80, 58, 12, 48, 36, 42], 'V+H': [81, 62, 12, 53, 40, 45], 'AV': [84, 72, 58, 60, 50, 54]}


def fig_tot_pred(out):
    x = np.arange(len(SCEN))
    fig, ax = plt.subplots(figsize=(8.5, 3.6))
    for i, k in enumerate(PRED_TOT):
        ax.bar(x + (i - 1) * 0.27, PRED_TOT[k], width=0.25, color=GREYS[i], hatch=HATCH[i],
               edgecolor='white', lw=0, label=f'{k} (prediksi)')
        ax.errorbar(x + (i - 1) * 0.27, PRED_TOT[k], yerr=10, fmt='none', ecolor=MUTED, lw=0.8, capsize=2)
    ax.scatter([4 - 0.27, 5 - 0.27], [28.16, 33.33], color=ORANGE, s=40, zorder=5,
               label='B literatur (Widana & Setyawan, 2026)')
    ax.axhline(46.09, color=ORANGE, lw=1, ls='--')
    ax.text(5.6, 47.2, 'ToT keseluruhan B literatur 46,09%', ha='right', fontsize=7, color=INK2)
    ax.set_xticks(x, SCEN)
    ax.set_ylabel('Time-on-Target (%)')
    ax.set_ylim(0, 100)
    ax.set_title('ToT per skenario dan konfigurasi')
    ax.legend(loc='upper right', fontsize=7, ncol=2)
    tag(fig, 'pred', 'Batang abu-abu = PREDIKSI (±10 poin), bukan pengukuran. Titik oranye = nilai '
        'terpublikasi baseline. AV pada grafik = sistem lengkap (AV+H di protokol).')
    save(fig, out, 'fig04_ToT_per_skenario_PREDIKSI.png')
    rows = [[s] + [f'{PRED_ACC[k][i]:.0f}' for k in PRED_ACC] + [f'{PRED_TOT[k][i]:.1f}' for k in PRED_TOT]
            for i, s in enumerate(SCEN)]
    rows.append(['Rata-rata'] + [f'{np.mean(PRED_ACC[k]):.1f}' for k in PRED_ACC]
                + [f'{np.mean(PRED_TOT[k]):.1f}' for k in PRED_TOT])
    hdr = ['Skenario', 'Akurasi B', 'Akurasi V+H', 'Akurasi AV', 'ToT B', 'ToT V+H', 'ToT AV']
    table_png(out, 'tab03_akurasi_ToT_PREDIKSI.png', 'pred', 'Tabel - akurasi alokasi dan ToT (%) - PREDIKSI',
              hdr, rows, 'Semua angka prediksi. ToT B S5/S6 diambil dari Widana & Setyawan (2026); '
              'skenario lain diperkirakan. Ganti dengan hasil SA10 / Bagian B.')
    write_csv(out, 'tab03_akurasi_ToT_PREDIKSI.csv', hdr, rows)


def fig_hyst_pred(out):
    deltas, holds = [0.10, 0.15, 0.20], [0.5, 1.0]
    f0, L0 = 6.4, 1030
    rows, pts = [], []
    for h in holds:
        for d in deltas:
            fs_ = f0 * math.exp(-d / 0.08) * math.exp(-h / 0.7) + 0.4
            lag = L0 + 600 * h + 900 * d
            rows.append([f'{d:.2f}', f'{int(h * 1000)}', f'{fs_:.1f}', f'{lag:.0f}'])
            pts.append((d, h, fs_, lag))
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    for i, h in enumerate(holds):
        sel = [p for p in pts if p[1] == h]
        ax.plot([p[3] for p in sel], [p[2] for p in sel], color=GREYS[i + 1], lw=2, marker='o', ms=8,
                label=f'τ_h = {int(h * 1000)} ms')
        for p in sel:
            ax.annotate(f'δ={p[0]:.2f}', (p[3], p[2]), textcoords='offset points', xytext=(6, 4),
                        fontsize=7, color=INK2)
    ax.scatter([L0], [f0], color=ORANGE, s=50, zorder=5, label='tanpa hysteresis (prediksi B)')
    ax.set_xlabel('gaze lag S2 (ms)')
    ax.set_ylabel('perpindahan semu S5 (per menit)')
    ax.set_title('Trade-off hysteresis: kestabilan vs responsivitas')
    ax.legend(loc='upper right', fontsize=7)
    tag(fig, 'pred', 'Model ilustratif (bukan data): grid 3 δ × 2 τ_h sesuai rencana SA8; '
        'τ_h >= 500 ms karena node gaze berjalan sekitar 3-7 FPS.')
    save(fig, out, 'fig05_hysteresis_tradeoff_PREDIKSI.png')
    hdr = ['δ', 'τ_h (ms)', 'Perpindahan semu S5 (/menit)', 'Gaze lag S2 (ms)']
    table_png(out, 'tab04_hysteresis_PREDIKSI.png', 'pred', 'Tabel - sapuan parameter hysteresis - PREDIKSI',
              hdr, rows, 'Ganti dengan hasil SA8 (rekam S2 dan S5, sapu δ × τ_h offline dari skor FIS terekam).')
    write_csv(out, 'tab04_hysteresis_PREDIKSI.csv', hdr, rows)


def fig_latency_pred(out):
    cfg = ['B', 'V+H', 'AV']
    fps = [3.89, 3.89, 3.80]
    lat = [257, 258, 266]
    fig, axs = plt.subplots(1, 2, figsize=(8.5, 3.2))
    axs[0].bar(cfg, fps, color=GREYS, hatch=HATCH, edgecolor='white', lw=0)
    axs[0].axhline(3.89, color=ORANGE, lw=1, ls='--')
    axs[0].text(2.45, 3.95, 'B literatur 3,89 FPS', ha='right', fontsize=7, color=INK2)
    axs[0].set_ylim(0, 5)
    axs[0].set_ylabel('FPS')
    axs[0].set_title('Laju pemrosesan')
    axs[1].bar(cfg, lat, color=GREYS, hatch=HATCH, edgecolor='white', lw=0)
    axs[1].axhspan(lat[0] - 20, lat[0] + 20, color='#f1f0ec', zorder=0)
    axs[1].text(-0.4, lat[0] + 23, 'batas kesetaraan TOST ±20 ms terhadap B', fontsize=7, color=INK2)
    axs[1].set_ylim(0, 330)
    axs[1].set_ylabel('latensi citra -> perintah servo (ms)')
    axs[1].set_title('Latensi pemrosesan')
    tag(fig, 'pred', 'Abu-abu = PREDIKSI. Garis oranye = nilai terpublikasi baseline. Ganti dengan fps dan '
        'ai_latency_ms dari /experiment/gaze_metrics (SA7).')
    save(fig, out, 'fig06_FPS_latensi_PREDIKSI.png')


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    runs, out = (os.path.expanduser(a) for a in sys.argv[1:])
    os.makedirs(out, exist_ok=True)
    fig_sa2(runs, out)
    fig_gccphat(out)
    fig_doa_sim(out)
    fig_tot_pred(out)
    fig_hyst_pred(out)
    fig_latency_pred(out)


if __name__ == '__main__':
    main()
