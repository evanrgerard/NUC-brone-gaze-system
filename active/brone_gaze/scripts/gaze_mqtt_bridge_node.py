#!/home/brone/brone/07_shared/ros_venv/bin/python3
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
    publish_context (bool, default false) -- also publish a "who is in front
        of the robot" summary (see ContextRelay) to MQTT context_topic, for
        decision makers outside ROS (brone-talk once it subscribes; see
        docs/GAZE_CONTEXT_CONTRACT.md). Off by default: the GUI contract on
        robot/gaze stays unchanged.
    context_topic (str, default 'robot/gaze/context')
    context_rate_hz (float, default 2.0) -- heartbeat; changes in presence,
        target or speaking are sent at once (at most every 0.1 s)
    context_timeout_sec (float, default 1.5) -- an input older than this
        counts as absent (gaze node stopped, nodding pause, no target)
    context_file (str, default '') -- with publish_context, also write the
        same JSON (same timing) to this local file, replaced atomically, for a
        reader on the same machine that does not want to depend on the broker.
        Suggested: /run/user/1000/brone/gaze_context.json (RAM). Works even
        when MQTT is down. The file is removed when the node stops cleanly;
        readers must still check 'ts' (a crash leaves the last message).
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


def write_json_atomic(path, obj):
    """Write obj as JSON to path so a reader never sees a half-written file
    (temp file in the same directory, then rename)."""
    d = os.path.dirname(path) or '.'
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f'.{os.path.basename(path)}.{os.getpid()}.tmp')
    with open(tmp, 'w') as f:
        json.dump(obj, f)
    os.replace(tmp, path)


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


class ContextRelay:
    """Pure logic: combine what the gaze system already publishes into one
    robot/gaze/context payload, and decide when to send it. Times are
    monotonic seconds. brone_gaze_node is NOT modified; inputs:
      target    /ball_detector_node/circle_set x   (only while a target is tracked)
      bearing   /gaze/target_bearing (deg)          (idem)
      talk      /brone/talk/speaking, /brone/talk/active (talk_bridge_node)
      audio     /audio/cue is_speech (gcc_phat_node)
      people    /experiment/gaze_metrics participants (only while recording)
    Every input goes stale after timeout_sec and then counts as absent/false."""

    KEYS = ('present', 'n_people', 'robot_speaking', 'conversation_active', 'human_speaking')

    def __init__(self, rate_hz=2.0, timeout_sec=1.5, min_interval_sec=0.1):
        self.period = 1.0 / max(float(rate_hz), 0.1)
        self.timeout_sec = float(timeout_sec)
        self.min_interval_sec = float(min_interval_sec)
        self._v = {}   # name -> (value, time)
        self._last_sent = None
        self._last_sent_time = None

    def update(self, name, value, now):
        self._v[name] = (value, now)

    def _get(self, name, now, default=None):
        v = self._v.get(name)
        if v is None or now - v[1] > self.timeout_sec:
            return default
        return v[0]

    def payload(self, now):
        x = self._get('target_x', now)
        target = None
        if x is not None:
            az = self._get('bearing', now)
            target = {'x': round(float(x), 3),
                      'azimuth_deg': round(float(az), 1) if az is not None else None}
        n = self._get('n_people', now)
        robot_speaking = bool(self._get('talk_speaking', now, False))
        return {
            'type': 'gaze_context',
            'present': target is not None,
            'n_people': int(n) if n is not None else None,
            'target': target,
            'robot_speaking': robot_speaking,
            'conversation_active': bool(self._get('talk_active', now, False)),
            # VAD hears speech that is not the robot's own TTS
            'human_speaking': bool(self._get('audio_speech', now, False)) and not robot_speaking,
        }

    @classmethod
    def _key(cls, p):
        return tuple(p[k] for k in cls.KEYS)

    def due(self, now):
        """Payload to send now, or None: at once on a change of presence,
        people count or speaking flags (at most every min_interval_sec),
        otherwise as a heartbeat every 1/rate_hz."""
        if self._last_sent_time is not None and now - self._last_sent_time < self.min_interval_sec - 1e-9:
            return None
        p = self.payload(now)
        changed = self._last_sent is None or self._key(p) != self._key(self._last_sent)
        if changed or now - self._last_sent_time >= self.period - 1e-9:
            self._last_sent, self._last_sent_time = p, now
            return p
        return None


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
        self.declare_parameter('publish_context', False)
        self.declare_parameter('context_topic', 'robot/gaze/context')
        self.declare_parameter('context_rate_hz', 2.0)
        self.declare_parameter('context_timeout_sec', 1.5)
        self.declare_parameter('context_file', '')

        self.mqtt_host = self.get_parameter('mqtt_host').value
        self.mqtt_port = int(self.get_parameter('mqtt_port').value)
        self.mqtt_topic = self.get_parameter('mqtt_topic').value
        rate_hz = float(self.get_parameter('rate_hz').value)
        self.x_source = str(self.get_parameter('x_source').value)
        self.pan_limit_rad = float(self.get_parameter('pan_limit_rad').value)
        self.invert_x = bool(self.get_parameter('invert_x').value)
        self.publish_context = bool(self.get_parameter('publish_context').value)
        self.context_topic = str(self.get_parameter('context_topic').value)
        self.context_file = str(self.get_parameter('context_file').value).strip()
        self._context_file_err = False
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

        self.declare_parameter('stable_topic', 'robot/gaze/stable')
        self.stable_topic = str(self.get_parameter('stable_topic').value)
        from std_msgs.msg import String as StdString
        self.create_subscription(
            StdString, '/brone/gaze/stable_target', self._stable_callback, 10)

        self.ctx_relay = None
        if self.publish_context:
            self._setup_context()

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
            f'x in {"viewer" if self.invert_x else "robot"} perspective'
            + (f'; context -> {self.context_topic}' if self.publish_context else '')
            + (f' + file {self.context_file}'
               if self.publish_context and self.context_file else ''))
        if self.context_file and not self.publish_context:
            self.get_logger().warn('[GAZE-MQTT] context_file is set but publish_context is '
                                   'false -> no file written.')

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

    def _setup_context(self):
        from std_msgs.msg import Bool, Float32, String
        self.ctx_relay = ContextRelay(self.get_parameter('context_rate_hz').value,
                                    self.get_parameter('context_timeout_sec').value)

        def put(name, fn):
            def cb(msg):
                try:
                    value = fn(msg)
                except Exception:
                    return
                if value is None:
                    return
                with self._lock:
                    self.ctx_relay.update(name, value, time.monotonic())
            return cb

        self.create_subscription(CircleSetStamped, '/ball_detector_node/circle_set',
                                 put('target_x', lambda m: m.circles[0].x if m.circles else None), 10)
        self.create_subscription(Float32, '/gaze/target_bearing', put('bearing', lambda m: m.data), 10)
        self.create_subscription(Bool, '/brone/talk/speaking', put('talk_speaking', lambda m: m.data), 10)
        self.create_subscription(Bool, '/brone/talk/active', put('talk_active', lambda m: m.data), 10)
        self.create_subscription(String, '/experiment/gaze_metrics',
                                 put('n_people', lambda m: len(json.loads(m.data)['participants'])), 10)
        try:
            from audio_gaze_msgs.msg import AudioCue
            self.create_subscription(AudioCue, '/audio/cue', put('audio_speech', lambda m: m.is_speech), 10)
        except ImportError:
            self.get_logger().warn('[GAZE-MQTT] audio_gaze_msgs not found: human_speaking stays false.')
        self.create_timer(0.1, self._context_tick)

    def _context_tick(self):
        with self._lock:
            p = self.ctx_relay.due(time.monotonic())
        if p is None:
            return
        p['ts'] = round(time.time(), 3)
        if self.context_file:
            try:
                write_json_atomic(self.context_file, p)
                self._context_file_err = False
            except Exception as exc:
                if not self._context_file_err:
                    self.get_logger().error(
                        f'[GAZE-MQTT] context_file write failed: {exc}')
                self._context_file_err = True
        if self.client is None or not self._mqtt_connected:
            return
        try:
            self.client.publish(self.context_topic, json.dumps(p), qos=0)
        except Exception as exc:
            self.get_logger().debug(f'[GAZE-MQTT] context publish failed: {exc}')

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

    def _stable_callback(self, msg):
        if self.client is None or not self._mqtt_connected:
            return
        try:
            self.client.publish(self.stable_topic, msg.data, qos=1)
        except Exception as exc:
            self.get_logger().debug(f'[GAZE-MQTT] stable publish failed: {exc}')

    def destroy_node(self):
        if self.publish_context and self.context_file:
            try:
                os.remove(self.context_file)
            except OSError:
                pass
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
