#!/usr/bin/env bash
# S1 with ONE person, robot seated (no init), on a fixed CLOCK schedule so the
# person can follow it without a screen. V/AV in ABBA order, 8 runs.
#
#   run_solo_S1.sh <start_epoch> [slot_s=130]
#
# Each slot: run_partA_auto.sh <cond> 75 s (records ~t+15 .. t+90), and the
# person speaks at slot+25..35, +45..55, +65..75 s (wall clock). Those windows
# are appended to the run's events.csv as "A mulai"/"A selesai" (epoch), so
# analysis lines them up with the bag. Measures: compute with a person present,
# face detection, VAD on speech vs silence. Head does not move (no init).
set -uo pipefail
T0="${1:?start epoch}"; SLOT="${2:-130}"
ORDER=(V AV AV V V AV AV V)
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
say() { echo "[$(date +%H:%M:%S)] $*"; }
for i in "${!ORDER[@]}"; do
  c="${ORDER[$i]}"; s=$(( T0 + i * SLOT )); now=$(date +%s)
  if (( now > s + 5 )); then say "WARNING: slot $((i+1)) starts $((now - s)) s late"; fi
  (( s > now )) && sleep $(( s - now ))
  say "=== slot $((i+1))/8 cond $c (speech at +25/+45/+65 s)"
  before=$(ls -d "$REPO_DIR"/data/runs/*_"${c}"_S1solo_t* 2>/dev/null | sort -V | tail -1)
  "$TOOLS_DIR/run_partA_auto.sh" S1solo "$c" 75 S1solo
  dir=$(ls -d "$REPO_DIR"/data/runs/*_"${c}"_S1solo_t* 2>/dev/null | sort -V | tail -1)
  if [[ -n "$dir" && "$dir" != "$before" ]]; then
    for k in 25 45 65; do
      echo "$(( s + k )).0,A mulai" >> "$dir/events.csv"
      echo "$(( s + k + 10 )).0,A selesai" >> "$dir/events.csv"
    done
    echo "slot_start=$s order_index=$i" >> "$dir/info.txt"
  else
    say "WARNING: no new run folder for slot $((i+1))"
  fi
done
say "SOLO_DONE"
