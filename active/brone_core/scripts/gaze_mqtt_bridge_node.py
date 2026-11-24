#!/usr/bin/env python3
"""
=============================================================================
  BRONE Gaze MQTT Bridge Node — ROS 2 -> MQTT (face GUI pupils)
=============================================================================
  Shares ONE value with the face GUI on the Jetson: the horizontal position
  of the gaze target's face in the camera image. Mapping it to pupils
  (mirroring, pupil range, smoothing, which display modes use it) is owned
  by the GUI team, so this node sends the raw value only.

  Subscribe (ROS):
    /ball_detector_node/circle_set  (op3_ball_detector_msgs/CircleSetStamped)
        brone_gaze_node publishes the target's smoothed face centre here,
        circles[0].x in -1..1 (-1 = left image edge, 0 = image centre,
        +1 = right image edge, camera view, NOT mirrored). Only published
        while a target is tracked.

  Publish (MQTT, broker default 192.168.100.2:1883):
    robot/gaze/eye   {"type": "gaze", "x": <float, -1..1, 3 decimals>}
        at rate_hz, continuously. x = 0.0 when there is no fresh target
        (no target for target_timeout_sec), i.e. "look straight ahead".

  The gaze node is not modified and stays ROS-only. MQTT publishing is
  best-effort: a broker outage never blocks anything.

  Parameters:
    mqtt_host (str, default env BRONE_MQTT_BROKER or 192.168.100.2)
    mqtt_port (int, default 1883)
    mqtt_topic (str, default 'robot/gaze/eye')
    rate_hz (float, default 15.0)
    target_timeout_sec (float, default 0.5)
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
except ImportError:  # pragma: no cover
    rclpy = None
    Node = object
    CircleSetStamped = None

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None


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
        return json.dumps({'type': 'gaze', 'x': round(float(x), 3)})


class GazeMqttBridgeNode(Node):

    def __init__(self):
        super().__init__('gaze_mqtt_bridge_node')

        self.declare_parameter('mqtt_host', os.getenv('BRONE_MQTT_BROKER', '192.168.100.2'))
        self.declare_parameter('mqtt_port', int(os.getenv('BRONE_MQTT_PORT', '1883')))
        self.declare_parameter('mqtt_topic', 'robot/gaze/eye')
        self.declare_parameter('rate_hz', 15.0)
        self.declare_parameter('target_timeout_sec', 0.5)

        self.mqtt_host = self.get_parameter('mqtt_host').value
        self.mqtt_port = int(self.get_parameter('mqtt_port').value)
        self.mqtt_topic = self.get_parameter('mqtt_topic').value
        rate_hz = float(self.get_parameter('rate_hz').value)

        self.tracker = EyeXTracker(self.get_parameter('target_timeout_sec').value)
        self._lock = threading.Lock()
        self._mqtt_connected = False
        self._had_target = None

        self.create_subscription(
            CircleSetStamped, '/ball_detector_node/circle_set', self.target_callback, 10)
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
            f'[GAZE-MQTT] /ball_detector_node/circle_set x -> MQTT {self.mqtt_topic} '
            f'@ {rate_hz:.0f} Hz ({self.mqtt_host}:{self.mqtt_port})')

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

    def _tick(self):
        now = time.monotonic()
        with self._lock:
            x = self.tracker.value(now)
            has_target = self.tracker.has_target(now)
        if has_target != self._had_target:
            self.get_logger().info(f'[GAZE-MQTT] target {"tracked" if has_target else "lost -> x=0"}')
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
