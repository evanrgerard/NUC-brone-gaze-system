#!/usr/bin/env python3
"""
Regenerate csv/decisions.jsonl from csv/gaze_metrics.csv without ROS 2.

Usage:
    python3 tools/csv_to_decisions.py data/runs/<RUN>
    python3 tools/csv_to_decisions.py data/runs/*/    # semua run sekaligus

Kolom JSON-string (participants, decision, dsb.) di-parse kembali ke objek Python
sehingga decisions.jsonl memiliki struktur nested yang diharapkan explain_run.py.
"""
import csv
import json
import os
import sys


def try_parse(value):
    """Parse JSON string back to object; return original string on failure."""
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not stripped:
        return None
    if stripped in ('True', 'False'):
        return stripped == 'True'
    if stripped == 'None':
        return None
    try:
        return json.loads(stripped)
    except (json.JSONDecodeError, ValueError):
        pass
    # Try numeric
    try:
        return int(stripped)
    except ValueError:
        pass
    try:
        return float(stripped)
    except ValueError:
        pass
    return value


JSON_COLS = {
    'participants', 'decision', 'audio_search_events',
    'switch_event', 'cues',
}


def convert(run_dir):
    csv_path  = os.path.join(run_dir, 'csv', 'gaze_metrics.csv')
    jsonl_path = os.path.join(run_dir, 'csv', 'decisions.jsonl')

    if not os.path.isfile(csv_path):
        print(f'  {os.path.basename(run_dir)}: tidak ada gaze_metrics.csv — lewati')
        return False

    rows = []
    with open(csv_path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            parsed = {}
            for k, v in row.items():
                if k in JSON_COLS:
                    parsed[k] = try_parse(v)
                else:
                    parsed[k] = try_parse(v)
            rows.append(parsed)

    with open(jsonl_path, 'w', encoding='utf-8') as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')

    print(f'  {os.path.basename(run_dir)}: {len(rows)} frame → decisions.jsonl')
    return True


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: csv_to_decisions.py <run_dir> [run_dir ...]')
        sys.exit(1)

    ok = fail = 0
    for path in sys.argv[1:]:
        path = path.rstrip('/')
        if os.path.isdir(path):
            if convert(path):
                ok += 1
            else:
                fail += 1
        else:
            print(f'  {path}: bukan direktori — lewati')
            fail += 1

    print(f'\nSelesai: {ok} berhasil, {fail} tidak ada gaze_metrics.csv')
