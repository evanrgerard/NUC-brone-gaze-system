#!/usr/bin/env bash
# Matikan base system NUC13 yang dinyalakan start_base_nuc13.sh.
set -uo pipefail
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
PIDFILE="$REPO_DIR/data/auto_logs/base_nuc13.pid"
say() { echo "[$(date +%H:%M:%S)] $*"; }

if [[ ! -f "$PIDFILE" ]]; then
  say "Tidak ada $PIDFILE -- coba pkill langsung berdasarkan nama proses."
  sudo -n pkill -INT -f op3_manager 2>/dev/null
  pkill -INT -f filter_tilt.py 2>/dev/null
  pkill -INT -f state_machine_node 2>/dev/null
  pkill -INT -f usb_cam_node_exe 2>/dev/null
  exit 0
fi
# shellcheck source=/dev/null
source "$PIDFILE"

for p in "$CAM" "$STATE" "$FILTER"; do
  [[ -n "${p:-}" ]] && kill -INT -- "-$p" 2>/dev/null
done
sleep 2
for p in "$CAM" "$STATE" "$FILTER"; do
  [[ -n "${p:-}" ]] && kill -KILL -- "-$p" 2>/dev/null
done

if [[ -n "${OP3:-}" ]]; then
  kill -INT "$OP3" 2>/dev/null
  for _ in $(seq 1 30); do kill -0 "$OP3" 2>/dev/null || break; sleep 0.5; done
  if pgrep -f op3_manager >/dev/null; then
    sudo -n pkill -INT -f op3_manager 2>/dev/null; sleep 3
    sudo -n pkill -KILL -f op3_manager 2>/dev/null
  fi
fi
[[ -n "${SUDO_KEEP:-}" ]] && kill "$SUDO_KEEP" 2>/dev/null

rm -f "$PIDFILE"
if pgrep -f "op3_manager|filter_tilt.py|state_machine_node|usb_cam_node_exe" >/dev/null; then
  say "WARNING: masih ada proses tersisa:"
  pgrep -fa "op3_manager|filter_tilt.py|state_machine_node|usb_cam_node_exe"
else
  say "Base system NUC13 sudah berhenti bersih."
fi
