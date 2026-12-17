#!/bin/bash
# env_fingerprint.sh - record everything about a machine that affects the gaze node,
# in a fixed order, so two machines can be compared with `diff`.
#
# Usage (run in a terminal where ROS is already sourced):
#   ./env_fingerprint.sh <python-that-runs-the-node> <yolo-model-path> > out.txt
#
#   NUC:    ./env_fingerprint.sh ~/brone/07_shared/ros_venv/bin/python3 \
#               ~/brone/03_gaze/gaze_ws/src/algo_gaze/algo_gaze/models/yolo11s.pt > nuc_env.txt
#   Laptop: ./env_fingerprint.sh <your python> \
#               ~/Documents/BRONE_audio_gaze_project/algo_gaze/algo_gaze/models/yolo11s.pt > laptop_env.txt
#
# Read-only: it changes nothing on the machine.

PY="${1:-python3}"
MODEL="${2:-}"

{
echo "## System"
echo "os:        $(lsb_release -ds 2>/dev/null || grep PRETTY_NAME /etc/os-release | cut -d= -f2)"
echo "kernel:    $(uname -r)"
echo "cpu:       $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | xargs)"
echo "cores:     $(nproc)"
echo "gpu:       $(command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name --format=csv,noheader || echo none)"
echo

echo "## ROS environment"
echo "ROS_DISTRO=${ROS_DISTRO:-<not sourced>}"
echo "RMW_IMPLEMENTATION=${RMW_IMPLEMENTATION:-<default>}"
echo "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-<default 0>}"
echo "CYCLONEDDS_URI=${CYCLONEDDS_URI:-<unset>}"
echo "ROS_TYPE_DESCRIPTION_ENABLED=${ROS_TYPE_DESCRIPTION_ENABLED:-<unset>}"
echo

echo "## Python used by the node"
echo "path:      $PY"
echo "version:   $($PY --version 2>&1)"
echo

echo "## Python libraries the node imports"
$PY - << 'EOF'
import importlib.metadata as md
for dist in ["ultralytics", "torch", "mediapipe", "scikit-fuzzy", "numpy", "scipy",
             "opencv-python", "opencv-contrib-python", "opencv-python-headless", "networkx"]:
    try:
        print(f"{dist:<24} {md.version(dist)}")
    except md.PackageNotFoundError:
        print(f"{dist:<24} NOT INSTALLED")
EOF
echo

echo "## ROS packages the node needs"
for pkg in rclpy cv_bridge op3_ball_detector_msgs robotis_controller_msgs \
           audio_gaze_msgs usb_cam op3_manager brone_core; do
    prefix=$(ros2 pkg prefix "$pkg" 2>/dev/null)
    if [ -n "$prefix" ]; then
        ver=$(grep -m1 -oP '(?<=<version>)[^<]+' "$prefix/share/$pkg/package.xml" 2>/dev/null)
        printf "%-26s %-10s %s\n" "$pkg" "${ver:-?}" "$prefix"
    else
        printf "%-26s %s\n" "$pkg" "NOT FOUND"
    fi
done
echo

echo "## YOLO model"
if [ -f "$MODEL" ]; then
    echo "md5:       $(md5sum "$MODEL" | cut -d' ' -f1)"
    echo "size:      $(stat -c %s "$MODEL") bytes"
else
    echo "NOT FOUND: $MODEL"
fi
} | sed "s#$HOME#~#g"   # hide the user name so paths compare cleanly
