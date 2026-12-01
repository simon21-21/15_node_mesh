#!/usr/bin/env bash
set -e
source /opt/ros/noetic/setup.bash
source /home/nvidia/cave_lora_ws/devel/setup.bash
exec roslaunch cave_lora_uav uav_lora.launch "$@"
