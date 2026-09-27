#!/bin/bash
# run_sim_mock_audio.sh - Terminal B: mock audio node.
# Publishes AudioCue on /audio/cue; trigger a cue by publishing to
# /audio/mock_trigger (std_msgs/Float32), e.g.:
#   ros2 topic pub --once /audio/mock_trigger std_msgs/msg/Float32 "{data: 0.0}"
set -e

source /opt/ros/humble/setup.bash
source ~/Documents/BRONE_audio_gaze_project/install/setup.bash

ros2 run audio_gaze mock_audio_node
