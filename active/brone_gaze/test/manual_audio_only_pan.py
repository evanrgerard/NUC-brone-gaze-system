#!/usr/bin/env python3
"""Standalone audio-only servo test: the head PANS toward whatever direction
/audio/cue currently reports. Nothing else -- no camera, no YOLO/MediaPipe,
no FIS, no vision-tracking, no nodding. Tilt is never actively changed
(preserved at whatever it currently is), matching how the real
pan_search_toward_audio() in brone_gaze_node.py behaves.

Uses the same smooth control law as the full gaze node:
  - Adaptive gain (MIN_GAIN..MAX_GAIN scaled by error magnitude)
  - Ramp-up (soft start over RAMP_DURATION seconds)
  - Exponential smoothing (SERVO_ALPHA)

Purpose: isolate ONE link in the chain -- does a real /audio/cue direction
actually turn into real head-pan motor movement? -- so that's testable
without any of the rest of the gaze system's complexity in the way.

This is a loose script, not an installed ROS2 node -- no colcon build
needed, just run it directly:

    source /opt/ros/jazzy/setup.bash
    source ~/brone/03_gaze/gaze_ws/install/setup.bash       # for audio_gaze_msgs
    source ~/brone/02_motion_kinematics/op3_ws/install/setup.bash    # for robotis_controller_msgs
    python3 ~/brone/03_gaze/gaze_ws/src/brone_gaze/test/manual_audio_only_pan.py

Needs, running in other terminals first:
    - op3_manager (the usual root terminal)
    - real_mic_array_node + gcc_phat_node (publishing real /audio/cue)
Does NOT need: usb_cam, state_machine_node, brone_gaze_node.py.

Ctrl-C to stop. Edit the constants below to tune behaviour.
"""
import math
import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Header
from robotis_controller_msgs.srv import SetModule

from audio_gaze_msgs.msg import AudioCue

AUDIO_SEARCH_GAIN = 0.20       # max gain (same as gaze node)
MIN_GAIN = 0.03                # min gain for small errors
SERVO_ALPHA = 0.30             # exponential smoothing factor
RAMP_DURATION = 0.3            # seconds to ramp up from 20% to 100% gain
AUDIO_CUE_TIMEOUT_SEC = 0.5
PAN_LIMIT_RAD = 1.4            # physical joint limit, ~80 deg
HOLD_BAND_RAD = 0.03           # ~1.7 deg: stop jittering near target
MAX_ACTIVATE_ATTEMPTS = 15     # ~30s of retrying the head module service


class AudioOnlyPanTest(Node):

    def __init__(self):
        super().__init__('audio_only_pan_test')

        self.declare_parameter('pan_offset_deg', -20.0)
        self.pan_offset_rad = math.radians(float(self.get_parameter('pan_offset_deg').value))

        self.current_pan = 0.0
        self.current_tilt = 0.0
        self.is_initialized = False
        self._activate_attempts = 0

        self.target_pan = 0.0
        self.latest_cue = None
        self.latest_cue_time = 0.0
        self._search_start_time = 0.0
        self._was_searching = False

        self.head_pub = self.create_publisher(
            JointState, '/robotis/head_control/set_joint_states', 10)
        self.direct_pub = self.create_publisher(
            JointState, '/robotis/set_joint_states', 10)
        self.create_subscription(AudioCue, '/audio/cue', self._on_cue, 10)
        self.create_subscription(
            JointState, '/robotis/present_joint_states', self._on_joint_states, 10)

        self.set_module_client = self.create_client(
            SetModule, '/robotis/set_present_ctrl_modules')

        self.create_timer(0.1, self._update)  # 10 Hz control loop

        self.get_logger().info(
            'Audio-only pan test starting -- waiting for a real joint_states '
            'reading to sync position before moving anything.')

    # --- One-time position sync + head-module activation, same handshake ---
    # --- brone_gaze_node.py uses (the one that fixes the head-snap bug).  ---
    def _on_joint_states(self, msg: JointState):
        if self.is_initialized:
            return
        if 'head_pan' not in msg.name or 'head_tilt' not in msg.name:
            return
        pan = msg.position[msg.name.index('head_pan')]
        tilt = msg.position[msg.name.index('head_tilt')]
        if abs(pan) < 0.01 and abs(tilt) < 0.01:
            return  # empty placeholder reading, not a real one yet

        self.current_pan = pan - self.pan_offset_rad
        self.target_pan = pan - self.pan_offset_rad
        self.current_tilt = tilt

        req_none = SetModule.Request()
        req_none.module_name = 'none'
        self.set_module_client.call_async(req_none)
        time.sleep(0.1)

        init_msg = JointState()
        init_msg.name = ['head_pan', 'head_tilt']
        init_msg.position = [float(self.current_pan + self.pan_offset_rad), float(self.current_tilt)]
        self.direct_pub.publish(init_msg)
        time.sleep(0.1)

        self._activate_head_module()
        self.is_initialized = True
        self.get_logger().info(
            f'SYNC OK: Pan={self.current_pan:.2f}, Tilt={self.current_tilt:.2f} '
            '-- now listening for /audio/cue.')

    def _activate_head_module(self):
        self._activate_attempts += 1
        if not self.set_module_client.service_is_ready():
            if self._activate_attempts >= MAX_ACTIVATE_ATTEMPTS:
                self.get_logger().error(
                    f'GAGAL: head module service never became ready after '
                    f'{self._activate_attempts} attempts.')
                return
            self.get_logger().warn(
                f'Service not ready (attempt {self._activate_attempts}/'
                f'{MAX_ACTIVATE_ATTEMPTS}) -- retrying in 2s.')

            def _retry():
                timer.cancel()
                self._activate_head_module()
            timer = self.create_timer(2.0, _retry)
            return

        req = SetModule.Request()
        req.module_name = 'head_control_module'
        future = self.set_module_client.call_async(req)
        future.add_done_callback(self._on_activate_result)

    def _on_activate_result(self, future):
        try:
            res = future.result()
            if res.result:
                self.get_logger().info('SUKSES: Head module active.')
            else:
                self.get_logger().error('GAGAL: Manager rejected activation.')
        except Exception as e:
            self.get_logger().error(f'Service error: {e}')

    # --- The one actual behavior under test ---
    def _on_cue(self, msg: AudioCue):
        self.latest_cue = msg
        self.latest_cue_time = time.time()

    def _update(self):
        if not self.is_initialized:
            return
        cue = self.latest_cue
        if cue is None or not cue.is_speech:
            self._was_searching = False
            return
        if time.time() - self.latest_cue_time > AUDIO_CUE_TIMEOUT_SEC:
            self._was_searching = False
            return

        if not self._was_searching:
            self._search_start_time = time.time()
            self._was_searching = True

        set_point = max(-PAN_LIMIT_RAD, min(PAN_LIMIT_RAD, -math.radians(cue.direction_deg)))
        error = set_point - self.current_pan
        if abs(error) < HOLD_BAND_RAD:
            return

        error_norm = min(abs(error) / PAN_LIMIT_RAD, 1.0)
        base_gain = MIN_GAIN + (error_norm * (AUDIO_SEARCH_GAIN - MIN_GAIN))

        elapsed = time.time() - self._search_start_time
        if elapsed < RAMP_DURATION:
            ramp_factor = 0.2 + (0.8 * (elapsed / RAMP_DURATION))
        else:
            ramp_factor = 1.0

        final_gain = base_gain * ramp_factor

        self.target_pan = self.current_pan + error * final_gain
        self.current_pan = (SERVO_ALPHA * self.target_pan) + ((1 - SERVO_ALPHA) * self.current_pan)
        self.current_pan = max(-PAN_LIMIT_RAD, min(PAN_LIMIT_RAD, self.current_pan))
        self.target_pan = self.current_pan

        joint_msg = JointState()
        joint_msg.header = Header()
        joint_msg.header.stamp = self.get_clock().now().to_msg()
        joint_msg.name = ['head_pan', 'head_tilt']
        joint_msg.position = [float(self.current_pan + self.pan_offset_rad), float(self.current_tilt)]
        self.head_pub.publish(joint_msg)
        self.get_logger().info(
            f'dir={cue.direction_deg:+.1f}° conf={cue.confidence:.2f} '
            f'gain={final_gain:.3f} ramp={ramp_factor:.2f} '
            f'-> pan={math.degrees(self.current_pan):+.1f}°')


def main():
    rclpy.init()
    node = AudioOnlyPanTest()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
