#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/noetic/setup.bash
source /home/nvidia/cave_lora_ws/devel/setup.bash

USE_FRONT=0
BRIDGE_ARGS=()
for arg in "$@"; do
  if [ "$arg" = "--front" ]; then
    USE_FRONT=1
  else
    BRIDGE_ARGS+=("$arg")
  fi
done

CAM_PID=""
cleanup() {
  if [ -n "$CAM_PID" ] && kill -0 "$CAM_PID" 2>/dev/null; then
    kill "$CAM_PID" 2>/dev/null || true
    wait "$CAM_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

if [ "$USE_FRONT" -eq 1 ]; then
  echo "[UAV] Starting D435i front camera segmentation on :8000..."
  bash /home/nvidia/tpsegformer_drone_20261201/live_front.sh --no-display &
  CAM_PID=$!
  SEG_URL="http://127.0.0.1:8000"
else
  echo "[UAV] Starting USB camera segmentation on :8080..."
  bash /home/nvidia/tpsegformer_drone_20261201/live.sh --no-display --http-port 8080 --bind 0.0.0.0 &
  CAM_PID=$!
  SEG_URL="http://127.0.0.1:8080"
fi

echo "[UAV] Starting UAV Gateway Bridge on :8090 (seg=$SEG_URL)..."
/usr/bin/python3 /home/nvidia/cave_lora_ws/src/cave_lora_uav/scripts/uav_gateway_bridge.py   --bind 0.0.0.0 --port 8090 --seg-url "$SEG_URL" "${BRIDGE_ARGS[@]}"
