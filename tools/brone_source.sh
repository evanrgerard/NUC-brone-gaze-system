#!/usr/bin/env bash
# Record the SENSOR INPUT of one scenario once, so it can be replayed
# identically into every condition (V / AV-NS / AV) by replay_batch.sh.
#
#   brone_source.sh <scenario> <take>        e.g. brone_source.sh S2 1
#
# Records camera + raw 4-mic audio + head joint states, with the head held
# still (the gaze node is NOT started), into
#   data/sources/<scenario>_take<take>/
#       info.txt       scenario, date, host, repo commit
#       events.csv     what you type in the `mark` window (epoch_sec,event)
#       bag/           rosbag: /image_raw /camera_info /audio/mic_array_raw
#                      /robotis/present_joint_states (.mcap is git-ignored, ~1.5 GB/min)
#
# Like brone_session.sh it only TYPES the commands; press Enter yourself, in order:
#   op3 -> state -> cam -> mic -> head (pan 0, tilt 0.02) -> rec -> (play the scenario, type events in mark)
# Stop: Ctrl+C in rec, then the rest, then `tmux kill-session -t brone`.
set -euo pipefail

SCEN="${1:?usage: $0 <scenario> <take>}"
TAKE="${2:?take number}"
SESSION="${SESSION:-brone}"
HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
SRC_DIR="${SOURCES_DIR:-$REPO_DIR/data/sources}/${SCEN}_take${TAKE}"
PARAMS="$HOME_DIR/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml"
TOPICS="/image_raw /camera_info /audio/mic_array_raw /robotis/present_joint_states"

if [[ -e "$SRC_DIR/bag" ]]; then
  echo "$SRC_DIR/bag already exists. Use another take number." >&2; exit 5
fi
if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "tmux session '$SESSION' already exists: kill it first (tmux kill-session -t $SESSION)" >&2; exit 4
fi
mkdir -p "$SRC_DIR"
{
  echo "source: ${SCEN}_take${TAKE}"
  echo "created: $(date -Iseconds)"
  echo "host: $(hostname)"
  echo "topics: $TOPICS"
  echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
  echo "note: head held still, gaze node not running"
} > "$SRC_DIR/info.txt"
[[ -f "$PARAMS" ]] && cp "$PARAMS" "$SRC_DIR/real_audio_params.yaml"
[[ -f "$SRC_DIR/events.csv" ]] || echo "epoch_sec,event" > "$SRC_DIR/events.csv"
echo "Free disk: $(df -h --output=avail "$REPO_DIR" | tail -1 | tr -d ' ') (camera ~1.5 GB per minute)"

SRC="source /opt/ros/jazzy/setup.bash; source $HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash; source $HOME_DIR/brone/03_gaze/gaze_ws/install/local_setup.bash; source $HOME_DIR/brone/01_bos/bos_ws/install/local_setup.bash"
mk() {  # name  command  [autorun]
  tmux new-window -t "$SESSION" -n "$1"
  tmux send-keys -t "$SESSION:$1" "$SRC" C-m
  if [[ "${3:-0}" == 1 ]]; then tmux send-keys -t "$SESSION:$1" "$2" C-m
  else tmux send-keys -t "$SESSION:$1" "$2"; fi
}

tmux new-session -d -s "$SESSION" -n check
tmux send-keys -t "$SESSION:check" "$SRC" C-m
tmux send-keys -t "$SESSION:check" "echo SOURCE=$SRC_DIR; PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c \"import sounddevice as sd, numpy as np; d=sd.rec(32000,16000,4,device='pipewire'); sd.wait(); print('rms per channel:', np.sqrt((d**2).mean(0)))\"" C-m

ROOT_ENV="ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,ROS_AUTOMATIC_DISCOVERY_RANGE,ROS_LOCALHOST_ONLY,CYCLONEDDS_URI"
tmux new-window -t "$SESSION" -n op3
tmux send-keys -t "$SESSION:op3" "sudo --preserve-env=$ROOT_ENV bash -c 'source /opt/ros/jazzy/setup.bash; source $HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash; ros2 launch op3_manager op3_manager.launch.py'"
mk state "ros2 run brone_core state_machine_node.py"
mk cam   "ros2 run usb_cam usb_cam_node_exe"
mk mic   "ros2 run audio_gaze real_mic_array_node --ros-args --params-file $PARAMS"
mk head  "bash $TOOLS_DIR/head_center.sh 0.0 0.02"
mk rec   "echo \"\$(date +%s.%N),rec_start\" >> $SRC_DIR/events.csv; ros2 bag record -o $SRC_DIR/bag $TOPICS"
mk mark  "bash $TOOLS_DIR/mark_events.sh $SRC_DIR/events.csv" 1

tmux select-window -t "$SESSION:check"
echo "Session '$SESSION' ready to record source $SRC_DIR"
echo "Attach: tmux attach -t $SESSION"
