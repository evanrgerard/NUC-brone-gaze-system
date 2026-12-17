#!/home/brone/brone/07_shared/ros_venv/bin/python3
"""Decode /image_raw/compressed (JPEG from Jetson D455) to local /image_raw."""

import signal
import sys
import time
from typing import Optional

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage, Image


def decode_compressed_image(data) -> Optional[np.ndarray]:
    """Decode JPEG/PNG compressed bytes into a BGR OpenCV image, or None if invalid."""
    if not data:
        return None
    buf = np.frombuffer(bytes(data), dtype=np.uint8)
    if buf.size == 0:
        return None
    frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        return None
    return frame


class CompressedImageRelayNode(Node):
    """Lightweight opt-in bridge: /image_raw/compressed -> /image_raw."""

    def __init__(self):
        super().__init__('compressed_image_relay')
        self.declare_parameter('input_topic', '/image_raw/compressed')
        self.declare_parameter('output_topic', '/image_raw')

        in_topic = str(self.get_parameter('input_topic').value)
        out_topic = str(self.get_parameter('output_topic').value)

        cam_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
        )
        self.bridge = CvBridge()
        self._last_warn_t = 0.0
        self.pub = self.create_publisher(Image, out_topic, cam_qos)
        self.sub = self.create_subscription(
            CompressedImage, in_topic, self._on_compressed, cam_qos
        )
        self.get_logger().info(
            f'CompressedImageRelay aktif: {in_topic} -> {out_topic} (BEST_EFFORT depth=1)'
        )

    def _on_compressed(self, msg: CompressedImage):
        frame = decode_compressed_image(msg.data)
        if frame is None:
            now = time.monotonic()
            if now - self._last_warn_t >= 5.0:
                self._last_warn_t = now
                self.get_logger().warn('Gagal decode frame CompressedImage (kosong/korup)')
            return
        out_msg = self.bridge.cv2_to_imgmsg(frame, encoding='bgr8')
        out_msg.header = msg.header
        self.pub.publish(out_msg)


def main(args=None):
    def _sig_handler(signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _sig_handler)
    signal.signal(signal.SIGINT, _sig_handler)

    rclpy.init(args=args)
    node = CompressedImageRelayNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
