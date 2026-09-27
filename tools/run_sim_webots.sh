#!/bin/bash
# run_sim_webots.sh - Terminal A: start Webots + the OP3 extern controller only.
# Does NOT start main.py / algo_gaze_node (see Hard Rule 5: never run it
# alongside brone_gaze_node.py, they share the ROS node name algo_gaze_node).
set -e

source /opt/ros/humble/setup.bash
source ~/Documents/BRONE_audio_gaze_project/install/setup.bash

ros2 launch op3_webots_ros2 robot_launch.py
