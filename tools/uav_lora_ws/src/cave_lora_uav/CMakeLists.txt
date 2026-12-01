cmake_minimum_required(VERSION 3.0.2)
project(cave_lora_uav)

find_package(catkin REQUIRED COMPONENTS
  message_generation
  rospy
  std_msgs
  esp_nodes
)

add_message_files(
  FILES
  RiskAlert.msg
)

generate_messages(
  DEPENDENCIES
  std_msgs
)

catkin_package(
  CATKIN_DEPENDS message_runtime rospy std_msgs esp_nodes
)

catkin_install_python(
  PROGRAMS
    scripts/uav_lora_node.py
    scripts/check_lora_hardware.py
    scripts/simulate_serial_test.py
    scripts/uav_gateway_bridge.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)
