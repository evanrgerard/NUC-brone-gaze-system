#!/home/brone/brone/07_shared/ros_venv/bin/python3
"""
=============================================================================
  BRONE Talk Bridge Node — MQTT (brone-talk.service) -> ROS 2
=============================================================================
  brone-talk.service (repo brone-talk-nuc, kodenya DIKUNCI) tidak punya
  dependensi ROS; ia hanya mem-publish telemetri ke broker MQTT di Jetson.
  Node ini satu-satunya penerjemah telemetri itu ke ROS, supaya node gaze /
  audio tetap murni ROS dan sinyal talk ikut terekam di rosbag.

  Subscribe (MQTT, broker default 192.168.100.2:1883):
    robot/expression    {"expression": "speaking", "duration": N}  -> robot MULAI bicara
                        {"expression": "<lain>"}                    -> robot selesai bicara
    robot/voice_stage   {"stage": "tts", "state": "done"}           -> robot selesai bicara
                        {"stage": "error", "state": "tts"}          -> TTS gagal (selesai)
                        {"stage": "idle", "state": "active"|"standby"|"stopped"}
    robot/voice_status  (diteruskan apa adanya ke /brone/talk/state)

  Publish (ROS):
    /brone/talk/speaking  std_msgs/Bool   true selama speaker robot berbunyi
                                          (+ ekor gema echo_tail_sec)
    /brone/talk/active    std_msgs/Bool   true saat percakapan aktif (setelah wake word)
    /brone/talk/state     std_msgs/String JSON mentah tiap event MQTT (untuk rosbag)

  /brone/talk/speaking dan /brone/talk/active dikirim ulang sebagai heartbeat
  (heartbeat_hz). Konsumen WAJIB menganggap nilai basi (> ~1 s) sebagai
  false, supaya bridge yang mati tidak membuat audio terkunci "bisu".

  Parameter:
    mqtt_host (str, default env BRONE_MQTT_BROKER atau 192.168.100.2)
    mqtt_port (int, default 1883)
    echo_tail_sec (float, default 0.3)  -- tetap "speaking" sebentar setelah
        TTS selesai: gema ruangan + latensi buffer speaker.
    speaking_margin_sec (float, default 1.0) -- pengaman: kalau tts/done tidak
        pernah datang, speaking berakhir di duration + margin.
    max_speaking_sec (float, default 30.0) -- batas atas satu jendela speaking.
    heartbeat_hz (float, default 5.0)
=============================================================================
"""

import json
import os
import threading
import time

try:  # ROS/paho hanya dibutuhkan saat node dijalankan, bukan untuk unit test
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, DurabilityPolicy
    from std_msgs.msg import Bool, String
except ImportError:  # pragma: no cover
    rclpy = None
    Node = object

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None


TOPIC_EXPRESSION = 'robot/expression'
TOPIC_VOICE_STAGE = 'robot/voice_stage'
TOPIC_VOICE_STATUS = 'robot/voice_status'


class TalkStateTracker:
    """Logika murni (tanpa ROS/MQTT): dari event telemetri brone-talk ke
    status `speaking` dan `active`. Semua waktu dalam detik monotonic."""

    def __init__(self, echo_tail_sec=0.3, speaking_margin_sec=1.0, max_speaking_sec=30.0):
        self.echo_tail_sec = float(echo_tail_sec)
        self.speaking_margin_sec = float(speaking_margin_sec)
        self.max_speaking_sec = float(max_speaking_sec)
        self._speaking_until = 0.0   # speaking = now < _speaking_until
        self._playing = False        # di antara "speaking" dan tts/done
        self.active = False

    def on_message(self, topic, payload, now):
        if not isinstance(payload, dict):
            return
        if topic == TOPIC_EXPRESSION:
            if payload.get('expression') == 'speaking':
                # brone-talk SELALU menyertakan duration. "speaking" tanpa
                # duration datang dari mode expression manual state_machine
                # (set_face), bukan dari speaker -> abaikan.
                try:
                    span = float(payload['duration']) + self.speaking_margin_sec
                except (KeyError, TypeError, ValueError):
                    return
                self._playing = True
                self._speaking_until = now + min(span, self.max_speaking_sec)
            elif self._playing:
                self._end_playback(now)
        elif topic == TOPIC_VOICE_STAGE:
            stage, state = payload.get('stage'), payload.get('state')
            if (stage == 'tts' and state == 'done') or (stage == 'error' and state == 'tts'):
                self._end_playback(now)
            elif stage == 'idle':
                if state == 'active':
                    self.active = True
                elif state in ('standby', 'stopped'):
                    self.active = False
                    if state == 'stopped':
                        self._end_playback(now)

    def _end_playback(self, now):
        self._playing = False
        # Hanya memendekkan deadline, tidak pernah memperpanjang.
        self._speaking_until = min(self._speaking_until, now + self.echo_tail_sec)

    def speaking(self, now):
        return now < self._speaking_until


class TalkBridgeNode(Node):

    def __init__(self):
        super().__init__('talk_bridge_node')

        self.declare_parameter('mqtt_host', os.getenv('BRONE_MQTT_BROKER', '192.168.100.2'))
        self.declare_parameter('mqtt_port', int(os.getenv('BRONE_MQTT_PORT', '1883')))
        self.declare_parameter('echo_tail_sec', 0.3)
        self.declare_parameter('speaking_margin_sec', 1.0)
        self.declare_parameter('max_speaking_sec', 30.0)
        self.declare_parameter('heartbeat_hz', 5.0)

        self.mqtt_host = self.get_parameter('mqtt_host').value
        self.mqtt_port = int(self.get_parameter('mqtt_port').value)
        heartbeat_hz = float(self.get_parameter('heartbeat_hz').value)

        self.tracker = TalkStateTracker(
            echo_tail_sec=self.get_parameter('echo_tail_sec').value,
            speaking_margin_sec=self.get_parameter('speaking_margin_sec').value,
            max_speaking_sec=self.get_parameter('max_speaking_sec').value)
        self._lock = threading.Lock()
        self._last_speaking = None
        self._last_active = None
        self._mqtt_connected = False

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.speaking_pub = self.create_publisher(Bool, '/brone/talk/speaking', latched)
        self.active_pub = self.create_publisher(Bool, '/brone/talk/active', latched)
        self.state_pub = self.create_publisher(String, '/brone/talk/state', 50)

        self.timer = self.create_timer(1.0 / max(heartbeat_hz, 1.0), self._tick)

        if mqtt is None:
            self.get_logger().error(
                '[TALK-BRIDGE] paho-mqtt tidak terpasang (pip install paho-mqtt). '
                'Bridge hanya mem-publish false.')
            self.client = None
            return

        try:
            self.client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                                      client_id=f'brone-talk-bridge-{os.getpid()}')
        except AttributeError:  # paho-mqtt < 2.0
            self.client = mqtt.Client(client_id=f'brone-talk-bridge-{os.getpid()}')
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)
        try:
            self.client.connect_async(self.mqtt_host, self.mqtt_port, 30)
            self.client.loop_start()
        except Exception as exc:
            self.get_logger().error(f'[TALK-BRIDGE] Gagal konek MQTT {self.mqtt_host}: {exc}')
        self.get_logger().info(
            f'[TALK-BRIDGE] Menyambung ke MQTT {self.mqtt_host}:{self.mqtt_port} -> '
            '/brone/talk/speaking, /brone/talk/active, /brone/talk/state')

    # --- MQTT thread ---------------------------------------------------------
    def _on_connect(self, client, _userdata, _flags, reason_code, _properties=None):
        self._mqtt_connected = True
        client.subscribe([(TOPIC_EXPRESSION, 0), (TOPIC_VOICE_STAGE, 0), (TOPIC_VOICE_STATUS, 1)])
        self.get_logger().info(f'[TALK-BRIDGE] MQTT terhubung ({reason_code}).')

    def _on_disconnect(self, _client, _userdata, *args):
        self._mqtt_connected = False
        self.get_logger().warn('[TALK-BRIDGE] MQTT terputus; speaking/active dianggap false.')

    def _on_message(self, _client, _userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        with self._lock:
            self.tracker.on_message(msg.topic, payload, time.monotonic())
        out = String()
        out.data = json.dumps({'topic': msg.topic, 'payload': payload, 'ts': time.time()},
                              ensure_ascii=False)
        self.state_pub.publish(out)

    # --- ROS timer -----------------------------------------------------------
    def _tick(self):
        with self._lock:
            speaking = self.tracker.speaking(time.monotonic())
            active = self.tracker.active
        if not self._mqtt_connected:  # tanpa broker tidak ada info -> aman = false
            speaking = active = False
        self.speaking_pub.publish(Bool(data=bool(speaking)))
        self.active_pub.publish(Bool(data=bool(active)))
        if speaking != self._last_speaking:
            self.get_logger().info(f'[TALK-BRIDGE] speaking={speaking}')
            self._last_speaking = speaking
        if active != self._last_active:
            self.get_logger().info(f'[TALK-BRIDGE] active={active}')
            self._last_active = active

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
    node = TalkBridgeNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):  # Ctrl+C / SIGTERM
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
