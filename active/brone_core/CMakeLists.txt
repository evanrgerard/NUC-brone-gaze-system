cmake_minimum_required(VERSION 3.8)
project(brone_core)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  set(ament_cmake_copyright_FOUND TRUE)
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

install(PROGRAMS
  # Core BOS Nodes
  scripts/state_machine_node.py
  scripts/cli_command_node.py
  scripts/brone_talk_monitor.py
  # Compatibility forwarders -> brone_gaze (keeps `ros2 run brone_core <gaze_node>` working)
  compat/brone_gaze_node.py
  compat/brone_gaze_made_node.py
  compat/talk_bridge_node.py
  compat/gaze_mqtt_bridge_node.py
  DESTINATION lib/${PROJECT_NAME}
)

ament_package()
