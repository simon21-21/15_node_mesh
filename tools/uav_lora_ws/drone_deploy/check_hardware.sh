#!/usr/bin/env bash
set -e
exec python3 /home/nvidia/cave_lora_ws/src/cave_lora_uav/scripts/check_lora_hardware.py "$@"
