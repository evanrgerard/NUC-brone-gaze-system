#!/usr/bin/env bash
# Prepare a tmux session for one evaluation run on the NUC.
#
#   brone_session.sh <V|AV|AV-NS> <scenario> <trial> [--hyst DELTA HOLD_SEC]
#   e.g. brone_session.sh AV S2 1
#
# It only CREATES the windows and TYPES each command without pressing Enter,
# so nothing starts (and no servo moves) until you press Enter in a window.
# The `check` window runs the read-only audio pre-flight automatically.
# Start order (wait for the signal in each window before the next one):
#   op3 -> state -> cam -> [mic -> doa  (AV / AV-NS only)] -> gaze -> res -> rec -> trig
# `res` logs CPU/RAM per node to ~/runs/<RUN>_resources.csv (Ctrl+C it with rec).
#
# Re-running it with a session already open does nothing; kill it first with
#   tmux kill-session -t brone
set -euo pipefail

COND="${1:?usage: $0 <V|AV|AV-NS> <scenario> <trial> [--hyst DELTA HOLD_SEC]}"
SCEN="${2:?scenario, e.g. S2}"
TRIAL="${3:?trial number}"
shift 3
HYST=""
if [[ "${1:-}" == "--hyst" ]]; then
  HYST=" -p hysteresis_enabled:=true -p hysteresis_delta:=${2:?delta} -p hysteresis_hold_sec:=${3:?hold_sec}"
fi

SESSION="${SESSION:-brone}"
HOME_DIR="${HOME_DIR:-$HOME}"
GAZE_PY="$HOME_DIR/brone_main_ws/src/brone_core/scripts/brone_gaze_node.py"
PARAMS="$HOME_DIR/robotis_ws/src/audio_gaze/config/real_audio_params.yaml"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

case "$COND" in
  V)     MODE="off";           AUDIO=0 ;;
  AV)    MODE="fusion_search"; AUDIO=1 ;;
  AV-NS) MODE="fusion";        AUDIO=1 ;;
  *) echo "condition must be V, AV or AV-NS" >&2; exit 2 ;;
esac
HYTAG=""; [[ -n "$HYST" ]] && HYTAG="+H"
RUN="$(date +%Y%m%d)_${COND}${HYTAG}_${SCEN}_t${TRIAL}"

if [[ -n "$HYST" ]] && ! grep -q "TargetSelector" "$GAZE_PY" 2>/dev/null; then
  echo "WARNING: $GAZE_PY has no TargetSelector -> hysteresis is NOT deployed on this machine." >&2
  echo "         The +H parameters would be rejected or ignored. Aborting." >&2
  exit 3
fi

if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "tmux session '$SESSION' already exists: tmux attach -t $SESSION (or kill it first)" >&2
  exit 4
fi

SRC="source /opt/ros/jazzy/setup.bash; source $HOME_DIR/robotis_ws/install/setup.bash; source $HOME_DIR/brone_main_ws/install/setup.bash"
TOPICS="/experiment/gaze_metrics /robotis/present_joint_states /audio/cue /rosout"
GAZE_ARGS="--ros-args -p audio_mode:=${MODE}"
[[ "$AUDIO" == 1 ]] && GAZE_ARGS+=" -p mic_mount:=body"
GAZE_ARGS+="$HYST"

mkdir -p "$HOME_DIR/runs"

# window helper: create window, run the source line (harmless), then TYPE the command
mk() {  # name  command  [autorun]
  local name="$1" cmd="$2" auto="${3:-0}"
  tmux new-window -t "$SESSION" -n "$name"
  tmux send-keys -t "$SESSION:$name" "$SRC" C-m
  if [[ "$auto" == 1 ]]; then tmux send-keys -t "$SESSION:$name" "$cmd" C-m
  else tmux send-keys -t "$SESSION:$name" "$cmd"; fi
}

tmux new-session -d -s "$SESSION" -n check
tmux send-keys -t "$SESSION:check" "$SRC" C-m
tmux send-keys -t "$SESSION:check" "echo RUN=$RUN; echo COND=$COND mode=$MODE hyst='${HYST:-none}'; pactl list sources short | cut -c1-110" C-m
if [[ "$AUDIO" == 1 ]]; then
  tmux send-keys -t "$SESSION:check" "PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c \"import sounddevice as sd, numpy as np; d=sd.rec(32000,16000,4,device='pipewire'); sd.wait(); print('rms per channel:', np.sqrt((d**2).mean(0)))\"" C-m
fi

# root window: sudo bash -c with explicit paths (HOME is not trusted under sudo)
tmux new-window -t "$SESSION" -n op3
tmux send-keys -t "$SESSION:op3" "sudo bash -c 'source /opt/ros/jazzy/setup.bash; source $HOME_DIR/robotis_ws/install/setup.bash; source $HOME_DIR/brone_main_ws/install/setup.bash; ros2 launch op3_manager op3_manager.launch.py'"

mk state "ros2 run brone_core state_machine_node.py"
mk cam   "ros2 run usb_cam usb_cam_node_exe"
if [[ "$AUDIO" == 1 ]]; then
  mk mic "ros2 run audio_gaze real_mic_array_node --ros-args --params-file $PARAMS"
  mk doa "ros2 run audio_gaze gcc_phat_node --ros-args --params-file $PARAMS"
fi
mk gaze "ros2 run brone_core brone_gaze_node.py $GAZE_ARGS"
mk res  "python3 $TOOLS_DIR/resource_monitor.py record --out $HOME_DIR/runs/${RUN}_resources.csv"
mk rec  "ros2 bag record -o $HOME_DIR/runs/$RUN $TOPICS"
mk trig "ros2 topic pub --once /experiment/trigger std_msgs/msg/Bool \"{data: true}\""

tmux select-window -t "$SESSION:check"
echo "Session '$SESSION' ready for run $RUN."
echo "Attach: tmux attach -t $SESSION   (Ctrl+B N/P to switch windows, Ctrl+B D to detach)"
