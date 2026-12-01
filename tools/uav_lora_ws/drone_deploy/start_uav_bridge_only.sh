#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/noetic/setup.bash
source /home/nvidia/cave_lora_ws/devel/setup.bash
exec /usr/bin/python3 /home/nvidia/cave_lora_ws/src/cave_lora_uav/scripts/uav_gateway_bridge.py   --bind 0.0.0.0 --port 8090 "$@"
