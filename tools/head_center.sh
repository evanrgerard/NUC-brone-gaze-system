#!/usr/bin/env bash
# Move the head to a fixed pose through op3_manager and check where it ended up.
#
#   head_center.sh [PAN_RAD] [TILT_RAD]        default: 0.0 0.02
#
# Needs op3_manager running (and state_machine_node finished booting), ROS sourced.
# Steps: select head_control_module, publish the target a few times, wait,
# print the measured head_pan / head_tilt.
#
# Why tilt 0.02 and not 0.0: brone_gaze_node ignores start-up joint states with
# |pan| < 0.01 AND |tilt| < 0.01 (it treats them as "no data yet"). A source
# recorded at exactly 0/0 would never let the gaze node initialise in a replay.
# 0.02 rad = 1.1 deg, i.e. practically straight ahead.
set -eu
PAN="${1:-0.0}"
TILT="${2:-0.02}"

echo "Selecting head_control_module ..."
ros2 service call /robotis/set_present_ctrl_modules robotis_controller_msgs/srv/SetModule \
  "{module_name: head_control_module}" | tail -1

echo "Moving head to pan=$PAN tilt=$TILT rad ..."
ros2 topic pub -t 5 -r 5 /robotis/head_control/set_joint_states sensor_msgs/msg/JointState \
  "{name: [head_pan, head_tilt], position: [$PAN, $TILT]}" > /dev/null
sleep 2

python3 - <<'EOF'
import math
import rclpy
from sensor_msgs.msg import JointState

rclpy.init()
node = rclpy.create_node('head_center_check')
pos = {}
node.create_subscription(JointState, '/robotis/present_joint_states',
                         lambda m: pos.update(zip(m.name, m.position)), 10)
for _ in range(50):
    rclpy.spin_once(node, timeout_sec=0.1)
    if 'head_pan' in pos and 'head_tilt' in pos:
        break
if 'head_pan' not in pos:
    print('No /robotis/present_joint_states -> is op3_manager running?')
else:
    p, t = pos['head_pan'], pos['head_tilt']
    print(f'measured: pan {p:+.3f} rad ({math.degrees(p):+.1f} deg)   '
          f'tilt {t:+.3f} rad ({math.degrees(t):+.1f} deg)')
    if abs(p) < 0.01 and abs(t) < 0.01:
        print('WARNING: both below 0.01 rad -> the gaze node would not initialise when this '
              'is replayed. Run again with a tilt of 0.02.')
node.destroy_node()
rclpy.shutdown()
EOF
