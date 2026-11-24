#!/usr/bin/env bash
# Log what happens during a run, one line per event, with wall-clock time.
#
#   mark_events.sh <events.csv>
#
# Type a short description and press Enter the moment it happens, e.g.
#   A bicara        B bicara        A+B bersamaan        C masuk dari kanan
# An empty line logs "mark". Ctrl+D or Ctrl+C to stop.
# Rows are "epoch_sec,event"; bag_to_csv.py writes the same epoch_sec column
# (bag_epoch_sec) into every CSV, so events line up with the recorded data.
set -u
OUT="${1:?usage: $0 <events.csv>}"
mkdir -p "$(dirname "$OUT")"
[[ -s "$OUT" ]] || echo "epoch_sec,event" > "$OUT"
echo "Logging events to $OUT"
echo "Ketik kejadian lalu Enter tepat saat terjadi (Enter kosong = 'mark'). Ctrl+D untuk berhenti."
while IFS= read -r -p "event> " line; do
  now="$(date +%s.%N)"
  line="${line//,/;}"          # keep the CSV two columns
  echo "$now,${line:-mark}" >> "$OUT"
  echo "  dicatat: ${line:-mark}"
done
