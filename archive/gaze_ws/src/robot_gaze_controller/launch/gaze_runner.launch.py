from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node
from launch.conditions import IfCondition

def generate_launch_description():
    # Deklarasikan argumen 'model'
    model_arg = DeclareLaunchArgument(
        'model',
        default_value='linear',
        description="Pilih model yang akan dijalankan: 'linear' atau 'fuzzy'"
    )

    # Node linear, aktif jika LaunchConfiguration('model') == 'linear'
    linear_node = Node(
        package='robot_gaze_controller',
        executable='linear_node',
        name='linear_gaze_node',
        output='screen',
        condition=IfCondition(
            PythonExpression(["'", LaunchConfiguration('model'), "' == 'linear'"])
        )
    )

    # Node fuzzy, aktif jika LaunchConfiguration('model') == 'fuzzy'
    fuzzy_node = Node(
        package='robot_gaze_controller',
        executable='fuzzy_node',
        name='fuzzy_gaze_node',
        output='screen',
        condition=IfCondition(
            PythonExpression(["'", LaunchConfiguration('model'), "' == 'fuzzy'"])
        )
    )

    return LaunchDescription([
        model_arg,
        linear_node,
        fuzzy_node
    ])
