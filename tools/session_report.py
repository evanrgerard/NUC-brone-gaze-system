#!/usr/bin/env python3
"""Progress-report figures + table for one brone_auto.sh session (numpy/matplotlib only).

    python3 tools/session_report.py <out_dir> data/runs/20261125_*_S1_t*
    e.g. python3 tools/session_report.py data/reports/20261125_S1 data/runs/20261125_*

Runs without csv/ (failed runs) are listed in the table as "gagal".
Writes: ringkasan.csv, tabel_ringkasan.png, fig1_performa.png, fig2_audio.png,
fig3_timeline_<run>.png (one per successful run), fig4_resource.png.

Runs recorded with talk (brone_auto.sh --talk, tag +T, gaze_metrics has
talk_speaking) also get echo columns in ringkasan.csv: how much the robot
spoke, and whether the head / audio reacted to the robot's OWN voice
(should be ~0 with talk_sync). The timeline marks robot speech in orange.
"""
import csv
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

COND_COLOR = {'V': '#1baf7a', 'AV-NS': '#2a78d6', 'AV': '#eb6834'}
INK, INK2, GRID, SURF = '#0b0b0b', '#52514e', '#e4e3df', '#fcfcfb'
plt.rcParams.update({
    'font.size': 12, 'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2,
    'ytick.color': INK2, 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.8, 'axes.axisbelow': True,
    'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.dpi': 200,
    'axes.titlesize': 14, 'axes.titleweight': 'bold', 'axes.titlecolor': INK,
})


def rd(p):
    with open(p) as f:
        return list(csv.DictReader(f))


def num(v):
    return float(v) if v not in ('', None, 'None') else np.nan


def load(run):
    name = os.path.basename(run.rstrip('/'))
    info = {}
    if os.path.exists(f'{run}/info.txt'):
        for line in open(f'{run}/info.txt'):
            k, _, v = line.partition(':')
            info[k.strip()] = v.strip()
    tagged = name.split('_')[1]           # e.g. AV-NS+E+T
    cond, *tags = tagged.split('+')
    d = {'run': name, 'cond': cond, 'tags': tags, 'trial': name.rsplit('_t', 1)[-1], 'ok': os.path.exists(f'{run}/csv/gaze_metrics.csv')}
    if not d['ok']:
        return d
    g = rd(f'{run}/csv/gaze_metrics.csv')
    a = rd(f'{run}/csv/audio_cue.csv')
    j = rd(f'{run}/csv/joint_states.csv')
    ev = rd(f'{run}/events.csv')
    res = rd(f'{run}/resources.csv')
    t0 = [num(e['epoch_sec']) for e in ev if e['event'] == 'scenario_start'][0]
    t1 = [num(e['epoch_sec']) for e in ev if e['event'] == 'scenario_end'][0]
    spk = list(zip([num(e['epoch_sec']) - t0 for e in ev if e['event'].endswith('mulai')],
                   [num(e['epoch_sec']) - t0 for e in ev if e['event'].endswith('selesai')]))
    inspk = lambda t: any(x <= t <= y for x, y in spk)  # noqa: E731

    gt = np.array([num(x['bag_epoch_sec']) for x in g]) - t0
    m = (gt >= 0) & (gt <= t1 - t0)
    nface = np.array([len(json.loads(x['participants'])) for x in g])
    at = np.array([num(x['bag_epoch_sec']) for x in a]) - t0
    am = (at >= 0) & (at <= t1 - t0)
    vad = np.array([x['is_speech'] == 'True' for x in a])
    doa = np.array([num(x['direction_deg']) for x in a])
    aspk = np.array([inspk(t) for t in at])
    d.update(
        t_end=t1 - t0, spk=spk,
        g_t=gt, fps=np.array([num(x['fps']) for x in g]), lat=np.array([num(x['ai_latency_ms']) for x in g]),
        nface=nface, ontarget=np.array([x['is_on_target'] == 'True' for x in g]),
        search=np.array([x['audio_search_active'] == 'True' for x in g]),
        a_t=at, vad=vad, doa=doa,
        j_t=np.array([num(x['bag_epoch_sec']) for x in j]) - t0,
        pan=np.degrees([num(x['head_pan']) for x in j]),
        sys_cpu=np.array([num(x['sys_cpu_pct']) for x in res]),
        gaze_cpu=np.array([num(x['gaze_cpu_pct']) for x in res]),
        mem=np.array([num(x['sys_mem_used_mb']) for x in res]),
        gaze_rss=np.array([num(x['gaze_rss_mb']) for x in res]),
    )
    d['talk'] = bool(g) and 'talk_speaking' in g[0] and 'T' in tags
    if d['talk']:
        tspk = np.array([x['talk_speaking'] == 'True' for x in g])
        aud = np.array([x['audio_active'] == 'True' for x in g])
        # robot-speech flag at every joint sample (nearest earlier gaze frame)
        jt, jpan = d['j_t'], d['pan']
        idx = np.clip(np.searchsorted(gt, jt, 'right') - 1, 0, len(gt) - 1)
        vel = np.abs(np.diff(jpan)) / np.maximum(np.diff(jt), 1e-3)
        jspk = tspk[idx][1:]
        jm = (jt[1:] >= 0) & (jt[1:] <= t1 - t0)
        d['talk_spk'] = tspk
        d['talk_summary'] = {
            'spk_pct': tspk[m].mean() * 100,
            'audio_on_spk': aud[m & tspk].mean() * 100 if (m & tspk).any() else np.nan,
            'search_on_spk': d['search'][m & tspk].mean() * 100 if (m & tspk).any() else np.nan,
            'pan_vel_spk': np.nanmean(vel[jm & jspk]) if (jm & jspk).any() else np.nan,
            'pan_vel_quiet': np.nanmean(vel[jm & ~jspk]) if (jm & ~jspk).any() else np.nan,
        }
    hit = am & aspk & vad
    d['summary'] = {
        'fps': np.nanmean(d['fps']), 'lat': np.nanmean(d['lat']), 'lat_p95': np.nanpercentile(d['lat'], 95),
        'face': (nface[m] > 0).mean() * 100, 'ontarget': d['ontarget'][m].mean() * 100,
        'vad_spk': vad[am & aspk].mean() * 100, 'vad_quiet': vad[am & ~aspk].mean() * 100,
        'doa_med': np.median(doa[hit]) if hit.any() else np.nan, 'doa_n': int(hit.sum()),
        'pan_range': (d['pan'].min(), d['pan'].max()),
        'cpu': np.nanmean(d['sys_cpu']), 'gaze_cpu': np.nanmean(d['gaze_cpu']),
        'mem': np.nanmean(d['mem']) / 1024, 'gaze_rss': np.nanmax(d['gaze_rss']),
    }
    return d


def label(d):
    tags = ''.join('+' + t for t in d.get('tags', []))
    return f"{d['cond']}{tags} t{d['trial']}"


def write_table(runs, out):
    hdr = ['Run', 'Kondisi', 'Status', 'FPS', 'Latensi (ms)', 'Latensi p95 (ms)', 'Wajah terdeteksi (%)',
           'On-target (%)', 'VAD saat bicara (%)', 'VAD saat diam (%)', 'DOA median (deg, benar=0)',
           'CPU sistem (%)', 'CPU gaze node (%)', 'RAM sistem (GB)',
           'Robot bicara (%)', 'Audio aktif saat robot bicara (%, ideal 0)',
           'Audio search saat robot bicara (%, ideal 0)',
           'Kecepatan pan saat robot bicara (deg/s)', 'Kecepatan pan saat robot diam (deg/s)']
    n_talk = 5
    rows = []
    for d in runs:
        if not d['ok']:
            rows.append([d['run'], d['cond'], 'gagal'] + [''] * (len(hdr) - 3))
            continue
        s = d['summary']
        rows.append([d['run'], d['cond'], 'ok', f"{s['fps']:.1f}", f"{s['lat']:.0f}", f"{s['lat_p95']:.0f}",
                     f"{s['face']:.0f}", f"{s['ontarget']:.0f}", f"{s['vad_spk']:.1f}", f"{s['vad_quiet']:.1f}",
                     f"{s['doa_med']:.0f}", f"{s['cpu']:.0f}", f"{s['gaze_cpu']:.0f}", f"{s['mem']:.1f}"])
        if d.get('talk'):
            t = d['talk_summary']
            rows[-1] += [f"{t['spk_pct']:.1f}", f"{t['audio_on_spk']:.1f}", f"{t['search_on_spk']:.1f}",
                         f"{t['pan_vel_spk']:.1f}", f"{t['pan_vel_quiet']:.1f}"]
        else:
            rows[-1] += [''] * n_talk
    with open(f'{out}/ringkasan.csv', 'w', newline='') as f:
        csv.writer(f).writerows([hdr] + rows)

    short = ['Run', 'Status', 'FPS', 'Latensi\n(ms)', 'Wajah\nterdeteksi', 'On-target', 'VAD saat\nbicara',
             'DOA\nmedian', 'CPU\nsistem']
    cells = []
    for d in runs:
        if not d['ok']:
            cells.append([label(d), 'gagal start', '–', '–', '–', '–', '–', '–', '–'])
            continue
        s = d['summary']
        cells.append([label(d), 'ok', f"{s['fps']:.1f}", f"{s['lat']:.0f}", f"{s['face']:.0f}%",
                      f"{s['ontarget']:.0f}%", f"{s['vad_spk']:.1f}%", f"{s['doa_med']:.0f}°", f"{s['cpu']:.0f}%"])
    fig, ax = plt.subplots(figsize=(12, 0.55 * len(cells) + 1.3))
    ax.axis('off')
    tb = ax.table(cellText=cells, colLabels=short, loc='center', cellLoc='center')
    tb.auto_set_font_size(False)
    tb.set_fontsize(12)
    tb.scale(1, 2.0)
    for (r, c), cell in tb.get_celld().items():
        cell.set_edgecolor(GRID)
        if r == 0:
            cell.set_text_props(weight='bold', color=INK)
            cell.set_facecolor('#f0efec')
            cell.set_height(cell.get_height() * 1.4)
        elif cells[r - 1][1] != 'ok':
            cell.set_text_props(color='#a3a29d')
    ax.set_title('Ringkasan per run – Skenario S1 (A di depan robot, 0°, 1,5 m)', loc='left', pad=6)
    fig.savefig(f'{out}/tabel_ringkasan.png', bbox_inches='tight')
    plt.close(fig)


def bars(ax, ok, key, title, unit, fmt='{:.1f}'):
    xs = np.arange(len(ok))
    vals = [d['summary'][key] for d in ok]
    ax.bar(xs, vals, width=0.6, color=[COND_COLOR[d['cond']] for d in ok])
    for x, v in zip(xs, vals):
        ax.text(x, v, fmt.format(v), ha='center', va='bottom', fontsize=11, color=INK)
    ax.set_xticks(xs, [label(d) for d in ok])
    ax.set_title(title, loc='left')
    ax.set_ylabel(unit)
    ax.grid(axis='x', visible=False)


def legend(fig, conds):
    from matplotlib.patches import Patch
    names = {'V': 'V (visual saja)', 'AV-NS': 'AV-NS (audio, tanpa menoleh)', 'AV': 'AV (audio + menoleh)'}
    fig.legend(handles=[Patch(color=COND_COLOR[c], label=names[c]) for c in conds], loc='lower center',
               ncol=len(conds), frameon=False, bbox_to_anchor=(0.5, -0.02))


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    runs = [load(r) for r in sys.argv[2:] if os.path.isdir(r)]
    order = {'V': 0, 'AV-NS': 1, 'AV': 2}
    runs.sort(key=lambda d: (order.get(d['cond'], 9), d['trial']))
    write_table(runs, out)
    ok = [d for d in runs if d['ok']]
    conds = [c for c in order if any(d['cond'] == c for d in ok)]

    fig, axs = plt.subplots(1, 2, figsize=(13, 4.8))
    bars(axs[0], ok, 'fps', 'Kecepatan pemrosesan gaze node', 'FPS')
    bars(axs[1], ok, 'lat', 'Latensi inferensi per frame (rata-rata)', 'ms', '{:.0f}')
    legend(fig, conds)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(f'{out}/fig1_performa.png', bbox_inches='tight')
    plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(13, 4.8))
    xs = np.arange(len(ok))
    w = 0.36
    axs[0].bar(xs - w / 2, [d['summary']['vad_spk'] for d in ok], w, color='#2a78d6', label='saat A bicara')
    axs[0].bar(xs + w / 2, [d['summary']['vad_quiet'] for d in ok], w, color='#a3a29d', label='saat diam')
    axs[0].set_xticks(xs, [label(d) for d in ok])
    axs[0].set_ylabel('% frame audio dengan is_speech')
    axs[0].set_title('Deteksi suara (VAD)', loc='left')
    axs[0].legend(frameon=False)
    axs[0].grid(axis='x', visible=False)
    for i, d in enumerate(ok):
        m = (d['a_t'] >= 0) & d['vad'] & np.array([any(x <= t <= y for x, y in d['spk']) for t in d['a_t']])
        jit = (np.random.default_rng(i).random(m.sum()) - 0.5) * 0.3
        axs[1].scatter(i + jit, d['doa'][m], s=36, color=COND_COLOR[d['cond']], edgecolor=SURF, linewidth=1)
    axs[1].axhline(0, color=INK, linewidth=1.5, linestyle='--')
    axs[1].text(len(ok) - 0.5, 4, 'arah sebenarnya (0°)', ha='right', va='bottom', color=INK, fontsize=11)
    axs[1].set_xticks(xs, [label(d) for d in ok])
    axs[1].set_ylim(-180, 180)
    axs[1].set_yticks(range(-180, 181, 45))
    axs[1].set_ylabel('arah suara terdeteksi (deg)')
    axs[1].set_title('Arah suara (DOA) saat A bicara', loc='left')
    axs[1].grid(axis='x', visible=False)
    legend(fig, conds)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(f'{out}/fig2_audio.png', bbox_inches='tight')
    plt.close(fig)

    for d in ok:
        fig, axs = plt.subplots(3, 1, figsize=(13, 7.5), sharex=True, gridspec_kw={'height_ratios': [2.2, 1, 1]})
        for ax in axs:
            for x, y in d['spk']:
                ax.axvspan(x, y, color='#2a78d6', alpha=0.10, linewidth=0)
            if d.get('talk'):  # robot's own speech (talk_speaking)
                ax.fill_between(d['g_t'], 0, 1, where=d['talk_spk'], transform=ax.get_xaxis_transform(),
                                color='#eb6834', alpha=0.15, linewidth=0, step='post')
        axs[0].plot(d['j_t'], d['pan'], color=COND_COLOR[d['cond']], linewidth=2)
        axs[0].axhline(0, color=INK2, linewidth=1, linestyle='--')
        axs[0].set_ylabel('head pan (deg)')
        axs[0].set_title(f"{d['run']} – gerak kepala robot (area biru = A sedang bicara"
                         + (", oranye = robot bicara)" if d.get('talk') else ")"), loc='left')
        s = d['search']
        if s.any():
            axs[0].scatter(d['g_t'][s], np.interp(d['g_t'][s], d['j_t'], d['pan']), s=60, color=INK, zorder=3,
                           label='menoleh ke suara (audio search)')
            axs[0].legend(frameon=False, loc='upper right')
        axs[1].step(d['g_t'], d['nface'] > 0, where='post', color='#1baf7a', linewidth=2)
        axs[1].set_yticks([0, 1], ['tidak', 'ya'])
        axs[1].set_ylabel('wajah')
        m = d['vad']
        axs[2].scatter(d['a_t'][m], d['doa'][m], s=30, color='#2a78d6', edgecolor=SURF, linewidth=1)
        axs[2].axhline(0, color=INK2, linewidth=1, linestyle='--')
        axs[2].set_ylim(-180, 180)
        axs[2].set_yticks([-180, -90, 0, 90, 180])
        axs[2].set_ylabel('DOA (deg)')
        axs[2].set_xlabel('waktu sejak skenario mulai (s)')
        axs[2].set_xlim(0, d['t_end'])
        fig.tight_layout()
        fig.savefig(f"{out}/fig3_timeline_{label(d).replace(' ', '_')}.png", bbox_inches='tight')
        plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(13, 4.8))
    bars(axs[0], ok, 'gaze_cpu', 'CPU gaze node (100% = 1 core)', '% CPU', '{:.0f}')
    bars(axs[1], ok, 'mem', 'RAM terpakai seluruh sistem', 'GB')
    legend(fig, conds)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(f'{out}/fig4_resource.png', bbox_inches='tight')
    plt.close(fig)
    print('wrote', out)


if __name__ == '__main__':
    main()
