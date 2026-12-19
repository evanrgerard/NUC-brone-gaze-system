#!/usr/bin/env bash
# Nyalakan HANYA mic + DoA (real_mic_array_node + gcc_phat_node) di NUC13 --
# TIDAK butuh op3_manager/gaze/robot sama sekali. Dipakai untuk SA3 (kalibrasi
# DoA, lewat calibrate_doa.py) -- menurut TEST_SCENARIOS.md cuma butuh
# /audio/cue, bukan robot bergerak. (SA2/SA4 sudah menyalakan mic+DoA sendiri
# lewat audio_test_nuc13.sh; SA11 dihentikan 18 Des 2026.)
#
#   start_audio_only_nuc13.sh
#
# PID disimpan di data/auto_logs/audio_only_nuc13.pid; matikan dengan
# stop_audio_only_nuc13.sh. Setelah ini jalan, pakai scenario_player.py --sink
# untuk memutar klip (lihat data/scenarios/noise/, data/scenarios/voices/),
# ros2 bag record /audio/cue untuk merekam, atau calibrate_doa.py untuk SA3.
set -euo pipefail
HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
GAZE_WS="$HOME_DIR/brone/03_gaze/gaze_ws"
PARAMS="$GAZE_WS/src/audio_gaze/config/real_audio_params.yaml"
BASE_LOGS="$REPO_DIR/data/auto_logs/audio_only_nuc13_nodes"
PIDFILE="$REPO_DIR/data/auto_logs/audio_only_nuc13.pid"
mkdir -p "$BASE_LOGS"

say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { say "STOP: $*"; exit 1; }

if [[ -f "$PIDFILE" ]]; then die "audio-only base sudah jalan (lihat $PIDFILE). Pakai stop_audio_only_nuc13.sh dulu."; fi
for p in real_mic_array_node gcc_phat_node; do
  if pgrep -f "$p" >/dev/null; then die "'$p' sudah jalan di luar script ini."; fi
done
[[ -f "$PARAMS" ]] || die "params tidak ada: $PARAMS"

export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
set +u
source /opt/ros/jazzy/setup.bash
source "$GAZE_WS/install/setup.bash"
set -u

RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
start() { local var="$1" log="$2"; shift 2; setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 & printf -v "$var" '%s' "$!"; }
wait_topic() { local end=$(( SECONDS + $2 )); while (( SECONDS < end )); do timeout 5 ros2 topic echo --once --no-arr "$1" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }

say "Starting real_mic_array_node ..."
start MIC "$BASE_LOGS/mic.log" ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$PARAMS"
wait_topic /audio/mic_array_raw 45 || die "no /audio/mic_array_raw (see $BASE_LOGS/mic.log)"
say "  mic up (pid $MIC)"

say "Starting gcc_phat_node ..."
start DOA "$BASE_LOGS/doa.log" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$PARAMS"
wait_topic /audio/cue 20 || die "no /audio/cue (see $BASE_LOGS/doa.log)"
say "  doa up (pid $DOA)"

echo "MIC=$MIC" > "$PIDFILE"
echo "DOA=$DOA" >> "$PIDFILE"
say "Audio-only base siap (mic+DoA, TANPA robot). PID di $PIDFILE."
say "Selesai? jalankan: ./tools/stop_audio_only_nuc13.sh"
