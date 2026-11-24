#!/usr/bin/env python3
"""
=============================================================================
  BRONE Gaze MQTT Bridge Node — ROS 2 -> MQTT (face GUI pupils)
=============================================================================
  Shares ONE value with the face GUI on the Jetson, `x` in -1..1. Mapping it
  to pupils (mirroring, pupil range, smoothing, which display modes use it)
  is owned by the GUI team, so this node sends the raw value only.

  Where x comes from (parameter x_source):
    'target' (default) -- /ball_detector_node/circle_set
        (op3_ball_detector_msgs/CircleSetStamped): brone_gaze_node publishes
        the target's smoothed face centre here, circles[0].x in -1..1
        (-1 = left image edge, 0 = image centre, +1 = right image edge,
        camera view, NOT mirrored). Only published while a target is
        tracked, so x = 0 when nobody is tracked. Moving the head by hand
        does not change it.
    'pan' -- /robotis/present_joint_states (sensor_msgs/JointState): the
        MEASURED head_pan servo angle, x = -head_pan / pan_limit_rad,
        clamped. Same left/right convention as 'target': the gaze node turns
        the head right (negative pan) to follow a face on the right of the
        image (+x), so head fully right = +1, fully left = -1, centred = 0.
        Follows the servo whether the gaze node or a manual command moves it.

  Publish (MQTT, broker default 192.168.100.2:1883):
    robot/gaze   {"type": "gaze", "x": <float, -1..1, 3 decimals>}
        at rate_hz, continuously. x = 0.0 when there is no fresh target
        (no target for target_timeout_sec), i.e. "look straight ahead".

  The gaze node is not modified and stays ROS-only. MQTT publishing is
  best-effort: a broker outage never blocks anything.

  Parameters:
    mqtt_host (str, default env BRONE_MQTT_BROKER or 192.168.100.2)
    mqtt_port (int, default 1883)
    mqtt_topic (str, default 'robot/gaze')
    rate_hz (float, default 15.0)
    target_timeout_sec (float, default 0.5) -- input older than this -> x = 0
    x_source (str, default 'target') -- 'target' or 'pan', see above
    pan_limit_rad (float, default 1.4) -- pan that maps to |x| = 1; 1.4 is the
        clamp brone_gaze_node uses
    invert_x (bool, default false) -- false: x is in the ROBOT's own view
        (+ = robot's right, as the camera sees it). true: x is in the view of
        someone FACING the robot (+ = viewer's right = robot's left). Applies
        to both sources.
=============================================================================
"""

import json
import os
import threading
import time

try:  # ROS/paho only needed when the node runs, not for unit tests
    import rclpy
    from rclpy.node import Node
    from op3_ball_detector_msgs.msg import CircleSetStamped
    from sensor_msgs.msg import JointState
except ImportError:  # pragma: no cover
    rclpy = None
    Node = object
    CircleSetStamped = None
    JointState = None

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None


def pan_to_x(pan_rad, pan_limit_rad=1.4):
    """Measured head_pan (rad, + = head turned to the robot's left) -> x in
    -1..1 with the image convention (+ = right). Not clamped here; the
    tracker clamps."""
    return -float(pan_rad) / float(pan_limit_rad)


class EyeXTracker:
    """Pure logic: latest target x, clamped to -1..1, 0.0 once stale."""

    def __init__(self, target_timeout_sec=0.5):
        self.target_timeout_sec = float(target_timeout_sec)
        self._x = 0.0
        self._time = None

    def update(self, x, now):
        try:
            x = float(x)
        except (TypeError, ValueError):
            return
        if x != x:  # NaN
            return
        self._x = max(-1.0, min(1.0, x))
        self._time = now

    def has_target(self, now):
        return self._time is not None and now - self._time <= self.target_timeout_sec

    def value(self, now):
        return self._x if self.has_target(now) else 0.0

    @staticmethod
    def payload(x):
        # "+ 0.0" turns -0.0 (e.g. -pan for pan == 0) into 0.0 in the JSON.
        return json.dumps({'type': 'gaze', 'x': round(float(x), 3) + 0.0})


class GazeMqttBridgeNode(Node):

    def __init__(self):
        super().__init__('gaze_mqtt_bridge_node')

        self.declare_parameter('mqtt_host', os.getenv('BRONE_MQTT_BROKER', '192.168.100.2'))
        self.declare_parameter('mqtt_port', int(os.getenv('BRONE_MQTT_PORT', '1883')))
        self.declare_parameter('mqtt_topic', 'robot/gaze')
        self.declare_parameter('rate_hz', 15.0)
        self.declare_parameter('target_timeout_sec', 0.5)
        self.declare_parameter('x_source', 'target')
        self.declare_parameter('pan_limit_rad', 1.4)
        self.declare_parameter('invert_x', False)

        self.mqtt_host = self.get_parameter('mqtt_host').value
        self.mqtt_port = int(self.get_parameter('mqtt_port').value)
        self.mqtt_topic = self.get_parameter('mqtt_topic').value
        rate_hz = float(self.get_parameter('rate_hz').value)
        self.x_source = str(self.get_parameter('x_source').value)
        self.pan_limit_rad = float(self.get_parameter('pan_limit_rad').value)
        self.invert_x = bool(self.get_parameter('invert_x').value)
        if self.x_source not in ('target', 'pan'):
            self.get_logger().error(f"x_source '{self.x_source}' unknown -> using 'target'.")
            self.x_source = 'target'
        if self.pan_limit_rad <= 0.0:
            self.get_logger().error('pan_limit_rad must be > 0 -> using 1.4.')
            self.pan_limit_rad = 1.4

        self.tracker = EyeXTracker(self.get_parameter('target_timeout_sec').value)
        self._lock = threading.Lock()
        self._mqtt_connected = False
        self._had_target = None

        if self.x_source == 'pan':
            self.create_subscription(
                JointState, '/robotis/present_joint_states', self.joint_callback, 10)
            source_desc = f'/robotis/present_joint_states head_pan (x = -pan/{self.pan_limit_rad})'
        else:
            self.create_subscription(
                CircleSetStamped, '/ball_detector_node/circle_set', self.target_callback, 10)
            source_desc = '/ball_detector_node/circle_set x (target face)'
        self.timer = self.create_timer(1.0 / max(rate_hz, 1.0), self._tick)

        self.client = None
        if mqtt is None:
            self.get_logger().error(
                '[GAZE-MQTT] paho-mqtt is not installed (pip install paho-mqtt); nothing is sent.')
            return
        try:
            self.client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                                      client_id=f'brone-gaze-eye-{os.getpid()}')
        except AttributeError:  # paho-mqtt < 2.0
            self.client = mqtt.Client(client_id=f'brone-gaze-eye-{os.getpid()}')
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)
        try:
            self.client.connect_async(self.mqtt_host, self.mqtt_port, 30)
            self.client.loop_start()
        except Exception as exc:
            self.get_logger().error(f'[GAZE-MQTT] MQTT connect to {self.mqtt_host} failed: {exc}')
        self.get_logger().info(
            f'[GAZE-MQTT] {source_desc} -> MQTT {self.mqtt_topic} '
            f'@ {rate_hz:.0f} Hz ({self.mqtt_host}:{self.mqtt_port}), '
            f'x in {"viewer" if self.invert_x else "robot"} perspective')

    def _on_connect(self, _client, _userdata, _flags, reason_code, _properties=None):
        self._mqtt_connected = True
        self.get_logger().info(f'[GAZE-MQTT] MQTT connected ({reason_code}).')

    def _on_disconnect(self, _client, _userdata, *args):
        self._mqtt_connected = False
        self.get_logger().warn('[GAZE-MQTT] MQTT disconnected; retrying.')

    def target_callback(self, msg):
        if not msg.circles:
            return
        with self._lock:
            self.tracker.update(msg.circles[0].x, time.monotonic())

    def joint_callback(self, msg):
        try:
            pan = msg.position[list(msg.name).index('head_pan')]
        except (ValueError, IndexError):
            return  # this JointState has no head_pan
        with self._lock:
            self.tracker.update(pan_to_x(pan, self.pan_limit_rad), time.monotonic())

    def _tick(self):
        now = time.monotonic()
        with self._lock:
            x = self.tracker.value(now)
            has_target = self.tracker.has_target(now)
        if self.invert_x:
            x = -x
        if has_target != self._had_target:
            what = 'head_pan' if self.x_source == 'pan' else 'target'
            state = 'received' if has_target else 'lost -> x=0'
            self.get_logger().info(f'[GAZE-MQTT] {what} {state}')
            self._had_target = has_target
        if self.client is None or not self._mqtt_connected:
            return
        try:
            self.client.publish(self.mqtt_topic, EyeXTracker.payload(x), qos=0)
        except Exception as exc:
            self.get_logger().debug(f'[GAZE-MQTT] publish failed: {exc}')

    def destroy_node(self):
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass
        super().destroy_node()


def main(args=None):
    from rclpy.executors import ExternalShutdownException
    rclpy.init(args=args)
    node = GazeMqttBridgeNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):  # Ctrl+C / SIGTERM
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
