#!/usr/bin/env bash
# Detached pure-LiDAR + D435i (+ optional read-only MAVROS) handheld survey runner.
# Immune to Wi-Fi disconnects inside the tunnel (all processes run in new sessions).
#
# Usage:
#   handheld_lidar_survey.sh start [--no-mavros] [--fcu-url URL] [--seconds 1800]
#   handheld_lidar_survey.sh mark [label]
#   handheld_lidar_survey.sh status
#   handheld_lidar_survey.sh stop
#   handheld_lidar_survey.sh analyze [survey_dir] [--no-seg]
set -eo pipefail

ACTION="${1:-status}"
shift || true

PROJECT_ROOT="/home/nvidia/28com_uav_riskmap"
WS="$PROJECT_ROOT/riskmap_lio_ws"
STATE_DIR="/tmp/riskmap_lidar_survey"
SURVEY_ROOT="$PROJECT_ROOT/logs/lidar_survey"
ANALYZER="$PROJECT_ROOT/src/riskmap_uav_experiment/scripts/analyze_handheld_survey.py"

mkdir -p "$STATE_DIR" "$SURVEY_ROOT"

export ROS_MASTER_URI="http://127.0.0.1:11311"
export ROS_IP="127.0.0.1"
unset ROS_HOSTNAME || true

source_ros() {
  source /opt/ros/noetic/setup.bash
  source "$WS/devel/setup.bash"
}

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
  local wait_s="${2:-12}"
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
  local use_mavros=1
  local fcu_url=""
  local max_sec=1800
  while [ $# -gt 0 ]; do
    case "$1" in
      --no-mavros) use_mavros=0 ;;
      --fcu-url)   shift; fcu_url="${1:-}" ;;
      --seconds)   shift; max_sec="${1:-1800}" ;;
      *) echo "Unknown option: $1"; exit 1 ;;
    esac
    shift || true
  done

  if is_alive bag; then
    echo "ERROR: A handheld survey is already running. Run 'handheld_lidar_survey.sh stop' first."
    exit 1
  fi

  ping -c 1 -W 1 192.168.1.131 >/dev/null 2>&1 || { echo "ERROR: Mid-360 (192.168.1.131) unreachable!"; exit 1; }
  lsusb | grep -qi "8086:" || { echo "ERROR: Intel RealSense D435i USB device not found!"; exit 1; }

  if pgrep -f "camera_live.py" >/dev/null 2>&1; then
    echo "  [warn] Stopping camera_live.py so realsense2_camera has exclusive D435i access..."
    pkill -f "camera_live.py" 2>/dev/null || true
    sleep 1
  fi

  local ts sdir
  ts="$(date +%Y%m%d_%H%M%S)"
  sdir="$SURVEY_ROOT/survey_${ts}"
  mkdir -p "$sdir"
  ln -sfn "$sdir" "$SURVEY_ROOT/latest"
  echo "$sdir" > "$STATE_DIR/current_dir"
  date +%s > "$STATE_DIR/start_epoch"

  echo "============================================================"
  echo " Starting Pure-LiDAR Handheld Survey: $sdir"
  echo " MAVROS read-only telemetry: $([ $use_mavros -eq 1 ] && echo ENABLED || echo DISABLED)"
  echo " (Detached session: safe if Wi-Fi drops inside the tunnel!)"
  echo "============================================================"

  source_ros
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

  if [ "$use_mavros" -eq 1 ]; then
    sudo -n chmod 777 /dev/ttyTHS0 2>/dev/null || true
    if [ -n "$fcu_url" ]; then
      start_detached mavros roslaunch mavros px4.launch fcu_url:="$fcu_url"
    else
      start_detached mavros roslaunch mavros px4.launch
    fi
    sleep 2
  fi

  start_detached lio_nav roslaunch riskmap_uav_experiment lidar_navigation.launch
  sleep 3

  local topics=(
    /livox/lidar
    /livox/imu
    /riskmap_lio/odometry
    /riskmap_lidar/cloud_map
    /riskmap_lidar/healthy
    /riskmap_lidar/status
    /camera/color/image_raw/compressed
    /camera/color/camera_info
    /tf
    /tf_static
  )
  if [ "$use_mavros" -eq 1 ]; then
    topics+=(/mavros/local_position/odom /mavros/state /mavros/battery /mavros/odometry/out)
  fi

  start_detached bag rosbag record --split --size=1024 --duration="$max_sec" -O "$sdir/survey" "${topics[@]}"

  echo "Waiting for LiDAR, Faster-LIO, and D435i topics..."
  python3 - "$use_mavros" <<'PY'
import sys, time
import rospy
from sensor_msgs.msg import CompressedImage
from nav_msgs.msg import Odometry
from std_msgs.msg import Bool
from std_srvs.srv import Trigger

use_mavros = int(sys.argv[1]) == 1
rospy.init_node("survey_ready_probe", anonymous=True)
got = {"lio": False, "cam": False, "mav": not use_mavros, "healthy": None}
rospy.Subscriber("/riskmap_lio/odometry", Odometry, lambda m: got.__setitem__("lio", True))
rospy.Subscriber("/camera/color/image_raw/compressed", CompressedImage, lambda m: got.__setitem__("cam", True))
rospy.Subscriber("/riskmap_lidar/healthy", Bool, lambda m: got.__setitem__("healthy", bool(m.data)))
if use_mavros:
    rospy.Subscriber("/mavros/local_position/odom", Odometry, lambda m: got.__setitem__("mav", True))

aligned = False
align_msg = ""
for i in range(30):
    if use_mavros and got["lio"] and got["mav"] and not aligned and i >= 2:
        try:
            rospy.wait_for_service("/riskmap_lidar/align", timeout=1.0)
            resp = rospy.ServiceProxy("/riskmap_lidar/align", Trigger)()
            aligned = bool(resp.success)
            align_msg = resp.message
            if aligned:
                print(f"  [align] /riskmap_lidar/align OK: {align_msg}", flush=True)
        except Exception as e:
            align_msg = str(e)
    if got["lio"] and got["cam"] and got["mav"] and (not use_mavros or got["healthy"] is True):
        break
    time.sleep(1.0)
print(f"  Topics ready: lio={got['lio']}  d435i={got['cam']}  mavros={got['mav']}  lidar_healthy={got['healthy']}", flush=True)
if use_mavros and not aligned and align_msg:
    print(f"  [warn] align last msg: {align_msg}", flush=True)
sys.exit(0 if (got["lio"] and got["cam"] and (not use_mavros or got["healthy"] is True)) else 1)
PY

  echo ""
  echo ">>> READY TO WALK! Keep drone stationary on start mark for 5-8s,"
  echo ">>> hold still 5s facing each defect board (1, 2, 3), return to start mark & hold 5s."
  echo ">>> When back at start: handheld_lidar_survey.sh stop"
}

do_mark() {
  local label="${1:-mark}"
  local sdir
  sdir="$(cat "$STATE_DIR/current_dir" 2>/dev/null || true)"
  [ -n "$sdir" ] && [ -d "$sdir" ] || { echo "ERROR: No active survey"; exit 1; }
  python3 - "$sdir/marks.jsonl" "$label" <<'PY'
import json, sys, time
rec = {"unix_s": time.time(), "label": sys.argv[2]}
with open(sys.argv[1], "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
print("Marked:", rec)
PY
}

do_status() {
  local sdir
  sdir="$(cat "$STATE_DIR/current_dir" 2>/dev/null || echo 'none')"
  echo "Survey dir : $sdir"
  for p in roscore lidar camera mavros lio_nav bag; do
    if is_alive "$p"; then
      printf "  %-8s : RUNNING (pid %s)\n" "$p" "$(cat "$STATE_DIR/$p.pid")"
    else
      printf "  %-8s : stopped\n" "$p"
    fi
  done
  if [ -d "$sdir" ]; then
    echo "Bag files  :"
    ls -lh "$sdir"/*.bag* 2>/dev/null || echo "  (none yet)"
  fi
  df -h "$SURVEY_ROOT" | tail -n 1
}

do_stop() {
  local sdir
  sdir="$(cat "$STATE_DIR/current_dir" 2>/dev/null || true)"
  echo "Stopping bag recorder (flushing .active bag)..."
  stop_detached bag 20
  echo "Stopping ROS navigation & sensor stack..."
  stop_detached lio_nav 10
  stop_detached mavros 8
  stop_detached camera 8
  stop_detached lidar 8
  stop_detached roscore 5
  if [ -n "$sdir" ] && [ -d "$sdir" ]; then
    echo "Waiting for bag finalization..."
    for _ in $(seq 1 15); do
      ls "$sdir"/*.active >/dev/null 2>&1 || break
      sleep 1
    done
    echo "Running automatic survey analyzer..."
    source_ros
    python3 "$ANALYZER" "$sdir" "$@"
  fi
}

do_analyze() {
  local target="${1:-$SURVEY_ROOT/latest}"
  shift || true
  source_ros
  python3 "$ANALYZER" "$target" "$@"
}

case "$ACTION" in
  start)   do_start "$@" ;;
  mark)    do_mark "$@" ;;
  status)  do_status ;;
  stop)    do_stop "$@" ;;
  analyze) do_analyze "$@" ;;
  *)
    echo "Usage: $0 {start|mark|status|stop|analyze}"
    exit 1
    ;;
esac
