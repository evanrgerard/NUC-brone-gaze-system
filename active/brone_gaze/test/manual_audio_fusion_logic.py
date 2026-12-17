#!/usr/bin/env python3
"""Minimal, standalone test: observes whether real /audio/cue data would be
classified MATCHED (reinforces an already-visible person's speech_status) or
UNMATCHED (would trigger pan_search_toward_audio()) -- using the exact same
matching rule brone_gaze_node.py / algo_gaze/main.py use -- but only PRINTS
the decision instead of acting on it.

No camera, no vision, no op3_manager, no servos, no sudo needed. This tests
only the fusion/decision logic against real mic data, decoupled entirely
from anything requiring the Dynamixel bus.

Run directly, no colcon build needed:
    source /opt/ros/jazzy/setup.bash
    source ~/brone/03_gaze/gaze_ws/install/setup.bash
    python3 ~/brone/03_gaze/gaze_ws/src/brone_gaze/test/manual_audio_fusion_logic.py

Needs, running in another terminal: real_mic_array_node + gcc_phat_node
(publishing real /audio/cue). Does NOT need: op3_manager, usb_cam,
brone_gaze_node.py, brone_main_ws sourced, sudo.

By default KNOWN_PERSON_AZIMUTHS_DEG is empty, which is the realistic case
right now since no real vision pipeline is running alongside this test --
every speech frame will therefore classify UNMATCHED, exactly the condition
that triggers the reactive pan-search in the real system. Edit the list
below to simulate one or more visible people at specific azimuths (degrees,
same convention as direction_deg: 0=front, negative=left, positive=right)
to see the MATCHED case too.
"""
import rclpy
from rclpy.node import Node

from audio_gaze_msgs.msg import AudioCue

AUDIO_MATCH_TOLERANCE_DEG = 15.0   # same default as brone_gaze_node.py

KNOWN_PERSON_AZIMUTHS_DEG = []     # e.g. [0.0, -30.0] to simulate two visible people


def wrap180(deg):
    return (deg + 180.0) % 360.0 - 180.0


class AudioFusionLogicTest(Node):

    def __init__(self):
        super().__init__('audio_fusion_logic_test')
        self.create_subscription(AudioCue, '/audio/cue', self._on_cue, 10)
        self.get_logger().info(
            'Audio fusion-logic test running -- no camera, no servos, no '
            'op3_manager needed. Talk near the mic and watch the '
            'MATCHED/UNMATCHED classification below.')
        if not KNOWN_PERSON_AZIMUTHS_DEG:
            self.get_logger().info(
                'KNOWN_PERSON_AZIMUTHS_DEG is empty -- every speech frame '
                'will classify UNMATCHED (the audio-search trigger '
                'condition), since there is no real vision pipeline here.')

    def _on_cue(self, msg: AudioCue):
        if not msg.is_speech:
            return

        matched = any(
            abs(wrap180(az - msg.direction_deg)) <= AUDIO_MATCH_TOLERANCE_DEG
            for az in KNOWN_PERSON_AZIMUTHS_DEG
        )

        if matched:
            self.get_logger().info(
                f'[MATCHED]   dir={msg.direction_deg:+.1f}deg conf={msg.confidence:.2f} '
                '-> would reinforce an existing visible person\'s speech_status.')
        else:
            target_pan_deg = -msg.direction_deg
            self.get_logger().info(
                f'[UNMATCHED] dir={msg.direction_deg:+.1f}deg conf={msg.confidence:.2f} '
                f'-> would trigger pan_search_toward_audio() toward {target_pan_deg:+.1f}deg pan.')


def main():
    rclpy.init()
    node = AudioFusionLogicTest()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
