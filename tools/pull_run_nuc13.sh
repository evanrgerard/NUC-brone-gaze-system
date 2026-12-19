#!/usr/bin/env bash
# Tarik satu atau lebih folder data/runs/<NAMA> dari NUC13 ke laptop lewat
# rsync, tanpa perlu git commit/push di sisi NUC (data/ di clone NUC13
# dikecualikan lewat sparse-checkout/.gitignore -- lihat memory
# nuc-sync-workflow). Dijalankan dari laptop.
#
#   pull_run_nuc13.sh <nama_run> [nama_run ...]
#   e.g. pull_run_nuc13.sh 20261219_AV_SA5_t11 20261219_AV_SA5_t12
set -euo pipefail
HOST="brone@brone-NUC13ANHi7.local"
REMOTE_BASE="~/brone/03_gaze/brone_gaze_tools/data/runs"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"

if [[ $# -lt 1 ]]; then
  echo "usage: $(basename "$0") <nama_run> [nama_run ...]" >&2
  exit 2
fi

for RUN in "$@"; do
  echo "[$(date +%H:%M:%S)] menarik $RUN ..."
  rsync -avz "$HOST:$REMOTE_BASE/$RUN/" "$REPO_DIR/data/runs/$RUN/"
done
echo "[$(date +%H:%M:%S)] selesai."
