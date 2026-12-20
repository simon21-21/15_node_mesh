#!/usr/bin/env bash
# UGV joint inspection launcher (E290 N16 LoRa receiver + TPSegFormer segmentation + UGV mission).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
FRONTEND_URL="${FRONTEND_URL:-http://100.95.43.108:8790}"
SEG_DIR="${SEG_DIR:-$HOME/tpsegformer_drone_20261201}"
LORA_PORT="${LORA_PORT:-auto}"
ASSIGNED_NODES="${ASSIGNED_NODES:-6,7,8,9}"
CONFIG_FILE="${CONFIG_FILE:-$ROOT_DIR/config/ugv_targets_template.json}"
LOG_DIR="${LOG_DIR:-$HOME/ugv_inspection_logs/$(date +%Y%m%d_%H%M%S)}"
mkdir -p "$LOG_DIR"

source /opt/ros/noetic/setup.bash
if [ -f "$HOME/cave_lora_ws/devel/setup.bash" ]; then
  source "$HOME/cave_lora_ws/devel/setup.bash"
fi

echo "[UGV] Log dir: $LOG_DIR"
echo "[UGV] Frontend URL: $FRONTEND_URL | Assigned nodes: $ASSIGNED_NODES"

# 1. Start passive LoRa risk receiver (Node N16) in UGV mode
nohup python3 "$HOME/cave_lora_ws/src/cave_lora_uav/scripts/uav_lora_node.py" \
  --platform ugv \
  --assigned-nodes "$ASSIGNED_NODES" \
  --port "$LORA_PORT" \
  --log-dir "$LOG_DIR/lora" \
  >"$LOG_DIR/lora_ugv.log" 2>&1 &
echo $! >"$LOG_DIR/lora_ugv.pid"

# 2. Start identical TPSegFormer on-demand segmentation & Wi-Fi store-and-forward uploader
nohup python3 "$ROOT_DIR/scripts/hover_seg_uploader.py" \
  --vehicle-id UGV-01 \
  --port 8091 \
  --seg-dir "$SEG_DIR" \
  --mission-dir "$LOG_DIR" \
  --frontend-url "$FRONTEND_URL" \
  --pose-topic /odom \
  --fallback-pose-topic /Odometry \
  >"$LOG_DIR/seg_ugv.log" 2>&1 &
echo $! >"$LOG_DIR/seg_ugv.pid"

sleep 2
echo "[UGV] Waiting for LoRa high-risk trigger + ground /start unlock on :8096 (nodes [$ASSIGNED_NODES])..."
python3 "$ROOT_DIR/scripts/ugv_inspection_mission.py" \
  --config "$CONFIG_FILE" \
  --wait-lora \
  --wait-command \
  --cmd-port 8096 \
  --seg-url http://127.0.0.1:8091 \
  --mission-dir "$LOG_DIR" \
  "$@"
