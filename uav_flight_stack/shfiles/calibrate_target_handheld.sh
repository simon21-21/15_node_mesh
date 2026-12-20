#!/usr/bin/env bash
# Detached handheld live-segmentation target calibrator (Wi-Fi blackout immune).
#
# Workflow:
#   1. Place UAV level on ground at start spot (with Wi-Fi), run:
#        calibrate_target_handheld.sh start [--target 3] [--defect-type any|peeling|crack]
#   2. Wait for READY (auto-relocalizes start against prior map + loads TensorRT engine).
#   3. Carry UAV (keep as level as possible!) to the new target location, slowly sweep &
#      hold ~1-2s at good viewing positions/angles (~10-20s total).
#   4. Walk back to Wi-Fi area and run:
#        calibrate_target_handheld.sh stop [--apply]
#   5. Inspect best_target3_seg.jpg & top_candidates_contact_sheet.jpg, or apply any rank:
#        calibrate_target_handheld.sh apply [--rank 1]
set -eo pipefail

ACTION="${1:-status}"
shift || true

PROJECT_ROOT="/home/nvidia/28com_uav_riskmap"
WS="$PROJECT_ROOT/riskmap_lio_ws"
STATE_DIR="/tmp/riskmap_target_calib"
CALIB_ROOT="$PROJECT_ROOT/logs/target_calib"
DEFAULT_CFG="$PROJECT_ROOT/src/riskmap_uav_experiment/config/inspection_targets.yaml"
REF_CFG="$PROJECT_ROOT/src/riskmap_uav_experiment/config/inspection_targets_ref_20261209.yaml"
PRIOR_MAP="$PROJECT_ROOT/src/riskmap_uav_experiment/config/prior_maps/prior_map_20261209.npz"
LOCALIZER="$PROJECT_ROOT/src/riskmap_uav_experiment/scripts/localize_start_against_prior.py"
CALIBRATOR="$PROJECT_ROOT/src/riskmap_uav_experiment/scripts/handheld_target_calibrator.py"
FLIGHT_SH="$PROJECT_ROOT/shfiles/lidar_inspection_flight.sh"

mkdir -p "$STATE_DIR" "$CALIB_ROOT"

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
  local target_id=3
  local defect_type="any"
  local eval_hz="3.5"

  while [ $# -gt 0 ]; do
    case "$1" in
      --target)      shift; target_id="${1:-3}" ;;
      --defect-type) shift; defect_type="${1:-any}" ;;
      --eval-hz)     shift; eval_hz="${1:-3.5}" ;;
      *) echo "Unknown option: $1"; exit 1 ;;
    esac
    shift || true
  done

  if is_alive calibrator; then
    echo "ERROR: A handheld target calibration is already running. Run 'stop' first."
    exit 1
  fi

  # Ensure no conflicting flight stack is holding D435i / Mid-360
  if [ -f /tmp/riskmap_inspection_flight/lidar.pid ]; then
    echo "  [info] Stopping idle flight stack before calibration..."
    bash "$FLIGHT_SH" stop >/dev/null 2>&1 || true
  fi

  ping -c 1 -W 1 192.168.1.131 >/dev/null 2>&1 || { echo "ERROR: Mid-360 (192.168.1.131) unreachable!"; exit 1; }
  lsusb | grep -qi "8086:" || { echo "ERROR: D435i USB device not found!"; exit 1; }
  if pgrep -f "camera_live.py" >/dev/null 2>&1; then
    pkill -f "camera_live.py" 2>/dev/null || true
    sleep 1
  fi

  local ts cdir
  ts="$(date +%Y%m%d_%H%M%S)"
  cdir="$CALIB_ROOT/calib_T${target_id}_${ts}"
  mkdir -p "$cdir"
  ln -sfn "$cdir" "$CALIB_ROOT/latest"
  echo "$cdir" > "$STATE_DIR/current_dir"

  echo "============================================================"
  echo " Handheld Target #${target_id} Live-Seg Calibration: $cdir"
  echo " Defect filter: $defect_type  |  Live TPSegFormer: ${eval_hz} Hz"
  echo " (Detached onboard session: safe if Wi-Fi drops in tunnel!)"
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
  start_detached mavros roslaunch mavros px4.launch
  sleep 2

  start_detached lio_nav roslaunch riskmap_uav_experiment lidar_inspection_nav.launch
  sleep 3

  echo "Step 1/3: Freezing stationary Faster-LIO <-> PX4 alignment (/riskmap_lidar/align)..."
  local aligned_ok=0
  for _ in $(seq 1 15); do
    if timeout 3 rosservice call /riskmap_lidar/align 2>/dev/null | grep -q "success: True"; then
      echo "  /riskmap_lidar/align OK!"
      aligned_ok=1
      break
    fi
    sleep 1
  done
  if [ "$aligned_ok" -ne 1 ]; then
    echo "ERROR: /riskmap_lidar/align failed! Keep UAV still on ground and retry."
    do_stop
    exit 2
  fi

  echo "Step 2/3: Relocalizing current start against prior map (for exact prior-map coordinates)..."
  if ! python3 "$LOCALIZER" \
      --prior "$PRIOR_MAP" \
      --ref-config "$REF_CFG" \
      --require-map-frame \
      --out-png "$cdir/start_alignment_verify.png" \
      --out-json "$cdir/start_alignment_result.json"; then
    echo "ERROR: Start relocalization against prior map FAILED! Stopping safely."
    do_stop
    exit 2
  fi

  echo "Step 3/3: Starting onboard TensorRT live-segmentation pose optimizer..."
  start_detached calibrator /usr/bin/python3 "$CALIBRATOR" record \
    --out-dir "$cdir" \
    --target-id "$target_id" \
    --align-json "$cdir/start_alignment_result.json" \
    --ref-config "$REF_CFG" \
    --prior "$PRIOR_MAP" \
    --eval-hz "$eval_hz" \
    --defect-type "$defect_type"

  echo "Waiting for TensorRT engine & ground-Z calibration (keep UAV still ~10s)..."
  local ready=0
  for _ in $(seq 1 35); do
    if python3 -c "import json; s=json.load(open('$cdir/live_status.json')); exit(0 if s.get('state') in ('READY','RECORDING') else 1)" 2>/dev/null; then
      ready=1
      break
    fi
    sleep 1
  done
  if [ "$ready" -ne 1 ]; then
    echo "ERROR: Calibrator did not become READY. Check $STATE_DIR/calibrator.log"
    tail -n 20 "$STATE_DIR/calibrator.log" 2>/dev/null || true
    do_stop
    exit 2
  fi

  echo ""
  echo ">>> [READY!] 实时分割寻优已开启！现在可以拿走飞机（断网也没关系）："
  echo ">>>   1. 尽量保持机身水平，手持走到新的 ${target_id} 号点位置附近；"
  echo ">>>   2. 对准缺陷板小幅度、缓慢移动位置和偏航角（每个好角度停稳 1~2 秒，共约 10~20 秒）；"
  echo ">>>   3. 走回有 Wi-Fi 的起点区域，执行 stop 即可输出最优位姿与对比图！"
}

do_status() {
  local cdir
  cdir="$(cat "$STATE_DIR/current_dir" 2>/dev/null || echo 'none')"
  echo "Calib dir : $cdir"
  for p in roscore lidar camera mavros lio_nav calibrator; do
    if is_alive "$p"; then
      printf "  %-10s : RUNNING (pid %s)\n" "$p" "$(cat "$STATE_DIR/$p.pid")"
    else
      printf "  %-10s : stopped\n" "$p"
    fi
  done
  if [ -f "$cdir/live_status.json" ]; then
    echo "Live status:"
    cat "$cdir/live_status.json"
  fi
}

do_stop() {
  local apply_now=0
  local rank=1
  while [ $# -gt 0 ]; do
    case "$1" in
      --apply) apply_now=1 ;;
      --rank)  shift; rank="${1:-1}" ;;
      *) echo "Unknown option: $1"; exit 1 ;;
    esac
    shift || true
  done

  local cdir
  cdir="$(cat "$STATE_DIR/current_dir" 2>/dev/null || true)"
  echo "Stopping calibrator (finalizing top candidates & contact sheet)..."
  stop_detached calibrator 15
  echo "Stopping ROS sensor stack..."
  stop_detached lio_nav 10
  stop_detached mavros 8
  stop_detached camera 8
  stop_detached lidar 8
  stop_detached roscore 5
  sync

  if [ -n "$cdir" ] && [ -f "$cdir/calibration_result.json" ]; then
    echo "=== CALIBRATION SUMMARY ==="
    python3 - "$cdir/calibration_result.json" <<'PY'
import json, math, sys
d = json.load(open(sys.argv[1]))
print(f"OK={d.get('ok')} | evaluated={d.get('evaluated_frames')} | valid_defect={d.get('valid_defect_frames')} | traj_pts={d.get('trajectory_points')}")
for i, c in enumerate(d.get("top_candidates", []), 1):
    p = c["pose_ref"]
    print(f"  #{i}: score={c['quality_score']:5.1f} | pose_ref=[{p[0]:.3f}, {p[1]:.3f}, {p[2]:.3f}, {p[3]:+.4f} ({math.degrees(p[3]):+.1f}deg)] "
          f"| crack={c['crack_ratio']*100:.2f}% peel={c['peeling_ratio']*100:.2f}% | pitch={c['pitch_deg']:+.1f}deg | z_lvl={c.get('z_level_suggested')}m")
if d.get("corridor_plan"):
    print("  corridor_plan:", json.dumps(d["corridor_plan"], ensure_ascii=False))
PY
    if [ "$apply_now" -eq 1 ]; then
      echo "Applying rank #${rank} to inspection_targets.yaml & ref config..."
      do_apply --dir "$cdir" --rank "$rank"
    fi
  else
    echo "All calibration processes stopped."
  fi
}

do_apply() {
  local cdir="$CALIB_ROOT/latest"
  local rank=1
  local pitch_flag=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --dir)          shift; cdir="${1:-$CALIB_ROOT/latest}" ;;
      --rank)         shift; rank="${1:-1}" ;;
      --pitch-comp-z) pitch_flag+=(--pitch-comp-z) ;;
      *) echo "Unknown option: $1"; exit 1 ;;
    esac
    shift || true
  done

  python3 "$CALIBRATOR" apply \
    --calib-dir "$cdir" \
    --config "$DEFAULT_CFG" \
    --ref-config "$REF_CFG" \
    --rank "$rank" \
    "${pitch_flag[@]}"

  echo "Running dry-run verification on updated config..."
  bash "$FLIGHT_SH" start --targets 1,2,3 --dry-run
}

case "$ACTION" in
  start)  do_start "$@" ;;
  status) do_status ;;
  stop)   do_stop "$@" ;;
  apply)  do_apply "$@" ;;
  *) echo "Usage: $0 {start|status|stop|apply}"; exit 1 ;;
esac
