#!/usr/bin/env bash
# Scheduled DoA calibration (SA3) without anyone at the keyboard.
#
#   run_doa_calib.sh <start_epoch> [move_s=15] [rec_s=12]
#
# Round A: raw_channel_indices [0, 3, 2, 1] (mirror fix), yaw offset 0 -> 7 angles.
# Round B: yaw offset = value suggested by round A -> 7 angles again (verification).
# Per angle: <move_s> s to walk to the next mark (1 beep), then <rec_s> s of speech
# recorded (2 beeps at the start, 3 at the end). calibrate_doa.py is fed its
# Enter key on that schedule. Robot / op3 are NOT needed; only mic + DoA run.
#
# Writes data/calibration/doa_calib_<ts>_{A_mirrorfix,B_after}.csv, a console log
# data/calibration/<date>_calib.log and appends to calibration_notes.txt.
# The YAML is backed up first (real_audio_params.yaml.pre_calib_<ts>).
set -uo pipefail
START="${1:?start epoch}"; MOVE="${2:-15}"; REC="${3:-12}"
ANGLES=(-90 -60 -30 0 30 60 90)
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
CAL="$REPO_DIR/data/calibration"; mkdir -p "$CAL"
YAML="$HOME/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml"
TS="$(date +%Y%m%d_%H%M%S)"
export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-30}" RMW_IMPLEMENTATION="${RMW_IMPLEMENTATION:-rmw_fastrtps_cpp}"
export FASTRTPS_DEFAULT_PROFILES_FILE="${FASTRTPS_DEFAULT_PROFILES_FILE:-$HOME/fastrtps_profile.xml}"
export ROS_TYPE_DESCRIPTION_ENABLED=0 ROS_AUTOMATIC_DISCOVERY_RANGE="${ROS_AUTOMATIC_DISCOVERY_RANGE:-SUBNET}"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
set +u; source /opt/ros/jazzy/setup.bash; source "$HOME/brone/03_gaze/gaze_ws/install/setup.bash"; set -u

say() { echo "[$(date +%H:%M:%S)] $*"; }
beep() {  # n short beeps on the default sink (best effort, never fatal)
  python3 - "$1" <<'EOF' 2>/dev/null || true
import sys, numpy as np, subprocess, tempfile, wave
n = int(sys.argv[1]); sr = 48000
t = np.arange(int(0.12 * sr)) / sr
tone = (0.4 * np.sin(2 * np.pi * 1000 * t) * 32767).astype('<i2')
gap = np.zeros(int(0.12 * sr), dtype='<i2')
x = np.concatenate([np.concatenate([tone, gap]) for _ in range(n)])
f = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
w = wave.open(f.name, 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.tobytes()); w.close()
subprocess.run(['pw-play', f.name], timeout=5)
EOF
}
set_yaml() {  # channels yaw
  sed -i "s/^\(\s*raw_channel_indices:\s*\).*/\1$1/" "$YAML"
  sed -i "s/^\(\s*mic_array_yaw_offset_deg:\s*\)[-0-9.]*/\1$2/" "$YAML"
  say "YAML: $(grep -E 'raw_channel_indices:|mic_array_yaw_offset_deg:' "$YAML" | sed 's/#.*//' | xargs)"
}
RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
MIC=""; DOA=""
start_audio() {
  setsid python3 -c "$RESET_INT" ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$YAML" > "$CAL/${TS}_mic.log" 2>&1 & MIC=$!
  for _ in $(seq 1 40); do timeout 5 ros2 topic echo --once --no-arr /audio/mic_array_raw >/dev/null 2>&1 && break; sleep 1; done
  setsid python3 -c "$RESET_INT" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$YAML" > "$CAL/${TS}_doa.log" 2>&1 & DOA=$!
  sleep 6
}
stop_audio() { for p in $DOA $MIC; do kill -INT -- "-$p" 2>/dev/null; done; sleep 3; for p in $DOA $MIC; do kill -KILL -- "-$p" 2>/dev/null; done; DOA=""; MIC=""; }
trap 'stop_audio; exit 130' INT TERM HUP

round() {  # tag current_yaw t0
  local tag="$1" yaw="$2" t0="$3" i
  say "=== round $tag starts at $(date -d @"$t0" +%H:%M:%S)"
  {
    for i in "${!ANGLES[@]}"; do
      local move_at=$(( t0 + i * (MOVE + REC) )); local rec_at=$(( move_at + MOVE ))
      sleep $(( move_at - $(date +%s) > 0 ? move_at - $(date +%s) : 0 ))
      say "PINDAH ke ${ANGLES[$i]} deg" >&2; beep 1
      sleep $(( rec_at - $(date +%s) > 0 ? rec_at - $(date +%s) : 0 ))
      say "BICARA di ${ANGLES[$i]} deg ($REC s)" >&2; beep 2
      echo ""                      # Enter -> calibrate_doa records REC s
      sleep "$REC"; beep 3
    done
    sleep 2
  } | python3 "$TOOLS_DIR/calibrate_doa.py" --angles="$(IFS=,; echo "${ANGLES[*]}")" --secs "$REC" \
        --current-yaw "$yaw" --out-dir "$CAL" --tag "$tag" 2>&1 | tee "$CAL/${TS}_${tag}.out"
}

{
say "DoA calibration $TS  (move ${MOVE}s, record ${REC}s per angle)"
cp "$YAML" "$YAML.pre_calib_$TS"; say "backup: $YAML.pre_calib_$TS"
PER=$(( ${#ANGLES[@]} * (MOVE + REC) ))

set_yaml "[0, 3, 2, 1]" 0.0
start_audio
round A_mirrorfix 0.0 "$START"
stop_audio

FIT=$(grep "best fit" "$CAL/${TS}_A_mirrorfix.out" | tail -1)
NEW=$(grep -o "Set mic_array_yaw_offset_deg: [-+0-9.]*" "$CAL/${TS}_A_mirrorfix.out" | awk '{print $3}' | tr -d '+')
say "round A: ${FIT:-no fit}"
if [[ -z "$NEW" ]]; then
  say "round A did not give a +1 fit (still mirrored or too few angles): restoring backup, round B skipped"
  cp "$YAML.pre_calib_$TS" "$YAML"; RESULT="A: ${FIT:-no fit}; B skipped; YAML restored"
else
  set_yaml "[0, 3, 2, 1]" "$NEW"
  start_audio
  round B_after "$NEW" $(( START + PER + 40 ))
  stop_audio
  FITB=$(grep "best fit" "$CAL/${TS}_B_after.out" | tail -1)
  say "round B: ${FITB:-no fit}"
  RESULT="A: $FIT; applied yaw=$NEW channels=[0,3,2,1]; B: ${FITB:-no fit}"
fi
echo "$(date -Iseconds)  calibration $TS  $RESULT  (1.5 m, speech, move ${MOVE}s rec ${REC}s; backup $YAML.pre_calib_$TS)" >> "$CAL/calibration_notes.txt"
say "CALIB_DONE"
} 2>&1 | tee -a "$CAL/$(date +%Y%m%d)_calib.log"
