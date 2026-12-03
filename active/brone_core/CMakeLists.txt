cmake_minimum_required(VERSION 3.8)
project(brone_core)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# find dependencies
find_package(ament_cmake REQUIRED)
# uncomment the following section in order to fill in
# further dependencies manually.
# find_package(<dependency> REQUIRED)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  # the following line skips the linter which checks for copyrights
  # comment the line when a copyright and license is added to all source files
  set(ament_cmake_copyright_FOUND TRUE)
  # the following line skips cpplint (only works in a git repo)
  # comment the line when this package is in a git repo and when
  # a copyright and license is added to all source files
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

install(PROGRAMS
  # Core BOS Nodes (dijalankan via ros2 run brone_core <node>)
  scripts/state_machine_node.py
  scripts/cli_command_node.py
  scripts/brone_talk_monitor.py
  # MQTT brone-talk -> ROS (/brone/talk/*), untuk mode talkgaze
  scripts/talk_bridge_node.py
  # ROS -> MQTT robot/gaze {"type": "gaze", "x"} untuk pupil GUI wajah (Jetson)
  scripts/gaze_mqtt_bridge_node.py
  # NOTE: brone_gaze_node.py dijalankan MANUAL oleh operator,
  #       tidak melalui BOS CLI. Tetap diinstall untuk kemudahan akses.
  scripts/brone_gaze_node.py
  DESTINATION lib/${PROJECT_NAME}
)
# Modul pure-Python yang di-import brone_gaze_node.py (motion_profile=smooth);
# harus satu folder dengan node supaya `import head_motion` jalan.
install(FILES
  scripts/head_motion.py
  # Pemilihan target + hysteresis (hysteresis_enabled, default mati)
  scripts/target_selector.py
  scripts/audio_search.py
  DESTINATION lib/${PROJECT_NAME}
)
ament_package()
