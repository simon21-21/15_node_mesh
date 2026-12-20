#!/usr/bin/env bash
# Detached pure-LiDAR autonomous inspection flight launcher (Wi-Fi blackout immune).
#
# Starts:
#   1. roscore + Livox Mid-360 + D435i (realsense2_camera color-only 15fps) + MAVROS
#   2. lidar_navigation.launch (Faster-LIO + lidar_navigation guard + EGO-Planner)
#   3. hover_seg_uploader.py (:8090, on-demand TensorRT TPSegFormer + Wi-Fi store-and-forward queue)
#   4. lidar_inspection_mission.py (1..3 configurable targets -> hover seg -> return to start & AUTO.LAND)
#
# Usage:
#   lidar_inspection_flight.sh start [--targets 1,2,3] [--frontend-url http://<pc-ip>:8790] [--config PATH] [--dry-run]
#   lidar_inspection_flight.sh status
#   lidar_inspection_flight.sh stop
set -eo pipefail

ACTION="${1:-status}"
shift || true

PROJECT_ROOT="/home/nvidia/28com_uav_riskmap"
WS="$PROJECT_ROOT/riskmap_lio_ws"
STATE_DIR="/tmp/riskmap_inspection_flight"
FLIGHT_ROOT="$PROJECT_ROOT/logs/inspection_flights"
DEFAULT_CFG="$PROJECT_ROOT/src/riskmap_uav_experiment/config/inspection_targets.yaml"
REF_CFG="$PROJECT_ROOT/src/riskmap_uav_experiment/config/inspection_targets_ref_20261209.yaml"
PRIOR_MAP="$PROJECT_ROOT/src/riskmap_uav_experiment/config/prior_maps/prior_map_20261209.npz"
LOCALIZER="$PROJECT_ROOT/src/riskmap_uav_experiment/scripts/localize_start_against_prior.py"
UPLOADER="$PROJECT_ROOT/src/cave_lora_uav/scripts/hover_seg_uploader.py"
MISSION="$PROJECT_ROOT/src/riskmap_uav_experiment/scripts/lidar_inspection_mission.py"

mkdir -p "$STATE_DIR" "$FLIGHT_ROOT"

export ROS_MASTER_URI="http://127.0.0.1:11311"
export ROS_IP="127.0.0.1"
unset ROS_HOSTNAME || true

is_alive() {
  local pf="$STATE_DIR/$1.pid"
  if [ -f "$pf" ]; then
    local pid
    pid="$(cat "$pf" 2>/dev/null || true)"
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && return 0
  fi
  return 1
}

start_detached() {
  local name="$1"; shift
  local logf="$STATE_DIR/${name}.log"
  if is_alive "$name"; then
    echo "  [skip] $name already running (pid $(cat "$STATE_DIR/$name.pid"))"
    return 0
  fi
  setsid bash -c 'source /opt/ros/noetic/setup.bash && source "'"$WS"'/devel/setup.bash" && export ROS_MASTER_URI=http://127.0.0.1:11311 ROS_IP=127.0.0.1 && exec "$@"' _ "$@" >"$logf" 2>&1 < /dev/null &
  local pid=$!
  echo "$pid" > "$STATE_DIR/$name.pid"
  echo "  [start] $name (pid $pid) -> $logf"
}

start_detached_envws() {
  local name="$1"; shift
  local logf="$STATE_DIR/${name}.log"
  if is_alive "$name"; then
    echo "  [skip] $name already running (pid $(cat "$STATE_DIR/$name.pid"))"
    return 0
  fi
  setsid bash -c 'source /opt/ros/noetic/setup.bash && source /home/nvidia/env_ws/devel/setup.bash && export ROS_MASTER_URI=http://127.0.0.1:11311 ROS_IP=127.0.0.1 && exec "$@"' _ "$@" >"$logf" 2>&1 < /dev/null &
  local pid=$!
  echo "$pid" > "$STATE_DIR/$name.pid"
  echo "  [start] $name (pid $pid) -> $logf"
}

stop_detached() {
  local name="$1"
  local wait_s="${2:-10}"
  local pf="$STATE_DIR/$name.pid"
  [ -f "$pf" ] || return 0
  local pid
  pid="$(cat "$pf" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill -SIGINT -- "-$pid" 2>/dev/null || kill -SIGINT "$pid" 2>/dev/null || true
    for _ in $(seq 1 "$wait_s"); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 1
    done
    if kill -0 "$pid" 2>/dev/null; then
      kill -SIGTERM -- "-$pid" 2>/dev/null || kill -SIGTERM "$pid" 2>/dev/null || true
      sleep 2
      kill -SIGKILL -- "-$pid" 2>/dev/null || kill -SIGKILL "$pid" 2>/dev/null || true
    fi
  fi
  rm -f "$pf"
}

do_start() {
  local targets=""
  local frontend_url="${FRONTEND_URL:-}"
  local cfg="$DEFAULT_CFG"
  local dry_run=0
  local fcu_url=""
  local auto_localize=1
  local wait_lora=0
  local wait_command=0
  local cmd_port=8095
  local auto_arm=0

  while [ $# -gt 0 ]; do
    case "$1" in
      --targets)           shift; targets="${1:-}" ;;
      --frontend-url)      shift; frontend_url="${1:-}" ;;
      --config)            shift; cfg="${1:-$DEFAULT_CFG}" ;;
      --fcu-url)           shift; fcu_url="${1:-}" ;;
      --no-auto-localize)  auto_localize=0 ;;
      --auto-localize)     auto_localize=1 ;;
      --wait-lora)         wait_lora=1 ;;
      --wait-command)      wait_command=1 ;;
      --cmd-port)          shift; cmd_port="${1:-8095}" ;;
      --auto-arm-offboard) auto_arm=1 ;;
      --dry-run)           dry_run=1 ;;
      *) echo "Unknown option: $1"; exit 1 ;;
    esac
    shift || true
  done

  if [ "$dry_run" -eq 1 ]; then
    echo "=== DRY-RUN VALIDATION (no PX4 arming / no motion) ==="
    local extra=()
    [ -n "$targets" ] && extra+=(--targets "$targets")
    python3 "$MISSION" --config "$cfg" --dry-run "${extra[@]}"
    return $?
  fi

  # Safety interlock before spinning up flight stack
  if ! grep -qE '^calibrated:\s*true\b' "$cfg"; then
    echo "ERROR: $cfg has calibrated != true."
    echo "Complete handheld_lidar_survey.sh first, fill verified poses, and set 'calibrated: true'."
    exit 1
  fi

  ping -c 1 -W 1 192.168.1.131 >/dev/null 2>&1 || { echo "ERROR: Mid-360 unreachable!"; exit 1; }
  lsusb | grep -qi "8086:" || { echo "ERROR: D435i USB device not found!"; exit 1; }
  if pgrep -f "camera_live.py" >/dev/null 2>&1; then
    echo "  [warn] Stopping legacy camera_live.py so realsense2_camera owns D435i..."
    pkill -f "camera_live.py" 2>/dev/null || true
    sleep 1
  fi

  local ts mdir
  ts="$(date +%Y%m%d_%H%M%S)"
  mdir="$FLIGHT_ROOT/flight_${ts}"
  mkdir -p "$mdir"
  ln -sfn "$mdir" "$FLIGHT_ROOT/latest"
  echo "$mdir" > "$STATE_DIR/current_dir"

  echo "============================================================"
  echo " Pure-LiDAR Autonomous Inspection Flight: $mdir"
  echo " Config  : $cfg"
  echo " Targets : ${targets:-from config}"
  echo " Frontend: ${frontend_url:-pull-only on :8090}"
  echo "============================================================"

  source /opt/ros/noetic/setup.bash
  source "$WS/devel/setup.bash"
  if ! rostopic list >/dev/null 2>&1; then
    start_detached roscore roscore
    for _ in $(seq 1 20); do
      rostopic list >/dev/null 2>&1 && break
      sleep 0.5
    done
  fi

  start_detached lidar roslaunch livox_ros_driver2 msg_MID360.launch rosbag_enable:=false rviz_enable:=false
  sleep 2
  start_detached camera /usr/bin/python3 "$PROJECT_ROOT/src/cave_lora_uav/scripts/d435i_rgb_publisher.py" \
    --width 1280 --height 720 --fps 15 --jpeg-quality 90
  sleep 2

  sudo -n chmod 777 /dev/ttyTHS0 2>/dev/null || true
  if [ -n "$fcu_url" ]; then
    start_detached mavros roslaunch mavros px4.launch fcu_url:="$fcu_url"
  else
    start_detached mavros roslaunch mavros px4.launch
  fi
  sleep 2

  start_detached lio_nav roslaunch riskmap_uav_experiment lidar_inspection_nav.launch
  sleep 3

  echo "Freezing stationary Faster-LIO <-> PX4 alignment (/riskmap_lidar/align)..."
  local aligned_ok=0
  for _ in $(seq 1 12); do
    if timeout 3 rosservice call /riskmap_lidar/align 2>/dev/null | grep -q "success: True"; then
      echo "  /riskmap_lidar/align OK!"
      aligned_ok=1
      break
    fi
    sleep 1
  done

  local active_cfg="$cfg"
  if [ "$auto_localize" -eq 1 ] && [ -f "$PRIOR_MAP" ] && [ -f "$REF_CFG" ] && [ "$aligned_ok" -eq 1 ]; then
    echo "Auto-relocalizing current start pose against prior map (exact PX4 map frame)..."
    local auto_cfg="$mdir/auto_calibrated_targets.yaml"
    if python3 "$LOCALIZER" \
        --prior "$PRIOR_MAP" \
        --ref-config "$REF_CFG" \
        --require-map-frame \
        --write-config "$auto_cfg" \
        --out-png "$mdir/start_alignment_verify.png" \
        --out-json "$mdir/start_alignment_result.json"; then
      active_cfg="$auto_cfg"
      cp "$auto_cfg" "$DEFAULT_CFG" 2>/dev/null || true
      echo "  [AUTO-LOCALIZE PASS] Updated mission targets for current start pose -> $auto_cfg"
    else
      echo "ERROR: Auto-relocalization against prior map FAILED quality gates! Stopping safely."
      echo "       Inspect $mdir/start_alignment_verify.png or retry with --no-auto-localize if using fixed start."
      do_stop
      exit 2
    fi
  elif [ "$auto_localize" -eq 1 ]; then
    echo "ERROR: Cannot run auto-relocalization (aligned_ok=$aligned_ok, prior_map=$([ -f "$PRIOR_MAP" ] && echo OK || echo MISSING)). Stopping safely."
    do_stop
    exit 2
  fi

  local up_args=(--mission-dir "$mdir" --port 8090)
  [ -n "$frontend_url" ] && up_args+=(--frontend-url "$frontend_url")
  start_detached seg_up /usr/bin/python3 "$UPLOADER" "${up_args[@]}"

  echo "Waiting for on-demand TensorRT segmentation engine & D435i readiness..."
  for _ in $(seq 1 25); do
    if python3 -c 'import json,urllib.request; h=json.loads(urllib.request.urlopen("http://127.0.0.1:8090/health",timeout=1).read()); exit(0 if h.get("model_ready") and h.get("camera_ready") else 1)' 2>/dev/null; then
      echo "  hover_seg_uploader READY (idle until hover)"
      break
    fi
    sleep 1
  done

  local m_args=(--config "$active_cfg" --seg-url http://127.0.0.1:8090 --mission-dir "$mdir" --cmd-port "$cmd_port")
  [ -n "$targets" ] && m_args+=(--targets "$targets")
  [ "$wait_lora" -eq 1 ] && m_args+=(--wait-lora)
  [ "$wait_command" -eq 1 ] && m_args+=(--wait-command)
  [ "$auto_arm" -eq 1 ] && m_args+=(--auto-arm-offboard)
  start_detached mission /usr/bin/python3 "$MISSION" "${m_args[@]}"

  if [ "$wait_lora" -eq 0 ] && [ "$wait_command" -eq 0 ]; then
    echo "Waiting for mission PREFLIGHT_PASS (verifying /riskmap_lidar/healthy & OFFBOARD setpoint stream)..."
    local pf_ok=0
    for _ in $(seq 1 18); do
      if [ -f "$mdir/mission_events.jsonl" ] && grep -q '"PREFLIGHT_PASS"' "$mdir/mission_events.jsonl"; then
        pf_ok=1
        break
      fi
      if ! is_alive mission; then
        echo "ERROR: mission exited during preflight! Log:"
        tail -n 20 "$STATE_DIR/mission.log" 2>/dev/null || true
        exit 2
      fi
      sleep 1
    done
    if [ "$pf_ok" -ne 1 ]; then
      echo "ERROR: mission did not reach PREFLIGHT_PASS within 18s! Log:"
      tail -n 20 "$STATE_DIR/mission.log" 2>/dev/null || true
      exit 2
    fi
    echo ""
    echo ">>> [PREFLIGHT_PASS] Flight stack READY & streaming OFFBOARD setpoints (detached; Wi-Fi blackout safe)."
    echo ">>> You can now arm on RC and switch to OFFBOARD to launch!"
  else
    echo ""
    echo ">>> Flight stack launched in standby mode (detached; waiting for LoRa/ground unlock on :$cmd_port)."
  fi
}

do_status() {
  local mdir
  mdir="$(cat "$STATE_DIR/current_dir" 2>/dev/null || echo 'none')"
  echo "Flight dir : $mdir"
  for p in roscore lidar camera mavros lio_nav seg_up mission; do
    if is_alive "$p"; then
      printf "  %-8s : RUNNING (pid %s)\n" "$p" "$(cat "$STATE_DIR/$p.pid")"
    else
      printf "  %-8s : stopped\n" "$p"
    fi
  done
  python3 -c 'import json,urllib.request; print("  seg/wifi :", json.loads(urllib.request.urlopen("http://127.0.0.1:8090/health",timeout=1).read()))' 2>/dev/null || true
  if [ -f "$mdir/SAFE_TO_POWER_OFF.txt" ]; then
    echo "=== POST-LAND SELF-CHECK ==="
    cat "$mdir/SAFE_TO_POWER_OFF.txt"
  fi
  if [ -f "$mdir/mission_events.jsonl" ]; then
    echo "Recent events:"
    tail -n 6 "$mdir/mission_events.jsonl"
  fi
}

do_stop() {
  stop_detached mission 8
  stop_detached seg_up 6
  stop_detached lio_nav 10
  stop_detached mavros 8
  stop_detached camera 8
  stop_detached lidar 8
  stop_detached roscore 5
  sync
  echo "All inspection flight processes stopped & disks synced."
}

case "$ACTION" in
  start)  do_start "$@" ;;
  status) do_status ;;
  stop)   do_stop ;;
  *) echo "Usage: $0 {start|status|stop}"; exit 1 ;;
esac
