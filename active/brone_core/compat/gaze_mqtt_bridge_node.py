#!/home/brone/brone/07_shared/ros_venv/bin/python3
"""Compatibility forwarder so legacy `ros2 run brone_core gaze_mqtt_bridge_node.py` invokes `brone_gaze`."""
import os
import sys
from ament_index_python.packages import get_package_prefix

target = os.path.join(get_package_prefix("brone_gaze"), "lib", "brone_gaze", "gaze_mqtt_bridge_node.py")
os.execv(target, [target] + sys.argv[1:])
