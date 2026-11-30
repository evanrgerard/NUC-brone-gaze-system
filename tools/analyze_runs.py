#!/usr/bin/env python3
"""Compute the evaluation metrics of TEST_SCENARIOS.md (section 2.7) for run folders.

    python3 tools/analyze_runs.py data/runs/20261201_*      # one or more run folders
    python3 tools/analyze_runs.py data/runs/* --out data/reports --match-deg 15

Input per run folder (made by brone_session.sh / brone_auto.sh + bag_to_csv.py):
    info.txt, events.csv ("X mulai" / "X selesai", scenario_start/_end),
    csv/gaze_metrics.csv, csv/audio_cue.csv, csv/rosout.csv, resources.csv,
    and the scenario timeline (timeline.csv in the run folder, else
    data/scenarios/<scenario>.csv, or --timeline) for the "pos,<who>,<deg>" lines.

Output (appended rows are replaced when a run is analysed again):
    <out>/runs_summary.csv   one row per run: configuration, scenario, trial and
                             every metric (long format input for ANOVA)
    <out>/onsets.csv         one row per speech onset: gaze lag, time to on-target,
                             search start, DoA latency (for per-turn analysis)
and a short report on the terminal.

Who is the target: gaze_metrics "target_id" (logged since 30 Nov 2026). Older
runs do not have it; there the highest-scored participant is used instead and
the row is marked target_source=top_score (exact only without hysteresis).
A detected person is mapped to a speaker label (A, B, P1 ...) when its
azimuth_deg is within --match-deg of that speaker's timeline position.

Metric definitions (TEST_SCENARIOS.md 2.7), all within scenario_start..scenario_end:
  tot_pct            % cycles inside a speaker's speech windows where the target
                     is that speaker AND is_on_target
  target_acc_pct     % cycles while someone speaks where the target is one of
                     the people speaking
  gaze_lag_s         onset -> first cycle with target = that speaker (mean over
                     onsets that reached it; misses counted in lag_miss)
  on_target_s        onset -> first cycle with target = speaker and on target
  spurious_per_min   target changes (by speaker label) to someone not speaking
  search_start_s     onset -> first audio_search_active (only onsets with search)
  doa_*              circular error of /audio/cue direction vs the speaker's
                     position, speech frames inside that speaker's windows
  vad_tpr / vad_fpr  % is_speech frames inside / outside all speech windows
"""
import argparse
import csv
import json
import math
import os
import re
import statistics as st
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


# ---------------------------------------------------------------- helpers
def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def read_csv(path):
    if not os.path.isfile(path):
        return []
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def truthy(v):
    return str(v).strip().lower() in ('true', '1', 'yes')


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(st.fmean(xs), 3) if xs else None


def pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def percentile(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 3)


def slope(ts, ys):
    pts = [(t, y) for t, y in zip(ts, ys) if t is not None and y is not None]
    if len(pts) < 3:
        return None
    mt = st.fmean(t for t, _ in pts)
    my = st.fmean(y for _, y in pts)
    den = sum((t - mt) ** 2 for t, _ in pts)
    return sum((t - mt) * (y - my) for t, y in pts) / den if den else None


# ---------------------------------------------------------------- run inputs
def read_info(run):
    info = {}
    path = os.path.join(run, 'info.txt')
    if os.path.isfile(path):
        for line in open(path):
            for m in re.finditer(r'(\w+):\s*(\S+)', line):
                info.setdefault(m.group(1), m.group(2))
    return info


def name_parts(run):
    """<YYYYMMDD>_<COND[+flags]>_<SCEN...>_t<N>"""
    m = re.match(r'^(\d{8})_([A-Z][A-Za-z+-]*)_(.+)_t(\d+)$', os.path.basename(run.rstrip('/')))
    return (m.group(2), m.group(3), m.group(4)) if m else (None, None, None)


def read_positions(path):
    pos = {}
    if path and os.path.isfile(path):
        for raw in csv.reader(open(path)):
            if len(raw) >= 3 and raw[0].strip().lower() == 'pos':
                try:
                    pos[raw[1].strip()] = float(raw[2])
                except ValueError:
                    pass
    return pos


def find_timeline(run, scenario, override):
    for p in (override, os.path.join(run, 'timeline.csv'),
              os.path.join(REPO, 'data', 'scenarios', f'{scenario}.csv') if scenario else None):
        if p and os.path.isfile(p):
            return p
    # Bagian B names like K01_Ses1_S2 -> S2
    m = re.search(r'(S\d+)$', scenario or '')
    if m:
        p = os.path.join(REPO, 'data', 'scenarios', f'{m.group(1)}.csv')
        if os.path.isfile(p):
            return p
    return None


def read_events(run):
    rows = read_csv(os.path.join(run, 'events.csv'))
    start = end = None
    windows, open_at = [], {}
    for r in sorted(rows, key=lambda r: fnum(r.get('epoch_sec')) or 0):
        t, ev = fnum(r.get('epoch_sec')), (r.get('event') or '').strip()
        ev = ev[4:] if ev.startswith('src:') else ev        # replay_batch prefix
        if t is None:
            continue
        if ev == 'scenario_start' and start is None:
            start = t
        elif ev == 'scenario_end':
            end = t
        m = re.match(r'^(\S+) (mulai|selesai)$', ev)
        if m:
            who, what = m.groups()
            if what == 'mulai':
                open_at[who] = t
            elif who in open_at:
                windows.append((who, open_at.pop(who), t))
    for who, t in open_at.items():              # never closed: until scenario end
        windows.append((who, t, end if end else t))
    return start, end, sorted(windows, key=lambda w: w[1])


def speaking_at(windows, t):
    return {w for w, a, b in windows if a <= t < b}


# ---------------------------------------------------------------- analysis
def label_of(az, pos, match_deg):
    if az is None or not pos:
        return None
    best = min(pos, key=lambda k: abs(wrap180(az - pos[k])))
    return best if abs(wrap180(az - pos[best])) <= match_deg else None


def gaze_rows(run, t0, t1, pos, match_deg):
    out, source = [], 'target_id'
    for r in read_csv(os.path.join(run, 'csv', 'gaze_metrics.csv')):
        t = fnum(r.get('bag_epoch_sec'))
        if t is None or (t0 is not None and t < t0) or (t1 is not None and t > t1):
            continue
        try:
            parts = json.loads(r.get('participants') or '[]')
        except ValueError:
            parts = []
        tid = r.get('target_id')
        if tid in (None, ''):
            source = 'top_score'
            tgt = max(parts, key=lambda p: p.get('score', 0)) if parts else None
        else:
            tid = int(float(tid))
            tgt = next((p for p in parts if p.get('id') == tid), None)
        out.append({
            't': t,
            'label': label_of(tgt.get('azimuth_deg') if tgt else None, pos, match_deg),
            'on': truthy(r.get('is_on_target')),
            'search': truthy(r.get('audio_search_active')),
            'fps': fnum(r.get('fps')), 'lat': fnum(r.get('ai_latency_ms')),
            'hyst': truthy(r.get('hysteresis_enabled')), 'blocked': truthy(r.get('hyst_blocked')),
            'delta': fnum(r.get('hysteresis_delta')), 'hold': fnum(r.get('hysteresis_hold_sec')),
            'audio_mode': r.get('audio_mode') or None,
        })
    return out, source


def analyse_run(run, args):
    info = read_info(run)
    n_cond, n_scen, n_trial = name_parts(run)
    scenario = info.get('scenario') or n_scen
    timeline = find_timeline(run, scenario, args.timeline)
    pos = read_positions(timeline)
    t0, t1, windows = read_events(run)
    rows, target_source = gaze_rows(run, t0, t1, pos, args.match_deg)

    # configuration: from what the gaze node itself logged, else the run name
    mode = next((r['audio_mode'] for r in rows if r['audio_mode']), info.get('audio_mode'))
    base = {'off': 'V', 'fusion': 'AV-NS', 'fusion_search': 'AV'}.get(mode, (n_cond or '?').split('+')[0])
    hyst = any(r['hyst'] for r in rows) if rows else ('+H' in (n_cond or ''))
    res = {'run': os.path.basename(run.rstrip('/')), 'config': base + ('+H' if hyst else ''),
           'audio': 'AV' if base.startswith('AV') else 'V', 'hysteresis': int(hyst),
           'scenario': scenario, 'trial': info.get('trial') or n_trial,
           'hyst_delta': next((r['delta'] for r in rows if r['hyst']), None),
           'hyst_hold_sec': next((r['hold'] for r in rows if r['hyst']), None),
           'target_source': target_source, 'n_cycles': len(rows)}
    onsets = []
    dur = (t1 - t0) if (t0 and t1) else ((rows[-1]['t'] - rows[0]['t']) if len(rows) > 1 else None)
    res['duration_s'] = round(dur, 1) if dur else None
    res['decisions_per_s'] = round(len(rows) / dur, 2) if dur else None
    res['fps_mean'] = mean(r['fps'] for r in rows)
    res['latency_ms_median'] = percentile([r['lat'] for r in rows], 0.5)
    res['on_target_pct'] = pct(sum(r['on'] for r in rows), len(rows))
    res['hyst_blocked_pct'] = pct(sum(r['blocked'] for r in rows), len(rows)) if hyst else None

    # --- gaze metrics against the speech windows
    in_speech = [r for r in rows if speaking_at(windows, r['t'])]
    res['target_acc_pct'] = pct(sum(1 for r in in_speech if r['label'] in speaking_at(windows, r['t'])),
                                len(in_speech))
    tot_hit = tot_n = 0
    for who, a, b in windows:
        w = [r for r in rows if a <= r['t'] < b]
        tot_n += len(w)
        tot_hit += sum(1 for r in w if r['label'] == who and r['on'])
    res['tot_pct'] = pct(tot_hit, tot_n)
    changes, spurious, prev = 0, 0, None
    for r in rows:
        if r['label'] is not None and prev is not None and r['label'] != prev:
            changes += 1
            if r['label'] not in speaking_at(windows, r['t']):
                spurious += 1
        if r['label'] is not None:
            prev = r['label']
    res['target_changes'] = changes
    res['spurious_per_min'] = round(spurious / (dur / 60.0), 2) if dur else None

    # --- audio cue (DoA, VAD)
    cues = []
    for c in read_csv(os.path.join(run, 'csv', 'audio_cue.csv')):
        t = fnum(c.get('bag_epoch_sec'))
        if t is not None and (t0 is None or t >= t0) and (t1 is None or t <= t1):
            cues.append((t, truthy(c.get('is_speech')), fnum(c.get('direction_deg'))))
    res['audio_cue_hz'] = round(len(cues) / dur, 2) if (cues and dur) else None
    if cues and windows:
        inside = [c for c in cues if speaking_at(windows, c[0])]
        outside = [c for c in cues if not speaking_at(windows, c[0])]
        res['vad_tpr_pct'] = pct(sum(c[1] for c in inside), len(inside))
        res['vad_fpr_pct'] = pct(sum(c[1] for c in outside), len(outside))
    errs = []
    for who, a, b in windows:
        if who not in pos:
            continue
        only_one = [c for c in cues if a <= c[0] < b and c[1] and speaking_at(windows, c[0]) == {who}]
        errs += [wrap180(c[2] - pos[who]) for c in only_one if c[2] is not None]
    if errs:
        res['doa_n'] = len(errs)
        res['doa_mae'] = round(st.fmean(abs(e) for e in errs), 2)
        res['doa_rmse'] = round(math.sqrt(st.fmean(e * e for e in errs)), 2)
        res['doa_bias'] = round(st.fmean(errs), 2)
        res['doa_acc8_pct'] = pct(sum(abs(e) <= 8 for e in errs), len(errs))
        res['doa_acc15_pct'] = pct(sum(abs(e) <= 15 for e in errs), len(errs))

    # two sources at once (SA11): frames in overlap windows
    ov = [c for c in cues if c[1] and c[2] is not None and len(speaking_at(windows, c[0]) & set(pos)) >= 2]
    if ov:
        cls = {'src1': 0, 'src2': 0, 'between': 0, 'other': 0}
        for t, _, d in ov:
            s1, s2 = sorted(speaking_at(windows, t) & set(pos), key=lambda k: pos[k])[:2]
            e1, e2 = abs(wrap180(d - pos[s1])), abs(wrap180(d - pos[s2]))
            lo, hi = pos[s1], pos[s2]
            if e1 <= args.match_deg:
                cls['src1'] += 1
            elif e2 <= args.match_deg:
                cls['src2'] += 1
            elif lo < d < hi:
                cls['between'] += 1
            else:
                cls['other'] += 1
        for k, v in cls.items():
            res[f'overlap_doa_{k}_pct'] = pct(v, len(ov))

    # --- per onset
    for who, a, b in windows:
        after = [r for r in rows if r['t'] >= a]
        lag = next((r['t'] - a for r in after if r['label'] == who), None)
        ont = next((r['t'] - a for r in after if r['label'] == who and r['on']), None)
        srch = next((r['t'] - a for r in after if r['search'] and r['t'] < b + 1.0), None)
        doa_lat = None
        if who in pos:
            doa_lat = next((t - a for t, sp, d in cues if t >= a and sp and d is not None
                            and abs(wrap180(d - pos[who])) <= args.match_deg), None)
        onsets.append({'run': res['run'], 'config': res['config'], 'scenario': scenario, 'trial': res['trial'],
                       'speaker': who, 'onset_epoch': round(a, 3), 'window_s': round(b - a, 2),
                       'gaze_lag_s': round(lag, 3) if lag is not None else None,
                       'on_target_s': round(ont, 3) if ont is not None else None,
                       'search_start_s': round(srch, 3) if srch is not None else None,
                       'doa_latency_s': round(doa_lat, 3) if doa_lat is not None else None})
    lags = [o['gaze_lag_s'] for o in onsets]
    res['n_onsets'] = len(onsets)
    res['gaze_lag_s'] = mean(lags)
    res['lag_miss'] = sum(1 for x in lags if x is None)
    res['on_target_s'] = mean(o['on_target_s'] for o in onsets)
    res['search_start_s'] = mean(o['search_start_s'] for o in onsets)
    res['doa_latency_median_s'] = percentile([o['doa_latency_s'] for o in onsets], 0.5)
    res['doa_latency_p95_s'] = percentile([o['doa_latency_s'] for o in onsets], 0.95)

    # --- resources (after the first --skip seconds) and stability
    rs = [r for r in read_csv(os.path.join(run, 'resources.csv')) if (fnum(r.get('t_sec')) or 0) >= args.skip]
    for node in ('gaze', 'doa', 'mic', 'cam', 'op3', 'brone'):
        res[f'{node}_cpu_pct'] = mean(fnum(r.get(f'{node}_cpu_pct')) for r in rs)
        res[f'{node}_rss_mb'] = mean(fnum(r.get(f'{node}_rss_mb')) for r in rs)
    res['sys_cpu_pct'] = mean(fnum(r.get('sys_cpu_pct')) for r in rs)
    s = slope([fnum(r.get('t_sec')) for r in rs], [fnum(r.get('brone_rss_mb')) for r in rs])
    res['ram_slope_mb_per_10min'] = round(s * 600, 2) if s is not None else None
    logs = read_csv(os.path.join(run, 'csv', 'rosout.csv'))
    res['rosout_errors'] = sum(1 for l in logs if l.get('level') in ('ERROR', 'FATAL')
                               and (t0 is None or (fnum(l.get('bag_epoch_sec')) or 0) >= t0))
    res['timeline'] = os.path.relpath(timeline, REPO) if timeline else None
    res['positions'] = ' '.join(f'{k}={v:g}' for k, v in pos.items()) or None
    return res, onsets


# ---------------------------------------------------------------- output
def merge_write(path, rows):
    """Rows of runs analysed now replace their old rows; other runs are kept."""
    now = {x['run'] for x in rows}
    old = [r for r in read_csv(path) if r.get('run') not in now]
    allrows = old + rows
    cols = []
    for r in allrows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in allrows:
            w.writerow({k: ('' if r.get(k) is None else r.get(k)) for k in cols})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+', help='run folders (data/runs/<RUN>)')
    ap.add_argument('--out', default=os.path.join(REPO, 'data', 'reports'))
    ap.add_argument('--timeline', help='timeline CSV with pos lines (default: per run)')
    ap.add_argument('--match-deg', type=float, default=15.0,
                    help='max angle between a person/DoA and a speaker position (default 15)')
    ap.add_argument('--skip', type=float, default=5.0, help='warm-up seconds dropped from resources.csv')
    args = ap.parse_args()

    summary, onsets = [], []
    for run in args.runs:
        if not os.path.isdir(run):
            continue
        if not os.path.isfile(os.path.join(run, 'csv', 'gaze_metrics.csv')) and \
                not os.path.isfile(os.path.join(run, 'csv', 'audio_cue.csv')):
            print(f'skip {run}: no csv/ (run bag_to_csv.py first)', file=sys.stderr)
            continue
        res, ons = analyse_run(run, args)
        summary.append(res)
        onsets += ons
        flag = '' if res['positions'] else '  (no pos lines: speaker metrics empty)'
        print(f"{res['run']}: {res['config']} {res['scenario']} t{res['trial']}  "
              f"ToT {res['tot_pct']}%  acc {res['target_acc_pct']}%  lag {res['gaze_lag_s']} s "
              f"(miss {res['lag_miss']}/{res['n_onsets']})  spurious {res['spurious_per_min']}/min  "
              f"{res['decisions_per_s']} dec/s{flag}"
              + ('  [target = top score]' if res['target_source'] == 'top_score' else ''))
    if not summary:
        sys.exit('no analysable runs')
    os.makedirs(args.out, exist_ok=True)
    merge_write(os.path.join(args.out, 'runs_summary.csv'), summary)
    merge_write(os.path.join(args.out, 'onsets.csv'), onsets)
    print(f'\n{len(summary)} run(s) -> {args.out}/runs_summary.csv, onsets.csv')


if __name__ == '__main__':
    main()
