#!/usr/bin/env bash
# Matikan mic+DoA yang dinyalakan start_audio_only_nuc13.sh.
set -uo pipefail
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
PIDFILE="$REPO_DIR/data/auto_logs/audio_only_nuc13.pid"
say() { echo "[$(date +%H:%M:%S)] $*"; }

if [[ ! -f "$PIDFILE" ]]; then
  say "Tidak ada $PIDFILE -- pkill langsung."
  pkill -INT -f real_mic_array_node 2>/dev/null
  pkill -INT -f gcc_phat_node 2>/dev/null
  exit 0
fi
# shellcheck source=/dev/null
source "$PIDFILE"
for p in "$MIC" "$DOA"; do
  [[ -n "${p:-}" ]] && kill -INT -- "-$p" 2>/dev/null
done
sleep 2
for p in "$MIC" "$DOA"; do
  [[ -n "${p:-}" ]] && kill -KILL -- "-$p" 2>/dev/null
done
rm -f "$PIDFILE"
say "Audio-only base sudah berhenti."
