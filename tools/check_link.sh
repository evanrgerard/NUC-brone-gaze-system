#!/usr/bin/env bash
# Read-only inventory of one machine (NUC or Jetson) for planning the
# Jetson <-> NUC integration. Changes nothing on the target.
#
# Run FROM THE LAPTOP (it asks for the SSH password as usual):
#   ssh brone-ub@10.101.143.111 'bash -s -- nuc 10.101.143.169' \
#       < tools/check_link.sh > docs/compare/link_nuc.txt
#   ssh brone@10.101.143.169 'bash -s -- jetson 10.101.143.111' \
#       < tools/check_link.sh > docs/compare/link_jetson.txt
#
# Args: <role: nuc|jetson> <peer IP>
# Best run while jetson_manager is running on the Jetson, so the DDS
# cross-visibility check has something to see.
set -u
ROLE="${1:-unknown}"
PEER="${2:-}"

sec() { printf '\n========== %s ==========\n' "$*"; }
run() { printf '$ %s\n' "$*"; timeout 20 bash -c "$*" 2>&1; echo; }
# Interactive shell so ~/.bashrc is sourced (ROS env lives there).
rosrun() { printf '$ [bashrc] %s\n' "$*"; timeout 25 bash -ic "$*" 2>&1 | grep -v -e 'no job control' -e 'cannot set terminal process group'; echo; }

sec "IDENTITY ($ROLE)"
run 'hostname; whoami; date -Is'
run 'uname -a'
run 'cat /etc/os-release | head -4'
run 'cat /proc/device-tree/model 2>/dev/null; echo; cat /etc/nv_tegra_release 2>/dev/null'
run 'dpkg -l 2>/dev/null | grep -E "nvidia-jetpack |nvidia-l4t-core " | awk "{print \$2, \$3}"'
run 'nproc; free -h; df -h ~ | tail -1'

sec "NETWORK"
run 'ip -br addr'
run 'ip route'
[[ -n "$PEER" ]] && run "ping -c 3 -W 1 $PEER"
run 'ping -c 2 -W 1 192.168.100.2'   # JETSON_IP hard-coded in state_machine_node.py
run 'ss -ltnup 2>/dev/null | grep -E ":1883|:7400|:7410|:11811" || echo "(no MQTT/DDS listeners matched)"'

sec "TIME SYNC"
run 'timedatectl'
run 'chronyc tracking 2>/dev/null || echo "(chrony not installed)"'

sec "ROS INSTALL"
run 'ls /opt/ros'
run 'grep -nE "ROS_|RMW_|FASTRTPS|FASTDDS|CYCLONE|source .*setup" ~/.bashrc'
rosrun 'env | grep -E "^(ROS_|RMW_|FASTRTPS|FASTDDS|CYCLONE)" | sort'
rosrun 'for f in "$FASTRTPS_DEFAULT_PROFILES_FILE" "${CYCLONEDDS_URI#file://}"; do [ -n "$f" ] && [ -f "$f" ] && { echo "--- $f"; cat "$f"; }; done; true'

sec "WORKSPACES"
run 'for w in ~/*_ws ~/brone/*/*_ws; do [ -d "$w" ] && { echo "## $w"; ls "$w/src" 2>/dev/null; }; done'

sec "DDS VISIBILITY (topics/services seen from here)"
rosrun 'ros2 daemon stop >/dev/null 2>&1; ros2 topic list'
rosrun 'ros2 service list | grep -E "robotis|brone" || echo "(none)"'
rosrun 'ros2 node list'

sec "MESSAGE DEFINITIONS (must match on both machines)"
rosrun 'ros2 interface show robotis_controller_msgs/srv/SetModule || echo MISSING'
rosrun 'ros2 interface show audio_gaze_msgs/msg/AudioCue || echo MISSING'

sec "USB / CAMERA / AUDIO"
run 'lsusb'
run 'v4l2-ctl --list-devices 2>/dev/null || ls -l /dev/video* 2>/dev/null'
run 'arecord -l 2>/dev/null'
run 'pactl list sources short 2>/dev/null | cut -c1-110'

sec "PYTHON / ML STACK"
run 'python3 --version'
run 'python3 -c "import torch; print(\"torch\", torch.__version__, \"cuda\", torch.cuda.is_available())"'
run 'python3 -c "import cv2; print(\"opencv\", cv2.__version__)"'
run 'python3 -c "import mediapipe; print(\"mediapipe\", mediapipe.__version__)"'
run 'python3 -c "import ultralytics; print(\"ultralytics\", ultralytics.__version__)"'
run 'python3 -c "import sounddevice; print(\"sounddevice\", sounddevice.__version__)"'
run 'ls /usr/src/tensorrt 2>/dev/null >/dev/null && echo "TensorRT present"; nvcc --version 2>/dev/null | tail -1'

sec "BRONE SERVICES / PROCESSES"
run 'systemctl list-units --all --no-pager 2>/dev/null | grep -iE "brone|mosquitto|ros" || echo "(none)"'
run 'ps -eo pid,etime,cmd | grep -iE "ros2|_node|op3|mosquitto|python3" | grep -v grep'

if [[ "$ROLE" == "jetson" ]]; then
  sec "JETSON MANAGER SOURCE"
  run 'find ~ -name "jetson_manager*.py" -not -path "*/install/*" -not -path "*/build/*" 2>/dev/null'
  for f in $(find ~ -name "jetson_manager*.py" -not -path "*/install/*" -not -path "*/build/*" 2>/dev/null | head -2); do
    printf -- '--- %s\n' "$f"; cat "$f"; echo
  done
  run 'find ~ -maxdepth 4 -type d -name brone_perception -not -path "*/install/*" -not -path "*/build/*" 2>/dev/null'
fi

sec "DONE"
