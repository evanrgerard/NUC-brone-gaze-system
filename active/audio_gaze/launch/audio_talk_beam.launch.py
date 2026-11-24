"""Real mic pipeline + beam output for brone-talk (mode talkgaze, Fase 2/3).

Same as audio_gcc_phat_real.launch.py, plus beam_to_pipewire_node, which
publishes the beam as the PipeWire source "brone-mic-beam" that brone-talk
reads (systemd drop-in BRONE_INPUT_PIPEWIRE_NODE=brone-mic-beam).

    ros2 launch audio_gaze audio_talk_beam.launch.py               # steer at DoA
    ros2 launch audio_gaze audio_talk_beam.launch.py steer_source:=target

steer_source:=target needs brone_gaze_node running (it publishes
/gaze/target_bearing). Prerequisites and checks: docs/TALK_GAZE_INTEGRATION.md.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    params_yaml = os.path.join(
        get_package_share_directory('audio_gaze'), 'config', 'real_audio_params.yaml')
    steer = LaunchConfiguration('steer_source')

    return LaunchDescription([
        DeclareLaunchArgument('steer_source', default_value='doa',
                              description="'doa' or 'target' (gaze target bearing)"),
        Node(package='audio_gaze', executable='real_mic_array_node',
             name='real_mic_array_node', output='screen', parameters=[params_yaml]),
        Node(package='audio_gaze', executable='gcc_phat_node',
             name='gcc_phat_node', output='screen',
             parameters=[params_yaml, {'publish_beamformed_audio': True,
                                       'steer_source': steer}]),
        Node(package='audio_gaze', executable='beam_to_pipewire_node',
             name='beam_to_pipewire_node', output='screen', parameters=[params_yaml]),
    ])
