#!/usr/bin/env python3
"""Figures for the Part A runs (SA1 stability, SA7 resources), V vs AV.

    python3 tools/plot_partA.py [--date 20261130] [--out data/reports/figures/20261130] [--dpi 600]

Reads data/runs/<date>_{V,AV}_{SA1,SA7}_t1/ (resources.csv, csv/gaze_metrics.csv,
csv/audio_cue.csv) and, if present, <date>_AV_SA1manual_t1 (resources only).
Every figure is written as PNG (--dpi, default 600) and as vector PDF + SVG.

Encoding is fixed across all figures: V = blue, solid line, circle;
AV = orange, dashed line, square; AV manual = aqua, dotted line, triangle.
Colour is never the only cue (line style + marker + legend).
"""
import argparse
import csv
import os
import statistics as st

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

STYLE = {
    'V':        dict(color='#257de0', ls='-',  marker='o', label='V (audio mati)'),
    'AV':       dict(color='#f47230', ls='--', marker='s', label='AV (fusion_search)'),
    'AVmanual': dict(color='#00b894', ls=':',  marker='^', label='AV, run manual 16 menit'),
}
INK, INK2, GRID = '#1f1f1f', '#5c5c5c', '#e3e3e3'

plt.rcParams.update({
    'font.family': 'DejaVu Sans', 'font.size': 11, 'axes.titlesize': 13, 'axes.titleweight': 'bold',
    'axes.labelsize': 11.5, 'axes.edgecolor': INK2, 'axes.labelcolor': INK, 'xtick.color': INK2,
    'ytick.color': INK2, 'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.8,
    'axes.spines.top': False, 'axes.spines.right': False, 'legend.frameon': False,
    'legend.fontsize': 10.5, 'figure.facecolor': 'white', 'savefig.facecolor': 'white',
    'svg.fonttype': 'none', 'pdf.fonttype': 42,
})


def rows(path):
    try:
        with open(path) as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def col(rs, key):
    return np.array([float(r[key]) if r.get(key) not in (None, '') else np.nan for r in rs])


def rolling(x, n):
    if len(x) < n:
        return x
    k = np.ones(n) / n
    y = np.convolve(x, k, mode='valid')
    return np.concatenate([np.full(n - 1, np.nan), y])


def save(fig, out, name, dpi):
    fig.tight_layout()
    for ext in ('png', 'pdf', 'svg'):
        fig.savefig(os.path.join(out, f'{name}.{ext}'), dpi=dpi if ext == 'png' else None, bbox_inches='tight')
    plt.close(fig)
    print('  ', name)


def note(ax, text, width=120):
    import textwrap
    ax.text(0.0, -0.2, textwrap.fill(text, width), transform=ax.transAxes, fontsize=9, color=INK2, va='top')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default='20261130')
    ap.add_argument('--root', default='data/runs')
    ap.add_argument('--out', default=None)
    ap.add_argument('--dpi', type=int, default=600)
    a = ap.parse_args()
    out = a.out or f'data/reports/figures/{a.date}'
    os.makedirs(out, exist_ok=True)
    R = lambda name: os.path.join(a.root, f'{a.date}_{name}')

    sa1 = {c: dict(res=rows(f'{R(c + "_SA1_t1")}/resources.csv'),
                   gm=rows(f'{R(c + "_SA1_t1")}/csv/gaze_metrics.csv')) for c in ('V', 'AV')}
    sa7 = {c: dict(res=rows(f'{R(c + "_SA7_t1")}/resources.csv'),
                   gm=rows(f'{R(c + "_SA7_t1")}/csv/gaze_metrics.csv'),
                   cue=rows(f'{R(c + "_SA7_t1")}/csv/audio_cue.csv')) for c in ('V', 'AV')}
    manual = rows(f'{R("AV_SA1manual_t1")}/resources.csv')

    # ---------------------------------------------------------------- 1. SA1 RAM gaze over time
    fig, ax = plt.subplots(figsize=(10, 5.2))
    series = [('V', sa1['V']['res']), ('AV', sa1['AV']['res'])] + ([('AVmanual', manual)] if manual else [])
    for c, rs in series:
        if not rs:
            continue
        t = col(rs, 't_sec') / 60
        y = col(rs, 'gaze_rss_mb')
        y[y < 500] = np.nan  # first samples: node still loading its models
        y = rolling(y, 15)
        s = STYLE[c]
        ax.plot(t, y, color=s['color'], ls=s['ls'], lw=2.2, label=s['label'])
        idx = np.arange(30, len(t), 60)
        ax.plot(t[idx], y[idx], ls='none', marker=s['marker'], ms=7, color=s['color'],
                markeredgecolor='white', markeredgewidth=1.2)
    ax.axvspan(0, 5, color=INK2, alpha=0.07, lw=0)
    ax.text(2.5, ax.get_ylim()[1], 'pemanasan', ha='center', va='top', fontsize=9.5, color=INK2)
    ax.set_title('SA1 · Memori gaze node selama run')
    ax.set_xlabel('Waktu sejak node mulai (menit)')
    ax.set_ylabel('RSS gaze node (MB)\nrata-rata bergerak 15 s')
    ax.set_ylim(1040, 1160)
    ax.legend(loc='lower right')
    note(ax, 'Penanda tiap 1 menit; sampel saat model masih dimuat (< 500 MB) dibuang. RAM naik ±40–70 MB pada 3–5 menit '
             'pertama lalu mendatar: pemanasan, bukan kebocoran.')
    save(fig, out, 'fig01_SA1_ram_gaze', a.dpi)

    # ---------------------------------------------------------------- 2. SA1 decision rate over time
    fig, ax = plt.subplots(figsize=(10, 5.2))
    for c in ('V', 'AV'):
        gm = sa1[c]['gm']
        if not gm:
            continue
        t = col(gm, 'timestamp_sec')
        sec = np.floor(t).astype(int)
        cnt = np.bincount(sec - sec.min())
        tt = (np.arange(len(cnt)) + sec.min()) / 60
        y = rolling(cnt.astype(float), 10)
        s = STYLE[c]
        ax.plot(tt, y, color=s['color'], ls=s['ls'], lw=2, label=s['label'])
        idx = np.arange(30, len(tt), 60)
        ax.plot(tt[idx], y[idx], ls='none', marker=s['marker'], ms=7, color=s['color'],
                markeredgecolor='white', markeredgewidth=1.2)
    ax.axhline(3, color=INK2, lw=1.2, ls=(0, (1, 2)))
    ax.text(0.1, 3.08, 'batas lulus SA7: ≥ 3 siklus/s', fontsize=9.5, color=INK2)
    # what the gaze node was doing in the AV run (from rosout): audio search and nods
    gm_av = sa1['AV']['gm']
    ro_av = rows(f'{R("AV_SA1_t1")}/csv/rosout.csv')
    if gm_av and ro_av:
        t0 = float(gm_av[0]['bag_epoch_sec']) - float(gm_av[0]['timestamp_sec'])
        ev = lambda key: [(float(x['bag_epoch_sec']) - t0) / 60 for x in ro_av if key in x['message']]
        s_t, n_t = ev('AUDIO SEARCH] Menoleh'), ev('MENGANGGUK')
        ax.plot(s_t, [0.55] * len(s_t), ls='none', marker='|', ms=16, mew=2, color=STYLE['AV']['color'],
                label=f'AV: mulai search ke suara ({len(s_t)}×)')
        ax.plot(n_t, [1.25] * len(n_t), ls='none', marker='D', ms=6, color=INK, markeredgecolor='white',
                label=f'AV: angguk, deteksi dilewati 1 s ({len(n_t)}×)')
    ax.set_ylim(bottom=0)
    ax.set_title('SA1 · Laju keputusan gaze selama 10 menit')
    ax.set_xlabel('Waktu sejak trigger (menit)')
    ax.set_ylabel('Siklus keputusan per detik\n(rata-rata bergerak 10 s)')
    ax.legend(loc='lower center', bbox_to_anchor=(0.5, 0.2), ncol=2)
    note(ax, 'Satu siklus = satu baris /experiment/gaze_metrics. Run V berjalan tanpa orang di depan robot (0 kali '
             '"Target Stabil"), sedangkan di run AV ada orang (43 kali). Penurunan laju AV terjadi saat ada orang, '
             'search, dan angguk, bukan karena beban audio; perbandingan V-AV run ini tidak setara.')
    save(fig, out, 'fig02_SA1_gaze_rate', a.dpi)

    # ---------------------------------------------------------------- 3. SA1 CPU gaze over time
    fig, ax = plt.subplots(figsize=(10, 5.2))
    for c in ('V', 'AV'):
        rs = sa1[c]['res']
        if not rs:
            continue
        t = col(rs, 't_sec') / 60
        y = rolling(col(rs, 'gaze_cpu_pct'), 15)
        s = STYLE[c]
        ax.plot(t, y, color=s['color'], ls=s['ls'], lw=2, label=s['label'])
        idx = np.arange(30, len(t), 60)
        ax.plot(t[idx], y[idx], ls='none', marker=s['marker'], ms=7, color=s['color'],
                markeredgecolor='white', markeredgewidth=1.2)
    ax.set_ylim(bottom=0)
    ax.set_title('SA1 · Pemakaian CPU gaze node')
    ax.set_xlabel('Waktu sejak node mulai (menit)')
    ax.set_ylabel('CPU gaze node (%, 100% = 1 core)\nrata-rata bergerak 15 s')
    ax.legend(loc='lower right')
    save(fig, out, 'fig03_SA1_cpu_gaze', a.dpi)

    # ---------------------------------------------------------------- 4. SA7 CPU per node (two panels: gaze | others)
    nodes = ['mic', 'doa', 'cam', 'op3', 'rec', 'pipewire', 'state']
    names = {'mic': 'mic', 'doa': 'DoA', 'cam': 'kamera', 'op3': 'op3_manager', 'rec': 'rosbag',
             'pipewire': 'PipeWire', 'state': 'state machine'}

    def mean_after(rs, key, skip=5):
        v = [float(r[key]) for r in rs[skip:] if r.get(key) not in (None, '')]
        return st.mean(v) if v else 0.0

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.2), gridspec_kw={'width_ratios': [1, 3.2]})
    w = 0.38
    for i, c in enumerate(('V', 'AV')):
        s = STYLE[c]
        g = mean_after(sa7[c]['res'], 'gaze_cpu_pct')
        a1.bar(i, g, width=0.6, color=s['color'], edgecolor='white', linewidth=2,
               hatch=None if c == 'V' else '//', label=s['label'])
        a1.text(i, g + 5, f'{g:.0f}%', ha='center', va='bottom', fontsize=10.5, color=INK)
        vals = [mean_after(sa7[c]['res'], f'{n}_cpu_pct') for n in nodes]
        x = np.arange(len(nodes)) + (i - 0.5) * w
        a2.bar(x, vals, width=w, color=s['color'], edgecolor='white', linewidth=2,
               hatch=None if c == 'V' else '//', label=s['label'])
        for xi, v in zip(x, vals):
            a2.text(xi, v + 0.3, f'{v:.1f}' if v else '—', ha='center', va='bottom', fontsize=9, color=INK)
    a1.set_xticks([0, 1], ['V', 'AV'])
    a1.set_title('Gaze node')
    a1.set_ylabel('CPU rata-rata (%, 100% = 1 core)')
    a1.set_ylim(0, max(a1.get_ylim()[1], 470))
    a2.set_xticks(np.arange(len(nodes)), [names[n] for n in nodes], rotation=20, ha='right')
    a2.set_title('Node lain (skala berbeda)')
    a2.legend(loc='upper right')
    fig.suptitle('SA7 · CPU per node, run S1 70 s', fontsize=13, fontweight='bold', x=0.01, ha='left')
    for ax in (a1, a2):
        ax.grid(axis='x', visible=False)
    a2.text(0, -0.32, '"—" = node tidak berjalan pada kondisi itu (mic dan DoA hanya di AV). 5 detik pertama dibuang.',
            transform=a2.transAxes, fontsize=9, color=INK2)
    save(fig, out, 'fig04_SA7_cpu_per_node', a.dpi)

    # ---------------------------------------------------------------- 5. SA7 RAM per node
    fig, ax = plt.subplots(figsize=(12, 5.2))
    nodes_r = ['gaze'] + nodes
    for i, c in enumerate(('V', 'AV')):
        s = STYLE[c]
        vals = [mean_after(sa7[c]['res'], f'{n}_rss_mb') for n in nodes_r]
        x = np.arange(len(nodes_r)) + (i - 0.5) * w
        ax.bar(x, vals, width=w, color=s['color'], edgecolor='white', linewidth=2,
               hatch=None if c == 'V' else '//', label=s['label'])
        for xi, v in zip(x, vals):
            ax.text(xi, v + 12, f'{v:.0f}' if v else '—', ha='center', va='bottom', fontsize=9, color=INK)
    ax.set_xticks(np.arange(len(nodes_r)), ['gaze'] + [names[n] for n in nodes], rotation=20, ha='right')
    ax.set_ylabel('RSS rata-rata (MB)')
    ax.set_title('SA7 · Memori per node, run S1 70 s')
    ax.grid(axis='x', visible=False)
    ax.legend(loc='upper right')
    save(fig, out, 'fig05_SA7_ram_per_node', a.dpi)

    # ---------------------------------------------------------------- 6. SA7 latency + FPS distributions
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.2))
    lat = [col(sa7[c]['gm'], 'ai_latency_ms') for c in ('V', 'AV')]
    fps = [col(sa7[c]['gm'], 'fps') for c in ('V', 'AV')]
    for ax, data, ttl, yl in ((a1, lat, 'Latensi pemrosesan per frame', 'Latensi (ms)'),
                              (a2, fps, 'FPS pemrosesan', 'FPS (1 / waktu proses)')):
        bp = ax.boxplot(data, positions=[0, 1], widths=0.5, patch_artist=True, showfliers=True,
                        medianprops=dict(color=INK, lw=2), whiskerprops=dict(color=INK2),
                        capprops=dict(color=INK2), flierprops=dict(marker='.', ms=4, markeredgecolor=INK2))
        for patch, c in zip(bp['boxes'], ('V', 'AV')):
            patch.set_facecolor(STYLE[c]['color']); patch.set_alpha(0.85)
            patch.set_hatch(None if c == 'V' else '//'); patch.set_edgecolor('white')
        for i, d in enumerate(data):
            m = np.nanmedian(d)
            ax.text(i + 0.3, m, f'median {m:.1f}', va='center', fontsize=9.5, color=INK)
        ax.set_xticks([0, 1], [STYLE['V']['label'], STYLE['AV']['label']])
        ax.set_title(ttl); ax.set_ylabel(yl); ax.grid(axis='x', visible=False)
    n = [len(d) for d in lat]
    fig.suptitle('SA7 · Distribusi latensi dan FPS gaze node', fontsize=13, fontweight='bold', x=0.01, ha='left')
    a1.text(0, -0.15, f'n = {n[0]} (V) dan {n[1]} (AV) siklus. Kotak = kuartil, garis tengah = median.',
            transform=a1.transAxes, fontsize=9, color=INK2)
    save(fig, out, 'fig06_SA7_latency_fps', a.dpi)

    # ---------------------------------------------------------------- 7. SA7 summary: V vs AV with the pass line
    fig, axs = plt.subplots(1, 3, figsize=(12, 4.6))
    metr = [('Laju keputusan (siklus/s)', lambda c: len(sa7[c]['gm']) / max(1e-6, np.ptp(col(sa7[c]['gm'], 'timestamp_sec')))),
            ('FPS median', lambda c: float(np.nanmedian(col(sa7[c]['gm'], 'fps')))),
            ('CPU total BRONE (%)', lambda c: mean_after(sa7[c]['res'], 'brone_cpu_pct'))]
    for ax, (ttl, f) in zip(axs, metr):
        vals = [f(c) for c in ('V', 'AV')]
        for i, (c, v) in enumerate(zip(('V', 'AV'), vals)):
            ax.bar(i, v, width=0.6, color=STYLE[c]['color'], edgecolor='white', linewidth=2,
                   hatch=None if c == 'V' else '//', label=STYLE[c]['label'])
            ax.text(i, v * 1.01, f'{v:.2f}' if v < 50 else f'{v:.0f}', ha='center', va='bottom', fontsize=10, color=INK)
        ax.set_xticks([0, 1], ['V', 'AV']); ax.set_title(ttl, fontsize=11.5); ax.grid(axis='x', visible=False)
        ax.set_ylim(0, max(vals) * 1.18)
    axs[0].axhline(3, color=INK2, lw=1.2, ls=(0, (1, 2)))
    axs[0].text(1.45, 3, '≥ 3', va='center', fontsize=9, color=INK2)
    v, av = metr[1][1]('V'), metr[1][1]('AV')
    axs[1].text(0.5, -0.17, f'Turun {100 * (v - av) / v:.1f}% (batas lulus ≤ 10%)', transform=axs[1].transAxes,
                ha='center', fontsize=9.5, color=INK2)
    handles, labels = axs[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper right', ncol=2)
    fig.suptitle('SA7 · Ringkasan V vs AV (S1, 70 s)', fontsize=13, fontweight='bold', x=0.01, ha='left')
    save(fig, out, 'fig07_SA7_summary', a.dpi)

    # ---------------------------------------------------------------- 8. AV: /audio/cue interval
    cue = sa7['AV']['cue'] or rows(f'{R("AV_SA1_t1")}/csv/audio_cue.csv')
    if cue:
        t = col(cue, 'bag_time_sec')
        dt = np.diff(t) * 1000
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.hist(dt, bins=np.arange(0, max(200, np.nanpercentile(dt, 99.5)) + 4, 4), color=STYLE['AV']['color'],
                edgecolor='white', linewidth=1, label=f'AV · {1000 / np.nanmean(dt):.2f} Hz rata-rata')
        ax.axvline(64, color=INK, lw=1.5, ls='--', label='64 ms = 1024 sampel @ 16 kHz')
        ax.set_title('SA7 · Selang antar pesan /audio/cue')
        ax.set_xlabel('Selang (ms)'); ax.set_ylabel('Jumlah pesan'); ax.legend(loc='upper right')
        ax.grid(axis='x', visible=False)
        note(ax, 'Pesan kadang tiba berpasangan (selang ±0 ms lalu ±128 ms) karena mic mengirim dua blok sekaligus; '
                 'rata-ratanya tetap 64 ms per blok.', width=110)
        save(fig, out, 'fig08_SA7_audio_cue_interval', a.dpi)

    # ---------------------------------------------------------------- summary table (CSV) next to the figures
    with open(os.path.join(out, 'summary_SA1_SA7.csv'), 'w', newline='') as f:
        w_ = csv.writer(f)
        w_.writerow(['run', 'cycles_per_s', 'fps_median', 'latency_ms_median', 'gaze_cpu_pct', 'brone_cpu_pct',
                     'gaze_rss_first_min_mb', 'gaze_rss_last_min_mb'])
        for tst, dd in (('SA1', sa1), ('SA7', sa7)):
            for c in ('V', 'AV'):
                gm, rs = dd[c]['gm'], dd[c]['res']
                if not gm or not rs:
                    continue
                ts = col(gm, 'timestamp_sec'); rss = col(rs, 'gaze_rss_mb')
                w_.writerow([f'{tst}-{c}', round(len(gm) / np.ptp(ts), 2), round(float(np.nanmedian(col(gm, 'fps'))), 2),
                             round(float(np.nanmedian(col(gm, 'ai_latency_ms'))), 1),
                             round(mean_after(rs, 'gaze_cpu_pct'), 1), round(mean_after(rs, 'brone_cpu_pct'), 1),
                             round(float(np.nanmean(rss[5:65])), 1), round(float(np.nanmean(rss[-60:])), 1)])
    print('figures in', out)


if __name__ == '__main__':
    main()
