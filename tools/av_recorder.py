#!/usr/bin/env python3
"""Record what the robot sees (gaze overlay) as MP4, in real time, for one run.

    python3 av_recorder.py --out <run_dir> [--fps 10] [--topic /gaze_model/annotated_image]

Writes in <run_dir>:
  video_gaze.mp4          H.264, --fps frames per second of WALL time. The gaze node
                          publishes ~6-8 annotated frames/s; between two frames the
                          last one is repeated, so the video plays in real time and
                          lines up with events.csv / the bag.
  video_gaze_frames.csv   frame_index, epoch_sec, new (1 = a fresh frame from the topic)
  events.csv              appends "video_start" / "video_end" (same clock as the run)

Stop with Ctrl+C / SIGINT (run_partA_auto.sh and brone_session.sh do that).
Needs ffmpeg and numpy only (no cv_bridge/OpenCV: on the NUC the system
cv_bridge + pip OpenCV combination segfaults). Started only with --rekam-av, so SA1/SA7 resource runs are not affected.
"""
import argparse
import csv
import os
import signal
import subprocess
import sys
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image


def to_bgr(msg):
    """sensor_msgs/Image (bgr8/rgb8/mono8) -> HxWx3 uint8 BGR, without cv_bridge."""
    h, w, step = msg.height, msg.width, msg.step
    buf = np.frombuffer(msg.data, dtype=np.uint8).reshape(h, step)
    if msg.encoding in ('bgr8', 'rgb8'):
        img = buf[:, :w * 3].reshape(h, w, 3)
        return np.ascontiguousarray(img[:, :, ::-1] if msg.encoding == 'rgb8' else img)
    if msg.encoding == 'mono8':
        return np.ascontiguousarray(np.repeat(buf[:, :w, None], 3, axis=2))
    raise ValueError(f'unsupported encoding {msg.encoding}')


class AvRecorder(Node):
    def __init__(self, out_dir, fps, topic):
        super().__init__('av_recorder')
        self.out_dir, self.fps = out_dir, fps
        self.latest, self.fresh = None, False
        self.ff = None
        self.n = 0
        self.frames = open(os.path.join(out_dir, 'video_gaze_frames.csv'), 'w', newline='')
        self.fw = csv.writer(self.frames)
        self.fw.writerow(['frame_index', 'epoch_sec', 'new'])
        # BEST_EFFORT + VOLATILE, depth 1: never push back on the gaze node. A
        # RELIABLE subscriber stalled its image publisher (gaze stopped processing
        # a few seconds after start and /experiment/gaze_metrics stayed empty).
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.VOLATILE,
                         reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Image, topic, self.on_image, qos)
        self.create_timer(1.0 / fps, self.tick)
        self.get_logger().info(f'recording {topic} -> {out_dir}/video_gaze.mp4 at {fps} fps')

    def event(self, name):
        with open(os.path.join(self.out_dir, 'events.csv'), 'a') as f:
            f.write(f'{time.time():.4f},{name}\n')

    def on_image(self, msg):
        try:
            self.latest = to_bgr(msg)
            self.fresh = True
        except Exception as e:  # keep recording; a bad frame is not fatal
            self.get_logger().warn(f'bad frame: {e}')

    def tick(self):
        if self.latest is None:
            return
        if self.ff is None:
            h, w = self.latest.shape[:2]
            self.ff = subprocess.Popen(
                ['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                 '-s', f'{w}x{h}', '-r', str(self.fps), '-i', '-',
                 '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
                 os.path.join(self.out_dir, 'video_gaze.mp4')],
                stdin=subprocess.PIPE)
            self.event('video_start')
        try:
            self.ff.stdin.write(self.latest.tobytes())
        except BrokenPipeError:
            return
        self.fw.writerow([self.n, f'{time.time():.4f}', int(self.fresh)])
        self.n += 1
        self.fresh = False

    def close(self):
        if self.ff:
            self.event('video_end')
            self.ff.stdin.close()
            self.ff.wait(timeout=30)
        self.frames.close()
        print(f'av_recorder: {self.n} frames written', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--fps', type=float, default=10.0)
    ap.add_argument('--topic', default='/gaze_model/annotated_image')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rclpy.init()
    node = AvRecorder(a.out, a.fps, a.topic)
    stop = {'now': False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(now=True))
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    try:
        while rclpy.ok() and not stop['now']:
            rclpy.spin_once(node, timeout_sec=0.05)
    finally:
        node.close()
        node.destroy_node()
        rclpy.try_shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
