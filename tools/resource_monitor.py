#!/usr/bin/env python3
"""Log CPU and RAM use of the BRONE ROS nodes during one evaluation run.

Record (start it after all nodes are up, stop with Ctrl+C at the end of the run):
    python3 resource_monitor.py record --out ~/runs/<RUN>_resources.csv

Summarise one or more runs (mean, std, p95 per column):
    python3 resource_monitor.py summary ~/runs/*_V_*_resources.csv
    python3 resource_monitor.py summary ~/runs/<RUN>_resources.csv \
        --gaze ~/runs/<RUN>/csv/gaze_metrics.csv

Only reads /proc, so it needs no extra Python packages and no root.
CPU % is per core, as in `top` (100 % = one core fully busy; the i7-1260P has
16 threads, so the ceiling is 1600 %). RAM is resident memory (RSS) in MB.

Columns per group (gaze, mic, doa, cam, state, op3, rec, pipewire):
    <group>_cpu_pct, <group>_rss_mb, <group>_n (matched processes)
Totals:
    brone_cpu_pct / brone_rss_mb   gaze+mic+doa+cam+state+op3 (the system under test;
                                   rec = rosbag recorder and pipewire are logged
                                   separately and NOT included)
    sys_cpu_pct                    whole machine, per core (same scale)
    sys_mem_used_mb                MemTotal - MemAvailable
"""
import argparse
import csv
import math
import os
import signal
import sys
import time

CLK_TCK = os.sysconf('SC_CLK_TCK')
NCPU = os.cpu_count() or 1

# (group, substrings: any match in the joined cmdline). First match wins.
GROUPS = [
    ('rec', ('bag record',)),
    ('gaze', ('brone_gaze_node',)),
    ('mic', ('real_mic_array_node', 'real_mono_mic_node')),
    ('doa', ('gcc_phat_node',)),
    ('cam', ('usb_cam_node',)),
    ('state', ('state_machine_node',)),
    ('op3', ('op3_manager',)),
    ('pipewire', ('pipewire', 'wireplumber')),
]
BRONE = ('gaze', 'mic', 'doa', 'cam', 'state', 'op3')
SKIP_COMM = {'sudo', 'bash', 'sh', 'tmux', 'tmux: server', 'timeout'}


def classify(argv, comm):
    if not argv or comm in SKIP_COMM:
        return None
    cmd = ' '.join(argv)
    if 'resource_monitor.py' in cmd:
        return None
    is_ros2_cli = any(os.path.basename(a) == 'ros2' for a in argv[:2])
    for group, keys in GROUPS:
        if any(k in cmd for k in keys):
            # `ros2 run X` / `ros2 launch X` wrappers only spawn the real node;
            # count them only for `ros2 bag record`, which records in-process.
            if is_ros2_cli and group != 'rec':
                return None
            return group
    return None


def read_proc(pid):
    """Return (argv, comm, cpu_ticks, rss_kb) or None if the process is gone."""
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            argv = [a.decode(errors='replace') for a in f.read().split(b'\0') if a]
        with open(f'/proc/{pid}/stat') as f:
            stat = f.read()
        comm = stat[stat.index('(') + 1:stat.rindex(')')]
        fields = stat[stat.rindex(')') + 2:].split()
        ticks = int(fields[11]) + int(fields[12])  # utime + stime
        rss_kb = 0
        with open(f'/proc/{pid}/status') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    rss_kb = int(line.split()[1])
                    break
        return argv, comm, ticks, rss_kb
    except (FileNotFoundError, ProcessLookupError, PermissionError, ValueError, IndexError):
        return None


def read_sys_cpu():
    with open('/proc/stat') as f:
        vals = [int(v) for v in f.readline().split()[1:]]
    idle = vals[3] + vals[4]  # idle + iowait
    return sum(vals), idle


def read_mem_used_mb():
    info = {}
    with open('/proc/meminfo') as f:
        for line in f:
            k, v = line.split(':', 1)
            info[k] = int(v.split()[0])
    return (info['MemTotal'] - info['MemAvailable']) / 1024.0


def record(out, interval):
    names = [g for g, _ in GROUPS]
    header = ['t_sec', 'brone_cpu_pct', 'brone_rss_mb', 'sys_cpu_pct', 'sys_mem_used_mb']
    for g in names:
        header += [f'{g}_cpu_pct', f'{g}_rss_mb', f'{g}_n']

    stop = {'flag': False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))

    prev_ticks = {}
    prev_sys = read_sys_cpu()
    t0 = prev_t = time.monotonic()
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        # prime per-process tick counters so the first row has a real delta
        for pid in filter(str.isdigit, os.listdir('/proc')):
            p = read_proc(pid)
            if p:
                prev_ticks[pid] = p[2]
        print(f'recording to {out} every {interval:g}s; Ctrl+C to stop', flush=True)
        n_rows = 0
        while not stop['flag']:
            time.sleep(interval)
            now = time.monotonic()
            dt = now - prev_t
            prev_t = now
            cpu = dict.fromkeys(names, 0.0)
            rss = dict.fromkeys(names, 0.0)
            cnt = dict.fromkeys(names, 0)
            ticks_now = {}
            for pid in filter(str.isdigit, os.listdir('/proc')):
                p = read_proc(pid)
                if not p:
                    continue
                argv, comm, ticks, rss_kb = p
                ticks_now[pid] = ticks
                g = classify(argv, comm)
                if g is None:
                    continue
                d = ticks - prev_ticks.get(pid, ticks)
                cpu[g] += 100.0 * d / CLK_TCK / dt
                rss[g] += rss_kb / 1024.0
                cnt[g] += 1
            prev_ticks = ticks_now
            tot, idle = read_sys_cpu()
            dtot, didle = tot - prev_sys[0], idle - prev_sys[1]
            prev_sys = (tot, idle)
            sys_cpu = 100.0 * NCPU * (dtot - didle) / dtot if dtot else 0.0
            row = [round(now - t0, 2),
                   round(sum(cpu[g] for g in BRONE), 1),
                   round(sum(rss[g] for g in BRONE), 1),
                   round(sys_cpu, 1), round(read_mem_used_mb(), 1)]
            for g in names:
                row += [round(cpu[g], 1), round(rss[g], 1), cnt[g]]
            w.writerow(row)
            f.flush()
            n_rows += 1
            if n_rows % 10 == 0:
                active = ' '.join(f'{g}={cpu[g]:.0f}%' for g in BRONE if cnt[g])
                print(f'  t={now - t0:6.0f}s  brone {row[1]:6.1f}% {row[2]:7.1f}MB | {active}',
                      flush=True)
    print(f'stopped: {n_rows} samples in {out}')


def stats(vals):
    vals = sorted(v for v in vals if v is not None and not math.isnan(v))
    if not vals:
        return None
    n = len(vals)
    mean = sum(vals) / n
    std = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    p95 = vals[min(n - 1, int(round(0.95 * (n - 1))))]
    return n, mean, std, p95


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def summary(paths, gaze_paths, skip_sec):
    cols = {}
    for p in paths:
        with open(p) as f:
            for r in csv.DictReader(f):
                if float(r['t_sec']) < skip_sec:
                    continue
                for k, v in r.items():
                    cols.setdefault(k, []).append(fnum(v))
    print(f'{len(paths)} resource file(s); first {skip_sec:g}s of each skipped')
    print(f'{"column":22s} {"n":>6s} {"mean":>9s} {"std":>9s} {"p95":>9s}')
    order = ['brone_cpu_pct', 'brone_rss_mb', 'sys_cpu_pct', 'sys_mem_used_mb']
    for g, _ in GROUPS:
        order += [f'{g}_cpu_pct', f'{g}_rss_mb']
    for k in order:
        if k not in cols:
            continue
        n_col = cols.get(k.rsplit('_', 2)[0] + '_n')
        if n_col is not None and not any(n_col):
            continue  # group never running in these files
        s = stats(cols[k])
        if s:
            print(f'{k:22s} {s[0]:6d} {s[1]:9.1f} {s[2]:9.1f} {s[3]:9.1f}')

    if gaze_paths:
        lat, thr = [], []
        for p in gaze_paths:
            ts = []
            with open(p) as f:
                for r in csv.DictReader(f):
                    v = fnum(r.get('ai_latency_ms'))
                    if v is not None:
                        lat.append(v)
                    t = fnum(r.get('timestamp_sec'))
                    if t is not None:
                        ts.append(t)
            if len(ts) > 1 and ts[-1] > ts[0]:
                thr.append((len(ts) - 1) / (ts[-1] - ts[0]))
        print('\nfrom gaze_metrics.csv:')
        s = stats(lat)
        if s:
            print(f'{"ai_latency_ms":22s} {s[0]:6d} {s[1]:9.1f} {s[2]:9.1f} {s[3]:9.1f}')
            print(f'{"fps (1/latency)":22s} {"":6s} {1000.0 / s[1]:9.2f}')
        s = stats(thr)
        if s:
            print(f'{"fps (frames/s logged)":22s} {s[0]:6d} {s[1]:9.2f} {s[2]:9.2f}   (per run)')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('record')
    r.add_argument('--out', required=True)
    r.add_argument('--interval', type=float, default=1.0)
    s = sub.add_parser('summary')
    s.add_argument('csv', nargs='+')
    s.add_argument('--gaze', nargs='*', default=[], help='gaze_metrics.csv from bag_to_csv.py')
    s.add_argument('--skip', type=float, default=5.0, help='warm-up seconds to drop (default 5)')
    a = ap.parse_args()
    if a.cmd == 'record':
        record(os.path.expanduser(a.out), a.interval)
    else:
        summary(a.csv, a.gaze, a.skip)


if __name__ == '__main__':
    sys.exit(main())
