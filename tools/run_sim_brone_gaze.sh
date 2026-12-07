#!/bin/bash
# run_sim_brone_gaze.sh - Terminal C: the NUC-backup merged gaze node
# (active/brone_core/scripts/brone_gaze_node.py), in Webots simulation mode.
#
# Run via `python3 <path>` (not the script's own shebang, which points at the
# NUC's ros_venv and doesn't exist here). Topics are remapped to match what
# op3_webots_ros2's op3_extern_controller actually publishes; the simulated
# head-command publishers inside the node already match the controller's
# subscribed topics exactly, so no remap is needed on that side.
set -e

source /opt/ros/humble/setup.bash
source ~/Documents/BRONE_audio_gaze_project/install/setup.bash

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

python3 "$REPO_DIR/active/brone_core/scripts/brone_gaze_node.py" --ros-args \
  -p simulation_mode:=true \
  -p tilt_range_down:=0.70 \
  -p audio_mode:=fusion \
  -p yolo_model_path:=/home/evan/Documents/BRONE_audio_gaze_project/algo_gaze/algo_gaze/models/yolo11s.pt \
  -p yolo_conf_threshold:=0.3 \
  -r /image_raw:=/robotis_op3/camera/image_raw \
  -r /robotis/present_joint_states:=/robotis_op3/joint_states
