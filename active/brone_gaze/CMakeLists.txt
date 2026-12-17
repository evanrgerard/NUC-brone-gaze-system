cmake_minimum_required(VERSION 3.8)
project(brone_gaze)

find_package(ament_cmake REQUIRED)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  set(ament_cmake_copyright_FOUND TRUE)
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

install(PROGRAMS
  scripts/brone_gaze_node.py
  scripts/brone_gaze_made_node.py
  scripts/talk_bridge_node.py
  scripts/gaze_mqtt_bridge_node.py
  scripts/compressed_image_relay.py
  DESTINATION lib/${PROJECT_NAME}
)

# Modul pure-Python yang di-import brone_gaze_node.py (harus satu folder di lib/${PROJECT_NAME})
install(FILES
  scripts/head_motion.py
  scripts/target_selector.py
  scripts/audio_search.py
  DESTINATION lib/${PROJECT_NAME}
)

ament_package()
