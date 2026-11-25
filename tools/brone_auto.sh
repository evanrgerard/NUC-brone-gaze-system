#!/usr/bin/env bash
# ONE command for a whole evaluation of one scenario, no operator needed.
#
#   brone_auto.sh <timeline.csv> [--trials N] [--conds "V AV-NS AV"] [--sink SINK]
#                 [--eyes | --eyes-pan] [--cooldown SEC] [--no-init]
#   e.g. brone_auto.sh data/scenarios/S2.csv --trials 3
#        brone_auto.sh data/scenarios/S2_clips.csv --trials 5 --sink alsa_output.usb-XYZ
#
# It asks for the sudo password ONCE, then by itself:
#   1. pre-flight: timeline ok, nothing already running, disk space, mic not silent
#   2. starts op3_manager, state_machine_node, sends "init" on /brone/command
#      (robot STANDS UP, action page 5; op3_manager drives no servo before
#      that), then usb_cam (+ real_mic_array_node); waits until each one is up.
#      --no-init skips the stand-up (only if you trigger init yourself).
#   3. for every trial, every condition (order rotates per trial):
#        head to pan 0 / tilt 0.02 -> resource_monitor -> [gcc_phat_node]
#        -> brone_gaze_node (-> gaze_mqtt_bridge_node) -> ros2 bag record
#        -> trigger -> scenario_player.py (plays the clips or shows
#        "A: BICARA" prompts, and logs "A mulai"/"A selesai" by itself)
#        -> stop all with SIGINT -> bag_to_csv.py
#   4. stops everything, prints a summary
# Ctrl+C at any time = stop everything (also op3_manager) and exit.
#
# Data: data/runs/<YYYYMMDD>_<COND>_<SCEN>_t<N>/ (same layout as brone_session.sh,
# plus logs/ and the timeline), full console log in data/auto_logs/.
# THE ROBOT MOVES BY ITSELF: make sure it stands safely and nobody is within reach
# of the head before starting.
set -euo pipefail

TIMELINE="${1:?usage: $0 <timeline.csv> [--trials N] [--conds \"V AV-NS AV\"] [--sink SINK] [--eyes|--eyes-pan]}"
shift
TRIALS=3
CONDS="V AV-NS AV"
SINK=""
EYES=0
COOLDOWN=10
DO_INIT=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --trials)   TRIALS="${2:?}"; shift 2 ;;
    --conds)    CONDS="${2:?}"; shift 2 ;;
    --sink)     SINK="${2:?}"; shift 2 ;;
    --eyes)     EYES=1; shift ;;
    --eyes-pan) EYES=pan; shift ;;
    --cooldown) COOLDOWN="${2:?}"; shift 2 ;;
    --no-init)  DO_INIT=0; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
RUNS_DIR="${RUNS_DIR:-$REPO_DIR/data/runs}"
BRIDGE_DIR="$REPO_DIR/active/brone_core/scripts"
TIMELINE="$(cd "$(dirname "$TIMELINE")" && pwd)/$(basename "$TIMELINE")"
SCEN="$(basename "$TIMELINE" .csv)"
PARAMS="$HOME_DIR/robotis_ws/src/audio_gaze/config/real_audio_params.yaml"
GAZE_PY="$HOME_DIR/brone_main_ws/src/brone_core/scripts/brone_gaze_node.py"
TOPICS="/experiment/gaze_metrics /robotis/present_joint_states /audio/cue /rosout"
ROOT_ENV="ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,ROS_AUTOMATIC_DISCOVERY_RANGE,ROS_LOCALHOST_ONLY,CYCLONEDDS_URI"

mkdir -p "$REPO_DIR/data/auto_logs"
LOG="$REPO_DIR/data/auto_logs/$(date +%Y%m%d_%H%M%S)_${SCEN}.log"
exec > >(tee -a "$LOG") 2>&1

say()  { echo "[$(date +%H:%M:%S)] $*"; }
die()  {  # keep the message on screen: inside tmux the window would close at once
  say "STOP: $*"
  if [[ -t 0 ]]; then read -r -p "Tekan Enter untuk menutup." _ || true; fi
  exit 1
}

# ---------------------------------------------------------------- pre-flight
NEED_AUDIO=0
for c in $CONDS; do
  case "$c" in V) ;; AV|AV-NS) NEED_AUDIO=1 ;; *) die "bad condition '$c' (V, AV-NS, AV)" ;; esac
done
say "Scenario $SCEN, $TRIALS trial(s) x [$CONDS], log: $LOG"
PLAN=$(python3 "$TOOLS_DIR/scenario_player.py" "$TIMELINE" --events /dev/null --check) \
  || die "timeline $TIMELINE is not valid"
echo "$PLAN"
if grep -q "audio: yes" <<< "$PLAN" && [[ -z "$SINK" ]]; then
  die "the timeline plays audio clips: add --sink <name> (a loudspeaker pair, NOT the robot speaker). Sinks:
$(pactl list sinks short 2>/dev/null | cut -f2)"
fi
for p in op3_manager usb_cam_node_exe real_mic_array_node brone_gaze_node gcc_phat_node state_machine_node; do
  if pgrep -f "$p" >/dev/null; then die "'$p' is already running. Stop it (or tmux kill-session -t brone) first."; fi
done
avail_gb=$(df -BG --output=avail "$REPO_DIR" | tail -1 | tr -dc '0-9')
if (( avail_gb < 3 )); then die "only ${avail_gb} GB free disk"; fi
if [[ "$NEED_AUDIO" == 1 ]]; then
  rms=$(PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c "import sounddevice as sd, numpy as np; d=sd.rec(16000,16000,4,device='pipewire'); sd.wait(); print(float(np.sqrt((d**2).mean())))" 2>/dev/null || echo 0)
  say "mic RMS: $rms"
  python3 -c "import sys; sys.exit(0 if float('$rms') > 1e-5 else 1)" \
    || die "the mic is silent (RMS 0). Check the XVF3800 USB port / PipeWire (brone-mic-raw4)."
fi

say "sudo password (asked once, needed for op3_manager):"
sudo -v || die "sudo failed"
( while true; do sudo -n -v 2>/dev/null; sleep 50; done ) &
SUDO_KEEP=$!

# node logs go to files: make ROS and Python write each line immediately,
# otherwise the "ready" lines this script waits for can sit in a buffer
export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1

set +u
source /opt/ros/jazzy/setup.bash
source "$HOME_DIR/robotis_ws/install/setup.bash"
source "$HOME_DIR/brone_main_ws/install/setup.bash"
set -u

# ---------------------------------------------------------------- processes
# Background jobs of a non-interactive shell start with SIGINT ignored; the
# python exec wrapper restores it so every node can stop cleanly on SIGINT.
RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
ALL=()
start() {  # VAR logfile command...
  local var="$1" log="$2"; shift 2
  setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 &
  ALL+=($!)
  printf -v "$var" '%s' "$!"
}
stop() {  # pid [name]
  local pid="$1" i
  if [[ -z "$pid" ]]; then return 0; fi
  kill -INT -- "-$pid" 2>/dev/null || kill -INT "$pid" 2>/dev/null || true
  for i in $(seq 1 40); do
    kill -0 "$pid" 2>/dev/null || { wait "$pid" 2>/dev/null || true; return 0; }
    sleep 0.5
  done
  say "  ${2:-pid $pid} did not stop on SIGINT, killing"
  kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
wait_log() {  # file pattern timeout
  local i
  for i in $(seq 1 $(( $3 * 2 ))); do
    grep -q -- "$2" "$1" 2>/dev/null && return 0
    sleep 0.5
  done
  return 1
}
wait_gaze() {  # gaze.log timeout: ready line, fail fast on GAGAL/crash, progress every 15 s
  local log="$1" end=$(( SECONDS + $2 )) next=$(( SECONDS + 15 )) pid_alive
  while (( SECONDS < end )); do
    if grep -q "SUKSES: Head Module" "$log" 2>/dev/null; then return 0; fi
    if grep -q "GAGAL\|Traceback" "$log" 2>/dev/null; then return 1; fi
    pid_alive=1; kill -0 "$gaze" 2>/dev/null || pid_alive=0
    if (( pid_alive == 0 )); then say "    gaze node exited"; return 1; fi
    if (( SECONDS >= next )); then
      say "    menunggu gaze node ($(( end - SECONDS )) s lagi) | $(tail -n 1 "$log" 2>/dev/null | cut -c1-110)"
      next=$(( SECONDS + 15 ))
    fi
    sleep 0.5
  done
  return 1
}
wait_topic() {  # topic timeout
  local end=$(( SECONDS + $2 ))
  while (( SECONDS < end )); do
    timeout 5 ros2 topic echo --once --no-arr "$1" > /dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

OP3=""; STATE=""; CAM=""; MIC=""
BASE_LOGS="$REPO_DIR/data/auto_logs/$(basename "$LOG" .log)_nodes"
mkdir -p "$BASE_LOGS"
shutdown_all() {
  set +e
  for p in "${ALL[@]:-}"; do [[ -n "$p" ]] && kill -INT -- "-$p" 2>/dev/null; done
  sleep 3
  if [[ -n "$MIC" ]]; then stop "$MIC" mic; fi
  if [[ -n "$CAM" ]]; then stop "$CAM" cam; fi
  if [[ -n "$STATE" ]]; then stop "$STATE" state; fi
  if [[ -n "$OP3" ]]; then
    kill -INT "$OP3" 2>/dev/null
    for _ in $(seq 1 30); do kill -0 "$OP3" 2>/dev/null || break; sleep 0.5; done
    if pgrep -f op3_manager >/dev/null; then
      sudo -n pkill -INT -f op3_manager 2>/dev/null; sleep 3
      sudo -n pkill -KILL -f op3_manager 2>/dev/null
    fi
    wait "$OP3" 2>/dev/null
    if pgrep -f op3_manager >/dev/null; then say "  WARNING: op3_manager still running: sudo pkill -f op3_manager"; fi
  fi
  kill "$SUDO_KEEP" 2>/dev/null
}
# HUP too: closing the tmux window or `tmux kill-session` sends SIGHUP; without it the
# nodes (own process groups) were left running and blocked the next start.
# PIPE ignored: after a HUP the tee behind stdout may already be gone.
trap 'trap "" PIPE; say "Interrupted: stopping everything ..."; shutdown_all; exit 130' INT TERM HUP

# ---------------------------------------------------------------- base nodes
say "Starting op3_manager ..."
# Not through start(): setsid would detach sudo from this terminal, and sudo's
# cached password is per terminal. The python wrapper runs as root inside sudo
# and restores SIGINT, so `kill -INT <sudo pid>` (relayed by sudo) stops it.
sudo -n --preserve-env=$ROOT_ENV python3 -c "$RESET_INT" bash -c \
  "source /opt/ros/jazzy/setup.bash; source $HOME_DIR/brone_main_ws/install/setup.bash; exec ros2 launch op3_manager op3_manager.launch.py" \
  > "$BASE_LOGS/op3.log" 2>&1 &
OP3=$!
wait_topic /robotis/present_joint_states 90 || { shutdown_all; die "op3_manager: no joint states (see $BASE_LOGS/op3.log)"; }
say "  op3_manager up"

say "Starting state_machine_node ..."
start STATE "$BASE_LOGS/state.log" ros2 run brone_core state_machine_node.py
wait_log "$BASE_LOGS/state.log" "Sistem siap" 90 || { shutdown_all; die "state machine did not boot (see $BASE_LOGS/state.log)"; }
say "  state machine ready"

if [[ "$DO_INIT" == 1 ]]; then
  # Same as typing "init" by hand: op3_manager waits for it ("Waiting for
  # state_machine_node to trigger init") and moves no servo before it.
  say "Sending init: ROBOT BERDIRI SEKARANG (action page 5), jauhkan tangan ..."
  # exactly once (3 copies would restart the stand-up motion), after the
  # state machine's subscription is matched; one retry if it was missed
  for attempt in 1 2; do
    timeout 15 ros2 topic pub --once -w 1 /brone/command std_msgs/msg/String "{data: init}" >> "$BASE_LOGS/init_pub.log" 2>&1 || true
    if wait_log "$BASE_LOGS/state.log" "Robot sedang berdiri" 10; then break; fi
    if [[ "$attempt" == 2 ]]; then shutdown_all; die "state machine did not accept init (see $BASE_LOGS/state.log)"; fi
  done
  # the stand-up motion takes a few seconds; op3 reports it on /robotis/movement_done
  if wait_log "$BASE_LOGS/state.log" "Gerakan selesai" 30; then
    say "  robot standing"
  else
    say "  (no movement_done within 30 s, continuing)"
  fi
  sleep 2
fi

say "Starting camera ..."
start CAM "$BASE_LOGS/cam.log" ros2 run usb_cam usb_cam_node_exe
wait_topic /image_raw 30 || { shutdown_all; die "no /image_raw (see $BASE_LOGS/cam.log)"; }
say "  camera up"

if [[ "$NEED_AUDIO" == 1 ]]; then
  say "Starting microphone ..."
  start MIC "$BASE_LOGS/mic.log" ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$PARAMS"
  # wait for the topic itself (the deployed node may not print "[MIC OK]");
  # the pre-flight RMS check already proved the audio is not silent
  wait_topic /audio/mic_array_raw 45 || { shutdown_all; die "mic: no /audio/mic_array_raw (see $BASE_LOGS/mic.log)"; }
  say "  microphone up"
fi
ALL=()  # base nodes are stopped explicitly by shutdown_all

# ---------------------------------------------------------------- one run
DONE=()
RUN_IDX=0
describe() {  # cond -> what it means, shown to the people in the room
  case "$1" in
    V)     echo "V = Visual saja (audio MATI; robot tidak memakai suara)" ;;
    AV-NS) echo "AV-NS = Audio-Visual TANPA menoleh ke suara (fusion)" ;;
    AV)    echo "AV = Audio-Visual + MENOLEH ke suara di luar kamera (fusion_search)" ;;
  esac
}
run_one() {  # cond trial
  local cond="$1" trial="$2" mode audio=0
  case "$cond" in V) mode=off ;; AV) mode=fusion_search; audio=1 ;; AV-NS) mode=fusion; audio=1 ;; esac
  local tag=""; [[ "$EYES" != 0 ]] && tag="+E"
  local run="$(date +%Y%m%d)_${cond}${tag}_${SCEN}_t${trial}"
  local dir="$RUNS_DIR/$run"
  if [[ -e "$dir/bag" ]]; then say "skip $run (already recorded)"; return 0; fi
  mkdir -p "$dir/logs"
  local gaze_args=(--ros-args -p "audio_mode:='$mode'")  # quoted: bare 'off' is parsed as bool False
  if [[ "$audio" == 1 ]]; then gaze_args+=(-p mic_mount:=body); fi
  {
    echo "run: $run"
    echo "created: $(date -Iseconds)"
    echo "host: $(hostname)"
    echo "mode: LIVE, automatic (brone_auto.sh), scenario timeline $(basename "$TIMELINE")"
    echo "condition: $cond  audio_mode: $mode  scenario: $SCEN  trial: $trial"
    echo "options: eyes=$EYES sink='${SINK:-none}'"
    echo "gaze_args: ${gaze_args[*]}"
    echo "topics: $TOPICS"
    echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
    echo "gaze_node: $GAZE_PY md5=$( [[ -f "$GAZE_PY" ]] && md5sum < "$GAZE_PY" | cut -c1-32 || echo missing)"
  } > "$dir/info.txt"
  cp "$TIMELINE" "$dir/timeline.csv"
  if [[ -f "$PARAMS" ]]; then cp "$PARAMS" "$dir/real_audio_params.yaml"; fi
  echo "epoch_sec,event" > "$dir/events.csv"

  RUN_IDX=$(( RUN_IDX + 1 ))
  local label="RUN ${RUN_IDX}/$(( TRIALS * N )) | Skenario ${SCEN}, trial ${trial} dari ${TRIALS} | Kondisi $(describe "$cond")"
  say "=== $run"
  python3 "$TOOLS_DIR/scenario_player.py" "$TIMELINE" --events /dev/null --setup-only --label "$label" || true
  say "    robot sedang bersiap (~20-30 s), ambil posisi sekarang ..."
  bash "$TOOLS_DIR/head_center.sh" 0.0 0.02 > "$dir/logs/head.log" 2>&1 || true
  grep measured "$dir/logs/head.log" | sed 's/^/    head /' || say "    head: could not centre (see logs/head.log)"

  local res="" doa="" gaze="" eye="" rec=""
  ALL=()
  start res "$dir/logs/res.log" python3 "$TOOLS_DIR/resource_monitor.py" record --out "$dir/resources.csv"
  if [[ "$audio" == 1 ]]; then start doa "$dir/logs/doa.log" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$PARAMS"; fi
  start gaze "$dir/logs/gaze.log" ros2 run brone_core brone_gaze_node.py "${gaze_args[@]}"
  if ! wait_gaze "$dir/logs/gaze.log" 120; then
    say "    gaze node did not take the head, skipping this run. Last lines of $dir/logs/gaze.log:"
    tail -n 15 "$dir/logs/gaze.log" 2>/dev/null | sed 's/^/      | /'
    stop "$gaze" gaze; [[ -n "$doa" ]] && stop "$doa" doa; stop "$res" res
    return 1
  fi
  if [[ "$EYES" == 1 ]]; then start eye "$dir/logs/eye.log" python3 "$BRIDGE_DIR/gaze_mqtt_bridge_node.py"; fi
  if [[ "$EYES" == pan ]]; then start eye "$dir/logs/eye.log" python3 "$BRIDGE_DIR/gaze_mqtt_bridge_node.py" --ros-args -p x_source:=pan; fi
  sleep 3
  start rec "$dir/logs/rec.log" ros2 bag record -o "$dir/bag" $TOPICS
  sleep 3
  echo "$(date +%s.%N),trigger" >> "$dir/events.csv"
  ros2 topic pub -t 3 -r 2 /experiment/trigger std_msgs/msg/Bool "{data: true}" > "$dir/logs/trigger.log" 2>&1 || true
  wait_log "$dir/logs/gaze.log" "DATA RECORDING STARTED" 10 || say "    WARNING: gaze node did not confirm the trigger"

  say "    scenario running ..."
  local sink_args=(); [[ -n "$SINK" ]] && sink_args=(--sink "$SINK")
  python3 "$TOOLS_DIR/scenario_player.py" "$TIMELINE" --events "$dir/events.csv" --label "$label" "${sink_args[@]}" \
    || say "    WARNING: scenario_player reported a problem"
  sleep 2
  stop "$rec" rec; stop "$res" res
  if [[ -n "$eye" ]]; then stop "$eye" eye; fi
  stop "$gaze" gaze
  if [[ -n "$doa" ]]; then stop "$doa" doa; fi
  ALL=()

  python3 "$TOOLS_DIR/bag_to_csv.py" "$dir" > "$dir/logs/bag_to_csv.log" 2>&1 \
    || say "    WARNING: CSV conversion failed (see logs/bag_to_csv.log)"
  grep -E "gaze_metrics frames|ToT|mean FPS" "$dir/logs/bag_to_csv.log" | sed 's/^/   /' || true
  local fails
  fails=$(cat "$dir/logs/gaze.log" "$dir/logs/doa.log" 2>/dev/null | grep -c "berhenti\|NOL semua" || true)
  if [[ "$fails" -gt 0 ]]; then say "    WARNING: $fails stalled/zero-stream lines in logs/: check this run"; fi
  DONE+=("$run")
  say "    cooling down ${COOLDOWN}s"
  sleep "$COOLDOWN"
}

read -r -a CLIST <<< "$CONDS"
N=${#CLIST[@]}
for t in $(seq 1 "$TRIALS"); do
  for k in $(seq 0 $(( N - 1 ))); do
    run_one "${CLIST[$(( (k + t - 1) % N ))]}" "$t" || true
  done
done

say "All runs finished, stopping base nodes ..."
shutdown_all
trap - INT TERM HUP
say "Done. ${#DONE[@]} run(s):"
for r in "${DONE[@]:-}"; do [[ -n "$r" ]] && echo "   $RUNS_DIR/$r"; done
say "Next: cd $REPO_DIR && git add data/ && git commit -m 'Data $SCEN' && git push"
if [[ -t 0 ]]; then read -r -p "Tekan Enter untuk menutup." _ || true; fi
