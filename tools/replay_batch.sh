#!/usr/bin/env bash
# Replay one recorded scenario into every condition, unattended (no tmux, no people).
#
#   replay_batch.sh <source_dir> [--trials N] [--conds "V AV-NS AV"] [--rate 1.0]
#   e.g. replay_batch.sh data/sources/S2_take1 --trials 5
#
# <source_dir> comes from brone_source.sh (camera + raw mic + joint states).
# For every trial and condition it starts, in the background:
#   resource_monitor  ->  [gcc_phat_node (AV/AV-NS)]  ->  brone_gaze_node  ->  ros2 bag record
# then sends the trigger, plays the source bag once (real time), stops everything
# with SIGINT, converts the bag to CSV and maps the source events onto the run.
# The condition order rotates every trial (V,AV-NS,AV / AV-NS,AV,V / ...).
#
# Output, one folder per run (same layout as brone_session.sh):
#   data/runs/<YYYYMMDD>_<COND>_R<source>_t<N>/  info.txt events.csv resources.csv bag/ csv/ logs/
#
# What replay can and cannot measure: the camera is on the head, so the recorded
# images do NOT follow the head the gaze node commands. Valid: compute cost, FPS,
# latency, DoA/VAD, who the FIS picks, when audio search fires and where
# command_pan goes. Not valid: is_on_target / error_px / ToT and actual_pan
# (the replayed head never moves).
#
# Must run on the NUC with op3_manager, usb_cam and real_mic_array_node STOPPED:
# the replay provides /image_raw, /audio/mic_array_raw and the joint states.
set -euo pipefail

SRC_DIR="${1:?usage: $0 <source_dir> [--trials N] [--conds \"V AV-NS AV\"] [--rate R]}"
shift
TRIALS=3
CONDS="V AV-NS AV"
RATE=1.0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --trials) TRIALS="${2:?}"; shift 2 ;;
    --conds)  CONDS="${2:?}"; shift 2 ;;
    --rate)   RATE="${2:?}"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
RUNS_DIR="${RUNS_DIR:-$REPO_DIR/data/runs}"
SRC_DIR="$(cd "$SRC_DIR" && pwd)"
SRC_NAME="$(basename "$SRC_DIR")"
PARAMS="$HOME_DIR/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml"
GAZE_PY="$HOME_DIR/brone/03_gaze/gaze_ws/src/brone_gaze/scripts/brone_gaze_node.py"
TOPICS="/experiment/gaze_metrics /robotis/present_joint_states /audio/cue /rosout"

[[ -f "$SRC_DIR/bag/metadata.yaml" ]] || { echo "no bag in $SRC_DIR/bag" >&2; exit 2; }
for c in $CONDS; do
  [[ "$c" == V || "$c" == AV || "$c" == AV-NS ]] || { echo "bad condition: $c" >&2; exit 2; }
done
for p in op3_manager usb_cam_node_exe real_mic_array_node brone_gaze_node gcc_phat_node; do
  if pgrep -f "$p" >/dev/null; then
    echo "'$p' is running. Stop it first: the replay must be the only source of these topics." >&2
    exit 3
  fi
done

export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
set +u
source /opt/ros/jazzy/setup.bash
source "$HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash"
source "$HOME_DIR/brone/03_gaze/gaze_ws/install/local_setup.bash"
source "$HOME_DIR/brone/01_bos/bos_ws/install/local_setup.bash"
set -u

# source joint_states.csv is needed to map the source events onto each run
if [[ ! -f "$SRC_DIR/csv/joint_states.csv" ]]; then
  echo "Indexing source bag (once) ..."
  python3 "$TOOLS_DIR/bag_to_csv.py" "$SRC_DIR" > "$SRC_DIR/bag_to_csv.log" 2>&1
fi

PIDS=()
# Background jobs of a non-interactive shell start with SIGINT *ignored*, and
# Python/bash keep it ignored, so a node would never see Ctrl+C. The tiny python
# exec wrapper restores the default SIGINT before exec'ing the real command.
RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
start() {  # VAR  logfile  command...   -> runs in its own process group, pid in $VAR
  local var="$1" log="$2"; shift 2
  setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 &
  PIDS+=($!)
  printf -v "$var" '%s' "$!"
}
stop() {  # pid: SIGINT the group, wait up to 20 s, then SIGKILL
  local pid="$1" i
  kill -INT -- "-$pid" 2>/dev/null || true
  for i in $(seq 1 40); do
    kill -0 "$pid" 2>/dev/null || { wait "$pid" 2>/dev/null || true; return 0; }
    sleep 0.5
  done
  echo "  (pid $pid did not stop on SIGINT, killing)"
  kill -KILL -- "-$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
cleanup() { for p in "${PIDS[@]:-}"; do [[ -n "$p" ]] && kill -INT -- "-$p" 2>/dev/null || true; done; }
trap 'echo; echo "Interrupted, stopping nodes ..."; cleanup; exit 130' INT TERM

wait_for() {  # file  pattern  timeout_sec
  local i
  for i in $(seq 1 $(( $3 * 2 ))); do
    grep -q "$2" "$1" 2>/dev/null && return 0
    sleep 0.5
  done
  return 1
}

run_one() {  # cond trial
  local cond="$1" trial="$2" mode audio=0
  case "$cond" in V) mode=off ;; AV) mode=fusion_search; audio=1 ;; AV-NS) mode=fusion; audio=1 ;; esac
  local run="$(date +%Y%m%d)_${cond}_R${SRC_NAME}_t${trial}"
  local dir="$RUNS_DIR/$run"
  if [[ -e "$dir/bag" ]]; then echo "skip $run (already recorded)"; return 0; fi
  mkdir -p "$dir/logs"
  local gaze_args=(--ros-args -p "audio_mode:='$mode'")  # quoted: bare 'off' is parsed as bool False
  [[ "$audio" == 1 ]] && gaze_args+=(-p mic_mount:=body)
  {
    echo "run: $run"
    echo "created: $(date -Iseconds)"
    echo "host: $(hostname)"
    echo "mode: REPLAY of $SRC_NAME at rate $RATE"
    echo "source_dir: $SRC_DIR"
    echo "condition: $cond  audio_mode: $mode  trial: $trial"
    echo "gaze_args: ${gaze_args[*]}"
    echo "topics: $TOPICS"
    echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
    echo "gaze_node: $GAZE_PY md5=$( [[ -f "$GAZE_PY" ]] && md5sum < "$GAZE_PY" | cut -c1-32 || echo missing)"
  } > "$dir/info.txt"
  [[ -f "$PARAMS" ]] && cp "$PARAMS" "$dir/real_audio_params.yaml"
  echo "epoch_sec,event" > "$dir/events.csv"

  echo "=== $run"
  PIDS=()
  local res doa="" gaze rec
  start res "$dir/logs/res.log" python3 "$TOOLS_DIR/resource_monitor.py" record --out "$dir/resources.csv"
  if [[ "$audio" == 1 ]]; then
    start doa "$dir/logs/doa.log" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$PARAMS"
  fi
  start gaze "$dir/logs/gaze.log" ros2 run brone_core brone_gaze_node.py "${gaze_args[@]}"
  if ! wait_for "$dir/logs/gaze.log" "audio_mode=" 120; then
    echo "  gaze node did not start (see $dir/logs/gaze.log); skipping run"
    cleanup; sleep 3; return 1
  fi
  sleep 3
  start rec "$dir/logs/rec.log" ros2 bag record -o "$dir/bag" $TOPICS
  sleep 3
  echo "$(date +%s.%N),trigger" >> "$dir/events.csv"
  ros2 topic pub -t 3 -r 2 /experiment/trigger std_msgs/msg/Bool "{data: true}" > "$dir/logs/trigger.log" 2>&1
  echo "$(date +%s.%N),play_start" >> "$dir/events.csv"
  echo "  playing $SRC_NAME ..."
  ros2 bag play "$SRC_DIR/bag" --rate "$RATE" > "$dir/logs/play.log" 2>&1
  echo "$(date +%s.%N),play_end" >> "$dir/events.csv"
  sleep 1
  stop "$rec"; stop "$res"; stop "$gaze"
  [[ -n "$doa" ]] && stop "$doa"
  PIDS=()

  python3 "$TOOLS_DIR/bag_to_csv.py" "$dir" > "$dir/logs/bag_to_csv.log" 2>&1 \
    && python3 "$TOOLS_DIR/map_events.py" "$SRC_DIR" "$dir" >> "$dir/logs/bag_to_csv.log" 2>&1 \
    || echo "  CSV conversion had a problem, see $dir/logs/bag_to_csv.log"
  grep -E "gaze_metrics frames|mean FPS" "$dir/logs/bag_to_csv.log" | sed 's/^/  /' || true
  # "no data yet" faults before the replay starts are expected; a stream that
  # STOPS mid-replay or all-zero audio is not.
  local fails
  fails=$(cat "$dir/logs/gaze.log" "$dir/logs/doa.log" 2>/dev/null | grep -c "berhenti\|NOL semua" || true)
  [[ "$fails" -gt 0 ]] && echo "  WARNING: $fails stalled/zero-stream lines in logs/ -- check before using this run"
  sleep 5   # let the CPU settle before the next run
}

read -r -a CLIST <<< "$CONDS"
N=${#CLIST[@]}
echo "Replaying $SRC_NAME: $TRIALS trial(s) x [$CONDS] at rate $RATE -> $RUNS_DIR"
for t in $(seq 1 "$TRIALS"); do
  for k in $(seq 0 $(( N - 1 ))); do
    run_one "${CLIST[$(( (k + t - 1) % N ))]}" "$t" || true
  done
done
echo "Done. Runs are in $RUNS_DIR/*_R${SRC_NAME}_t*"
