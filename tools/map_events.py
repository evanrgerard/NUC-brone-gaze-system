#!/usr/bin/env python3
"""Copy a source recording's events onto the clock of one replay run.

    python3 map_events.py <source_dir> <run_dir>

The replay plays the source bag, so the first /robotis/present_joint_states
message recorded in the run is the first one of the source. That pair gives
the offset between the two clocks:
    offset = run_first_joint_epoch - source_first_joint_epoch
Every row of <source_dir>/events.csv is written to <run_dir>/events.csv with
epoch_sec + offset and the event text prefixed "src:", next to the run's own
rows (trigger, play_start). Needs csv/joint_states.csv in both folders
(bag_to_csv.py makes them). Prints the offset and the number of events.
"""
import csv
import os
import sys


def first_epoch(folder):
    path = os.path.join(folder, 'csv', 'joint_states.csv')
    with open(path) as f:
        for row in csv.DictReader(f):
            return float(row['bag_epoch_sec'])
    raise SystemExit(f'{path} has no rows')


def read_events(path):
    if not os.path.isfile(path):
        return []
    with open(path) as f:
        return [(float(r['epoch_sec']), r['event']) for r in csv.DictReader(f)]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, run = (os.path.expanduser(a) for a in sys.argv[1:])
    offset = first_epoch(run) - first_epoch(src)
    own = [e for e in read_events(os.path.join(run, 'events.csv')) if not e[1].startswith('src:')]
    mapped = [(t + offset, f'src:{name}') for t, name in read_events(os.path.join(src, 'events.csv'))]
    rows = sorted(own + mapped)
    with open(os.path.join(run, 'events.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['epoch_sec', 'event'])
        w.writerows((f'{t:.4f}', name) for t, name in rows)
    print(f'offset {offset:+.3f} s, {len(mapped)} source events mapped into {run}/events.csv')


if __name__ == '__main__':
    main()
