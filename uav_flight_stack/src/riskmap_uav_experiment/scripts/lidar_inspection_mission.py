#!/usr/bin/env python3
"""Pure-LiDAR autonomous defect inspection mission (1-3 configurable targets + return & land).

Flight flow:
  PREFLIGHT -> WAIT_OFFBOARD_ARM -> TAKEOFF (home_pose)
  -> [For each selected target in active_targets]:
       TRANSIT (via EGO-Planner along safe corridor_waypoints)
       -> YAW_AND_HOVER (align nose to target board, settle 2.0s)
       -> TRIGGER_SEGMENT (on-demand TPSegFormer via local HTTP + Wi-Fi upload queue)
  -> RETURN_HOME (reverse corridor_waypoints back to home_pose)
  -> AUTO_LAND (PX4 AUTO.LAND -> touchdown disarmed -> wait for Wi-Fi upload flush)

Safety properties:
  - Refuses real flight if config calibrated != true.
  - Detached / onboard: zero dependency on Wi-Fi during flight.
  - Yields immediately if RC pilot switches out of OFFBOARD mode.
  - Reuses the exact proven MAVROS PositionTarget + EGO-Planner /riskmap_navigation/* contract.
"""
import argparse
import json
import math
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

import yaml


def wrap_angle(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def pose_dist(a: List[float], b: List[float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def inside_geofence(pose: List[float], fence: Dict[str, float]) -> bool:
    return (
        float(fence["x_min"]) <= pose[0] <= float(fence["x_max"])
        and float(fence["y_min"]) <= pose[1] <= float(fence["y_max"])
        and float(fence["z_min"]) <= pose[2] <= float(fence["z_max"])
    )


def advance_setpoint(
    actual: List[float],
    setpoint: List[float],
    target: List[float],
    rate_hz: float,
    max_speed_mps: float,
    max_yaw_rate_rps: float,
    max_lead_m: float,
) -> List[float]:
    sp = list(setpoint)
    if pose_dist(actual, sp) < max_lead_m:
        dx, dy, dz = target[0] - sp[0], target[1] - sp[1], target[2] - sp[2]
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        step = max_speed_mps / max(rate_hz, 1.0)
        if d > 1e-8:
            scale = min(1.0, step / d)
            sp[0] += dx * scale
            sp[1] += dy * scale
            sp[2] += dz * scale
    yaw_err = wrap_angle(target[3] - sp[3])
    yaw_step = max_yaw_rate_rps / max(rate_hz, 1.0)
    sp[3] = wrap_angle(sp[3] + max(-yaw_step, min(yaw_step, yaw_err)))
    return sp


def resolve_targets(
    cfg: Dict[str, Any],
    cli_targets: Optional[List[int]] = None,
    lora_risks: Optional[Dict[int, float]] = None,
) -> List[Dict[str, Any]]:
    """Select ordered list of 1..3 target configs from CLI override, LoRa risk map, or YAML."""
    targets_map: Dict[int, Dict[str, Any]] = {}
    for k, v in (cfg.get("targets") or {}).items():
        tid = int(v.get("id", k))
        item = dict(v)
        item["id"] = tid
        targets_map[tid] = item

    if cli_targets:
        selected_ids = [int(t) for t in cli_targets]
    elif cfg.get("target_source") == "lora_risk" and lora_risks:
        thresh = float(cfg.get("lora_risk_threshold", 0.45))
        max_n = int(cfg.get("lora_max_targets", 3))
        ranked = []
        for tid, tcfg in targets_map.items():
            nid = int(tcfg.get("node_id", -1))
            score = float(lora_risks.get(nid, 0.0))
            if score >= thresh:
                ranked.append((score, tid))
        ranked.sort(reverse=True)
        # Visit selected targets in corridor order (shallow -> deep) to minimize travel!
        selected_ids = sorted([tid for _sc, tid in ranked[:max_n]], key=lambda tid: int(targets_map[tid].get("corridor_index", tid)))
    else:
        selected_ids = [int(t) for t in (cfg.get("active_targets") or [1, 2, 3])]

    if not selected_ids:
        raise ValueError("No inspection targets selected")
    out = []
    for tid in selected_ids:
        if tid not in targets_map:
            raise ValueError(f"Unknown target id {tid}; available: {sorted(targets_map)}")
        out.append(targets_map[tid])
    return out


def build_mission_plan(cfg: Dict[str, Any], selected_targets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build ordered step list: transit corridor -> inspect each target -> reverse corridor home."""
    corridor = [list(map(float, p)) for p in (cfg.get("corridor_waypoints") or [])]
    home = list(map(float, cfg.get("home_pose", [0.0, 0.0, 1.10, 0.0])))
    if not corridor:
        corridor = [list(home)]

    steps: List[Dict[str, Any]] = []
    cur_idx = 0

    for tcfg in selected_targets:
        tgt_idx = max(0, min(len(corridor) - 1, int(tcfg.get("corridor_index", 0))))
        if tgt_idx > cur_idx:
            for ci in range(cur_idx + 1, tgt_idx + 1):
                steps.append({"kind": "TRANSIT", "pose": list(corridor[ci]), "label": f"corridor_{ci}"})
        elif tgt_idx < cur_idx:
            for ci in range(cur_idx - 1, tgt_idx - 1, -1):
                wp = list(corridor[ci])
                wp[3] = wrap_angle(wp[3] + math.pi)
                steps.append({"kind": "TRANSIT", "pose": wp, "label": f"corridor_{ci}_rev"})
        cur_idx = tgt_idx
        tpose = list(map(float, tcfg["pose"]))
        # First arrive at target XYZ with current heading, then rotate cleanly to target inspection yaw & hover
        steps.append(
            {
                "kind": "INSPECT",
                "target": tcfg,
                "pose": tpose,
                "hover_settle_s": float(tcfg.get("hover_settle_s", 2.0)),
                "burst_frames": int(tcfg.get("burst_frames", 3)),
                "label": f"inspect_T{tcfg['id']}_{tcfg.get('name', '')}",
            }
        )

    # Reverse corridor waypoints cleanly back to home_pose (skip redundant return_0 duplicate of home_hover)
    if cfg.get("execution", {}).get("return_to_home", True):
        for ci in range(cur_idx - 1, 0, -1):
            wp = list(corridor[ci])
            wp[3] = wrap_angle(wp[3] + math.pi)
            steps.append({"kind": "RETURN_HOME", "pose": wp, "label": f"return_{ci}"})
        steps.append({"kind": "RETURN_HOME", "pose": list(home), "label": "home_hover"})

    return steps


def validate_mission_plan(cfg: Dict[str, Any], steps: List[Dict[str, Any]], require_calibrated: bool = True) -> List[str]:
    errors: List[str] = []
    if require_calibrated and not bool(cfg.get("calibrated", False)):
        errors.append("Config calibrated=false! Fill handheld coordinates and set calibrated: true before real flight.")
    fence = cfg.get("safety", {}).get("geofence", {})
    home = list(map(float, cfg.get("home_pose", [0.0, 0.0, 1.10, 0.0])))
    if not inside_geofence(home, fence):
        errors.append(f"home_pose {home} is outside geofence {fence}")
    for st in steps:
        if not inside_geofence(st["pose"], fence):
            errors.append(f"step {st['label']} pose {st['pose']} is outside geofence {fence}")
    return errors


def http_json(url: str, body: Optional[Dict[str, Any]] = None, timeout_s: float = 10.0) -> Dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


class LidarInspectionRunner:
    """Onboard ROS1 flight executive for pure-LiDAR inspection missions."""

    IDLE = "IDLE"
    WAIT_OFFBOARD_ARM = "WAIT_OFFBOARD_ARM"
    TAKEOFF = "TAKEOFF"
    EXECUTING = "EXECUTING"
    HOVER_SEGMENT = "HOVER_SEGMENT"
    AUTO_LAND = "AUTO_LAND"
    COMPLETE = "COMPLETE"
    ABORTED = "ABORTED"

    def __init__(self, cfg: Dict[str, Any], steps: List[Dict[str, Any]], seg_url: str, mission_dir: pathlib.Path, dry_run: bool = False, auto_arm_offboard: bool = False) -> None:
        import rospy
        from geometry_msgs.msg import PoseStamped
        from mavros_msgs.msg import ExtendedState, PositionTarget, State
        from mavros_msgs.srv import CommandBool, SetMode
        from nav_msgs.msg import Odometry, Path
        from quadrotor_msgs.msg import PositionCommand
        from sensor_msgs.msg import BatteryState
        from std_msgs.msg import Bool, String
        from tf.transformations import quaternion_from_euler

        self.rospy = rospy
        self.PoseStamped = PoseStamped
        self.PositionTarget = PositionTarget
        self.ExtendedState = ExtendedState
        self.Path = Path
        self.PositionCommand = PositionCommand
        self.quaternion_from_euler = quaternion_from_euler

        self.cfg = cfg
        self.exec_cfg = cfg["execution"]
        self.safety = cfg["safety"]
        self.steps = steps
        self.seg_url = seg_url.rstrip("/")
        self.mission_dir = mission_dir
        self.mission_dir.mkdir(parents=True, exist_ok=True)
        self.dry_run = dry_run
        self.auto_arm_offboard = bool(auto_arm_offboard)
        self._auto_arm_started_wall: Optional[float] = None
        self._last_auto_arm_try_wall: float = 0.0
        self.lock = threading.RLock()

        self.state = self.IDLE
        self.state_reason = "init"
        self.step_idx = 0
        self.home_pose = list(map(float, cfg["home_pose"]))

        self.odom_pose: Optional[List[float]] = None
        self.odom_wall = 0.0
        self.fcu_state: Optional[State] = None
        self.fcu_wall = 0.0
        self.ext_state: Optional[ExtendedState] = None
        self.ext_wall = 0.0
        self.lidar_healthy = False
        self.lidar_wall = 0.0
        self.battery_v: Optional[float] = None

        self.setpoint: Optional[List[float]] = None
        self.hold_pose: Optional[List[float]] = None
        self.target_pose: Optional[List[float]] = None
        self.takeoff_origin: Optional[List[float]] = None
        self.arrival_since: Optional[float] = None
        self.arrival_anchor: Optional[List[float]] = None
        self.step_started_wall = 0.0
        self.land_started_wall = 0.0
        self.touchdown_wall: Optional[float] = None
        self.land_mode_sent = False

        # EGO-Planner tracking (exact contract from ego_execution.py)
        self.highest_traj_id = 0
        self.goal_min_traj_id = 0
        self.ego_required = False
        self.ego_goal_stamp = 0.0
        self.ego_goal_wall = 0.0
        self.ego_cmd = None
        self.ego_cmd_wall = 0.0

        self.seg_inflight = False
        self.seg_results: List[Dict[str, Any]] = []
        self.events: List[Dict[str, Any]] = []

        self.setpoint_pub = rospy.Publisher("/mavros/setpoint_raw/local", PositionTarget, queue_size=10)
        self.waypoint_pub = rospy.Publisher("/riskmap_navigation/waypoints", Path, queue_size=5)
        self.status_pub = rospy.Publisher("/uav_inspection/mission_status", String, queue_size=5, latch=True)
        self.set_mode_srv = rospy.ServiceProxy("/mavros/set_mode", SetMode)
        self.arming_srv = rospy.ServiceProxy("/mavros/cmd/arming", CommandBool)

        rospy.Subscriber("/mavros/local_position/odom", Odometry, self._cb_odom, queue_size=10)
        rospy.Subscriber("/mavros/state", State, self._cb_state, queue_size=10)
        rospy.Subscriber("/mavros/extended_state", ExtendedState, self._cb_ext, queue_size=5)
        rospy.Subscriber("/mavros/battery", BatteryState, self._cb_bat, queue_size=5)
        rospy.Subscriber("/riskmap_lidar/healthy", Bool, self._cb_healthy, queue_size=10)
        rospy.Subscriber("/riskmap_navigation/pos_cmd", PositionCommand, self._cb_ego, queue_size=10)

    def _log_event(self, ev: str, detail: Any = "") -> None:
        rec = {"t": round(time.time(), 3), "state": self.state, "step": self.step_idx, "event": ev, "detail": detail}
        self.events.append(rec)
        with (self.mission_dir / "mission_events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        self.rospy.loginfo("[inspection] %s | %s | %s", self.state, ev, detail)

    @staticmethod
    def _write_json_fsync(path: pathlib.Path, obj: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        tmp.replace(path)

    def _run_post_land_self_check(self, wifi_queue: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Verify onboard captures, logs, and disk persistence after landing."""
        expected_ids = [int(st["target"]["id"]) for st in self.steps if st.get("kind") == "INSPECT"]
        ok_ids = []
        valid_jpegs = []
        missing_files = []
        cap_dir = self.mission_dir / "captures"

        for rec in self.seg_results:
            tid = int(rec.get("target_id", -1))
            res = rec.get("result") or {}
            if res.get("ok"):
                ok_ids.append(tid)
                cap = res.get("capture") or {}
                cid = cap.get("id")
                if cid:
                    jpg = cap_dir / f"{cid}.jpg"
                    if jpg.is_file() and jpg.stat().st_size > 1024 and jpg.read_bytes()[:2] == b"\xff\xd8":
                        valid_jpegs.append(jpg.name)
                    else:
                        missing_files.append(f"{cid}.jpg")

        missing_targets = [tid for tid in expected_ids if tid not in ok_ids]
        events_ok = (self.mission_dir / "mission_events.jsonl").is_file()
        queue_file = self.mission_dir / "upload_queue" / "queue.json"
        queue_ok = queue_file.is_file() or (len(expected_ids) == 0)

        check_ok = (
            self.state == self.COMPLETE
            and len(missing_targets) == 0
            and len(missing_files) == 0
            and events_ok
            and queue_ok
        )
        return {
            "ok": check_ok,
            "state": self.state,
            "expected_targets": expected_ids,
            "captured_targets": ok_ids,
            "missing_targets": missing_targets,
            "valid_capture_jpegs": valid_jpegs,
            "missing_capture_files": missing_files,
            "events_log_ok": events_ok,
            "upload_queue_persisted": queue_ok,
            "wifi_queue": wifi_queue or {},
            "checked_at": round(time.time(), 3),
        }

    def _trigger_auto_shutdown(self) -> None:
        """Cleanly stop all flight stack processes in a detached session after touchdown & disk sync."""
        stop_script = pathlib.Path("/home/nvidia/28com_uav_riskmap/shfiles/lidar_inspection_flight.sh")
        if not stop_script.is_file():
            self._log_event("AUTO_SHUTDOWN_SKIPPED", f"missing {stop_script}")
            return
        self._log_event("AUTO_SHUTDOWN_TRIGGERED", "stopping onboard flight stack & syncing disks in 1.5s")
        try:
            os.sync()
        except AttributeError:
            pass
        cmd = (
            f"sleep 1.5; bash '{stop_script}' stop "
            f">> /tmp/riskmap_inspection_flight/auto_shutdown.log 2>&1; sync"
        )
        subprocess.Popen(
            ["bash", "-c", cmd],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )

    def _cb_odom(self, msg) -> None:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        siny = 2.0 * (q.w * q.z + q.x * q.y)
        cosy = 1.0 - 2.0 * (q.y * q.y + q.z * q.z)
        yaw = math.atan2(siny, cosy)
        vals = [float(p.x), float(p.y), float(p.z), yaw]
        if not all(math.isfinite(v) for v in vals):
            return
        with self.lock:
            self.odom_pose = vals
            self.odom_wall = time.monotonic()

    def _cb_state(self, msg) -> None:
        with self.lock:
            self.fcu_state = msg
            self.fcu_wall = time.monotonic()

    def _cb_ext(self, msg) -> None:
        with self.lock:
            self.ext_state = msg
            self.ext_wall = time.monotonic()

    def _cb_bat(self, msg) -> None:
        if math.isfinite(msg.voltage):
            self.battery_v = float(msg.voltage)

    def _cb_healthy(self, msg) -> None:
        with self.lock:
            self.lidar_healthy = bool(msg.data)
            self.lidar_wall = time.monotonic()

    def _cb_ego(self, msg) -> None:
        with self.lock:
            self.highest_traj_id = max(self.highest_traj_id, int(msg.trajectory_id))
            if self.state != self.EXECUTING or not self.ego_required or self.target_pose is None:
                return
            if int(msg.trajectory_id) <= self.goal_min_traj_id:
                return
            if msg.header.stamp.to_sec() < self.ego_goal_stamp:
                return
            if msg.trajectory_flag != self.PositionCommand.TRAJECTORY_STATUS_READY:
                return
            gx, gy, gz = float(msg.goal_pos.x), float(msg.goal_pos.y), float(msg.goal_pos.z)
            if pose_dist([gx, gy, gz], self.target_pose) > 0.05:
                return
            self.ego_cmd = msg
            self.ego_cmd_wall = time.monotonic()

    def _publish_position(self, pose: List[float]) -> None:
        if self.dry_run:
            return
        msg = self.PositionTarget()
        msg.header.stamp = self.rospy.Time.now()
        msg.coordinate_frame = self.PositionTarget.FRAME_LOCAL_NED
        msg.type_mask = (
            self.PositionTarget.IGNORE_VX | self.PositionTarget.IGNORE_VY | self.PositionTarget.IGNORE_VZ
            | self.PositionTarget.IGNORE_AFX | self.PositionTarget.IGNORE_AFY | self.PositionTarget.IGNORE_AFZ
            | self.PositionTarget.FORCE | self.PositionTarget.IGNORE_YAW_RATE
        )
        msg.position.x, msg.position.y, msg.position.z = pose[0], pose[1], pose[2]
        msg.yaw = pose[3]
        self.setpoint_pub.publish(msg)

    def _dispatch_goal(self, pose: List[float]) -> None:
        self.target_pose = list(pose)
        self.arrival_since = None
        self.arrival_anchor = None
        self.step_started_wall = time.monotonic()
        self.ego_cmd = None
        self.ego_goal_stamp = self.rospy.Time.now().to_sec()
        self.ego_goal_wall = time.monotonic()
        self.goal_min_traj_id = self.highest_traj_id

        actual = self.odom_pose or self.home_pose
        dist = pose_dist(actual, self.target_pose)
        use_ego = bool(self.exec_cfg.get("use_ego_planner", True))
        self.ego_required = use_ego and dist > float(self.exec_cfg["position_tolerance_m"])
        if not self.ego_required or self.dry_run:
            return
        goal = self.PoseStamped()
        goal.header.stamp = self.rospy.Time.now()
        goal.header.frame_id = str(self.cfg.get("frame_id", "map"))
        goal.pose.position.x, goal.pose.position.y, goal.pose.position.z = pose[:3]
        q = self.quaternion_from_euler(0.0, 0.0, pose[3])
        goal.pose.orientation.x, goal.pose.orientation.y, goal.pose.orientation.z, goal.pose.orientation.w = q
        path = self.Path()
        path.header = goal.header
        path.poses = [goal]
        self.waypoint_pub.publish(path)

    def _trigger_segment_async(self, step: Dict[str, Any], actual: List[float]) -> None:
        tcfg = step["target"]
        self.seg_inflight = True
        self.state = self.HOVER_SEGMENT
        self.hold_pose = list(self.setpoint or actual)
        self._log_event("TRIGGER_SEGMENT", {"target_id": tcfg["id"], "name": tcfg.get("name"), "pose": actual})

        def _worker():
            res: Dict[str, Any]
            try:
                res = http_json(
                    self.seg_url + "/segment",
                    {
                        "target_id": int(tcfg["id"]),
                        "node_id": int(tcfg.get("node_id", 14)),
                        "label": str(tcfg.get("name", f"目标{tcfg['id']}")),
                        "pose": {"x": actual[0], "y": actual[1], "z": actual[2], "yaw": actual[3]},
                        "burst_frames": int(step.get("burst_frames", 3)),
                    },
                    timeout_s=float(self.exec_cfg.get("segment_timeout_s", 12.0)),
                )
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            with self.lock:
                self.seg_inflight = False
                self.seg_results.append({"target_id": tcfg["id"], "result": res})
                self._log_event("SEGMENT_DONE", res)
                if self.state == self.HOVER_SEGMENT:
                    self._advance_next_step()

        threading.Thread(target=_worker, daemon=True).start()

    def _advance_next_step(self) -> None:
        self.step_idx += 1
        if self.step_idx >= len(self.steps):
            if self.exec_cfg.get("auto_land_at_home", True):
                self.state = self.AUTO_LAND
                self.land_started_wall = time.monotonic()
                self.touchdown_wall = None
                self.land_mode_sent = False
                self._log_event("BEGIN_AUTO_LAND", "arrived_at_home")
            else:
                self.state = self.COMPLETE
                self._log_event("MISSION_COMPLETE", "hovering_at_home")
            return
        self.state = self.EXECUTING
        st = self.steps[self.step_idx]
        self._log_event("NEXT_STEP", st["label"])
        self._dispatch_goal(st["pose"])

    def _abort(self, reason: str) -> None:
        if self.state in (self.ABORTED, self.COMPLETE):
            return
        self.state = self.ABORTED
        self.state_reason = reason
        self._log_event("ABORT", reason)
        self.rospy.logerr("INSPECTION MISSION ABORTED: %s. Take over with RC!", reason)

    def preflight_check(self) -> Tuple[bool, List[str]]:
        errs = validate_mission_plan(self.cfg, self.steps, require_calibrated=not self.dry_run)
        try:
            h = http_json(self.seg_url + "/health", timeout_s=2.5)
            if not h.get("model_ready"):
                errs.append(f"hover_seg model not ready: {h.get('model_error')}")
            if not h.get("camera_ready"):
                errs.append(f"D435i camera not ready (age={h.get('camera_age_s')}s)")
        except Exception as exc:
            errs.append(f"hover_seg_uploader unreachable at {self.seg_url}: {exc}")

        if not self.dry_run:
            now = time.monotonic()
            if self.odom_pose is None or now - self.odom_wall > float(self.safety["odom_timeout_s"]):
                errs.append("Stale/missing /mavros/local_position/odom")
            if self.safety.get("require_lidar_healthy", True) and (not self.lidar_healthy or now - self.lidar_wall > float(self.safety["localization_timeout_s"])):
                errs.append("/riskmap_lidar/healthy is not True")
            if self.fcu_state is None or not self.fcu_state.connected:
                errs.append("MAVROS FCU not connected")
            if self.odom_pose is not None:
                if math.hypot(self.odom_pose[0] - self.home_pose[0], self.odom_pose[1] - self.home_pose[1]) > float(self.safety["startup_xy_tolerance_m"]):
                    errs.append(f"Start XY {self.odom_pose[:2]} exceeds startup tolerance from home {self.home_pose[:2]}")
        return (len(errs) == 0), errs

    def run_dry(self) -> int:
        ok, errs = self.preflight_check()
        print(f"[dry-run] preflight ok={ok}, errs={errs}", flush=True)
        print(f"[dry-run] planned {len(self.steps)} steps:", flush=True)
        for i, st in enumerate(self.steps):
            print(f"  {i:02d}. {st['kind']:11s} {st['label']:24s} pose={st['pose']}", flush=True)
        for st in self.steps:
            if st["kind"] == "INSPECT":
                tcfg = st["target"]
                res = http_json(
                    self.seg_url + "/segment",
                    {"target_id": int(tcfg["id"]), "node_id": int(tcfg.get("node_id", 14)), "label": tcfg.get("name", ""), "pose": {"x": st["pose"][0], "y": st["pose"][1], "z": st["pose"][2]}, "burst_frames": 1},
                    timeout_s=12.0,
                )
                print(f"[dry-run] triggered hover seg T{tcfg['id']}: ok={res.get('ok')} queue={res.get('queue')}", flush=True)
        return 0 if ok else 1

    def run(self) -> int:
        if self.dry_run:
            return self.run_dry()

        # Wait up to 12s for ALL preflight topics (/mavros/local_position/odom, /mavros/state,
        # /riskmap_lidar/healthy, hover_seg_uploader) to connect and pass preflight_check()!
        ok, errs = False, []
        for _ in range(24):
            with self.lock:
                ok, errs = self.preflight_check()
            if ok:
                break
            time.sleep(0.5)

        if not ok:
            self._log_event("PREFLIGHT_FAIL", errs)
            for e in errs:
                self.rospy.logerr("[preflight] FAIL: %s", e)
            return 1

        self.state = self.WAIT_OFFBOARD_ARM
        self.setpoint = list(self.odom_pose)
        self._log_event("PREFLIGHT_PASS", f"{len(self.steps)} steps ready; pilot arm + switch OFFBOARD to launch")

        rate_hz = float(self.exec_cfg.get("setpoint_rate_hz", 50.0))
        rate = self.rospy.Rate(rate_hz)

        while not self.rospy.is_shutdown():
            with self.lock:
                self._tick(rate_hz)
                done = self.state in (self.COMPLETE, self.ABORTED)
            if done:
                break
            rate.sleep()

        # Step 1: Immediate onboard data self-check + fsync so data is safe even if power is lost during Wi-Fi wait
        wifi_queue_state: Dict[str, Any] = {}
        try:
            h_now = http_json(self.seg_url + "/health", timeout_s=1.5)
            wifi_queue_state = h_now.get("queue", {})
        except Exception:
            pass
        self_check = self._run_post_land_self_check(wifi_queue=wifi_queue_state)
        self._log_event("POST_LAND_SELF_CHECK", self_check)
        self._write_json_fsync(
            self.mission_dir / "mission_summary.json",
            {
                "state": self.state,
                "reason": self.state_reason,
                "self_check": self_check,
                "safe_to_power_off": False,
                "results": self.seg_results,
            },
        )

        # Step 2: Post-landing Wi-Fi flush wait (gives uploader / cave_monitor time to transfer captures at start)
        wait_s = float(self.exec_cfg.get("post_land_wifi_flush_wait_s", 20.0))
        if self.state == self.COMPLETE and wait_s > 0:
            self._log_event("WIFI_FLUSH_WAIT", f"waiting up to {wait_s:.0f}s for queued photos to upload")
            end_w = time.monotonic() + wait_s
            while time.monotonic() < end_w:
                try:
                    fl = http_json(self.seg_url + "/flush", {}, timeout_s=2.5)
                    wifi_queue_state = fl.get("queue", {})
                    if wifi_queue_state.get("pending", 0) == 0:
                        self._log_event("WIFI_FLUSH_DONE", wifi_queue_state)
                        break
                except Exception:
                    pass
                time.sleep(2.0)

        # Step 3: Final summary write + SAFE_TO_POWER_OFF marker + OS sync
        self_check = self._run_post_land_self_check(wifi_queue=wifi_queue_state)
        summary = {
            "state": self.state,
            "reason": self.state_reason,
            "self_check": self_check,
            "safe_to_power_off": (self.state == self.COMPLETE),
            "completed_at": round(time.time(), 3),
            "results": self.seg_results,
        }
        self._write_json_fsync(self.mission_dir / "mission_summary.json", summary)

        if self.state == self.COMPLETE:
            marker = self.mission_dir / "SAFE_TO_POWER_OFF.txt"
            marker_text = (
                f"MISSION_COMPLETE ({self.state_reason})\n"
                f"self_check_ok={self_check['ok']}\n"
                f"captured_targets={self_check['captured_targets']} / expected={self_check['expected_targets']}\n"
                f"valid_jpegs={self_check['valid_capture_jpegs']}\n"
                f"wifi_queue={wifi_queue_state}\n"
                f"All flight logs and captures are flushed to disk. Safe to power off UAV.\n"
            )
            with marker.open("w", encoding="utf-8") as f:
                f.write(marker_text)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
            try:
                os.sync()
            except AttributeError:
                pass
            self._log_event("SAFE_TO_POWER_OFF", {"self_check_ok": self_check["ok"], "wifi_queue": wifi_queue_state})

            # Step 4: Automatically stop all ROS/sensor/uploader processes cleanly (only after confirmed touchdown!)
            if bool(self.exec_cfg.get("auto_shutdown_after_land", True)):
                self._trigger_auto_shutdown()
        else:
            try:
                os.sync()
            except AttributeError:
                pass
        return 0 if self.state == self.COMPLETE else 1

    def _tick(self, rate_hz: float) -> None:
        now = time.monotonic()
        if self.odom_pose is None or now - self.odom_wall > float(self.safety["odom_timeout_s"]):
            if self.state != self.WAIT_OFFBOARD_ARM:
                self._abort("stale_local_odometry")
            return
        actual = self.odom_pose

        if self.state == self.WAIT_OFFBOARD_ARM:
            profile = str(self.exec_cfg.get("takeoff_profile", "legacy_position_step"))
            # legacy_position_step: stream complete home_pose (z=1.15m) BEFORE arm/OFFBOARD
            # matching 28com_uav Takeoff so PX4 climbs crisply on ground arm + OFFBOARD switch.
            self.setpoint = list(self.home_pose) if profile == "legacy_position_step" else list(actual)
            self._publish_position(self.setpoint)
            if self.auto_arm_offboard and self.fcu_state:
                if self._auto_arm_started_wall is None:
                    self._auto_arm_started_wall = now
                elif (now - self._auto_arm_started_wall) >= 2.0 and (now - self._last_auto_arm_try_wall) >= 1.5:
                    self._last_auto_arm_try_wall = now
                    try:
                        if self.fcu_state.mode != "OFFBOARD":
                            self.set_mode_srv(custom_mode="OFFBOARD")
                        if not self.fcu_state.armed:
                            self.arming_srv(value=True)
                    except Exception as exc:
                        self._log_event("AUTO_ARM_RETRY", str(exc))
            if self.fcu_state and self.fcu_state.armed and self.fcu_state.mode == "OFFBOARD":
                self.state = self.TAKEOFF
                self.takeoff_origin = list(actual)
                self.target_pose = list(self.home_pose)
                self.arrival_since = None
                self.arrival_anchor = None
                self.step_started_wall = now
                self._log_event("TAKEOFF_START", {"profile": profile, "origin": self.takeoff_origin, "target": self.home_pose})
            return

        if self.state == self.AUTO_LAND:
            if self.fcu_state and self.fcu_state.mode == "AUTO.LAND":
                # PX4 owns descent; stop OFFBOARD streaming immediately!
                if now - self.land_started_wall > float(self.exec_cfg["auto_land_timeout_s"]):
                    self._abort("auto_land_timeout")
                    return
                landed = self.ext_state is not None and self.ext_state.landed_state == self.ExtendedState.LANDED_STATE_ON_GROUND
                if landed and not self.fcu_state.armed:
                    if self.touchdown_wall is None:
                        self.touchdown_wall = now
                    elif now - self.touchdown_wall >= float(self.exec_cfg["touchdown_settle_s"]):
                        self.state = self.COMPLETE
                        self.state_reason = "landed_at_home"
                        self._log_event("MISSION_COMPLETE", "touchdown_confirmed")
                else:
                    self.touchdown_wall = None
                return
            self._publish_position(self.home_pose)
            if not self.land_mode_sent:
                self.land_mode_sent = True
                try:
                    self.set_mode_srv(custom_mode="AUTO.LAND")
                except Exception as exc:
                    self._abort(f"auto_land_set_mode_failed:{exc}")
            return

        # Active airborne safety guards
        if self.safety.get("require_lidar_healthy", True) and (not self.lidar_healthy or now - self.lidar_wall > float(self.safety["localization_timeout_s"])):
            self._abort("lidar_localization_unhealthy")
            return
        if not self.fcu_state or not self.fcu_state.armed or self.fcu_state.mode != "OFFBOARD":
            self._abort(f"rc_or_fcu_override:{self.fcu_state.mode if self.fcu_state else 'none'}")
            return
        if self.state != self.TAKEOFF and not inside_geofence(actual, self.safety["geofence"]):
            self._abort(f"geofence_breach:{actual[:3]}")
            return

        if self.state == self.TAKEOFF:
            profile = str(self.exec_cfg.get("takeoff_profile", "legacy_position_step"))
            if self.takeoff_origin is not None:
                drift = math.hypot(actual[0] - self.takeoff_origin[0], actual[1] - self.takeoff_origin[1])
                if drift > float(self.exec_cfg.get("takeoff_max_drift_m", 0.50)):
                    self._abort(f"takeoff_horizontal_drift:{drift:.2f}m")
                    return
            if now - self.step_started_wall > float(self.exec_cfg.get("takeoff_timeout_s", 25.0)):
                self._abort("takeoff_timeout")
                return
            if profile == "legacy_position_step":
                self.setpoint = list(self.home_pose)
            else:
                self.setpoint = advance_setpoint(
                    actual, self.setpoint or actual, self.home_pose, rate_hz,
                    float(self.safety["max_setpoint_speed_mps"]),
                    float(self.safety["max_yaw_rate_rps"]),
                    float(self.safety["max_setpoint_lead_m"]),
                )
            self._publish_position(self.setpoint)
            if pose_dist(actual, self.home_pose) <= float(self.exec_cfg["position_tolerance_m"]):
                if self.arrival_since is None:
                    self.arrival_since = now
                elif now - self.arrival_since >= float(self.exec_cfg["takeoff_settle_s"]):
                    self.step_idx = -1
                    self._advance_next_step()
            else:
                self.arrival_since = None
            return

        if self.state == self.HOVER_SEGMENT:
            self._publish_position(self.hold_pose or actual)
            return

        if self.state == self.EXECUTING:
            st = self.steps[self.step_idx]
            target = list(self.target_pose or st["pose"])
            is_home_hover = (st["label"] == "home_hover")
            ignore_home_yaw = is_home_hover and bool(self.exec_cfg.get("home_land_ignore_yaw", True))
            if ignore_home_yaw:
                # Don't waste ~16s spinning 180 deg at home before AUTO.LAND; hold current arrival heading!
                target[3] = (self.setpoint or actual)[3]
            is_intermediate_transit = (st["kind"] in ("TRANSIT", "RETURN_HOME") and not is_home_hover)
            active_yaw_rate = float(self.safety.get("transit_yaw_rate_rps", 0.45)) if is_intermediate_transit else float(self.safety["max_yaw_rate_rps"])
            active_lin_speed = float(self.safety.get("transit_max_speed_mps", 0.65)) if is_intermediate_transit else float(self.safety["max_setpoint_speed_mps"])

            if self.ego_required:
                if self.ego_cmd is None:
                    if now - self.ego_goal_wall > float(self.exec_cfg["ego_goal_timeout_s"]):
                        self._abort(f"ego_goal_timeout:{st['label']}")
                        return
                    self._publish_position(self.setpoint or actual)
                else:
                    if now - self.ego_cmd_wall > float(self.exec_cfg["ego_command_timeout_s"]):
                        self._abort(f"ego_command_stale:{st['label']}")
                        return
                    ep = [float(self.ego_cmd.position.x), float(self.ego_cmd.position.y), float(self.ego_cmd.position.z)]
                    if not inside_geofence(ep, self.safety["geofence"]):
                        self._abort(f"ego_geofence_breach:{ep}")
                        return
                    # Slew yaw while following EGO XYZ (faster in transit, slow & gentle during inspection!)
                    next_sp = advance_setpoint(
                        actual, self.setpoint or actual, [ep[0], ep[1], ep[2], target[3]], rate_hz,
                        active_lin_speed * 1.4,
                        active_yaw_rate,
                        float(self.safety["max_setpoint_lead_m"]),
                    )
                    next_sp[:3] = ep
                    self.setpoint = next_sp
                    self._publish_position(self.setpoint)
            else:
                self.setpoint = advance_setpoint(
                    actual, self.setpoint or actual, target, rate_hz,
                    active_lin_speed,
                    active_yaw_rate,
                    float(self.safety["max_setpoint_lead_m"]),
                )
                self._publish_position(self.setpoint)

            if is_intermediate_transit:
                # Smooth continuous corridor pass-through (no stop-and-go braking or stationary yaw wait!)
                pass_r = float(self.exec_cfg.get("transit_pass_radius_m", 0.42))
                if pose_dist(actual, target) <= pass_r:
                    self._advance_next_step()
                    return
            else:
                # Final INSPECT target or home_hover: strict slow position + yaw (optional at home_hover) + hover settle!
                pos_ok = pose_dist(actual, target) <= float(self.exec_cfg["position_tolerance_m"])
                yaw_ok = True if ignore_home_yaw else (abs(wrap_angle(actual[3] - target[3])) <= float(self.exec_cfg["yaw_tolerance_rad"]))
                if pos_ok and self.ego_required:
                    # Arrived at XYZ; hand off to stationary yaw alignment without fighting EGO's <0.2m gate
                    self.ego_required = False
                    self.setpoint = [actual[0], actual[1], actual[2], (self.setpoint or actual)[3]]

                if pos_ok and yaw_ok:
                    req_settle = float(st.get("hover_settle_s", self.exec_cfg["home_return_settle_s"]))
                    if self.arrival_since is None:
                        self.arrival_since = now
                        self.arrival_anchor = list(actual)
                    elif st["kind"] == "INSPECT" and pose_dist(actual, self.arrival_anchor) > float(self.exec_cfg["hover_motion_tolerance_m"]):
                        self.arrival_since = now
                        self.arrival_anchor = list(actual)
                    elif now - self.arrival_since >= req_settle:
                        if st["kind"] == "INSPECT":
                            self._trigger_segment_async(st, actual)
                        else:
                            self._advance_next_step()
                else:
                    self.arrival_since = None
                    self.arrival_anchor = None

            if now - self.step_started_wall > float(self.exec_cfg["waypoint_timeout_s"]):
                self._abort(f"waypoint_timeout:{st['label']}")


def parse_lora_risk_snapshot(raw_json: str) -> Dict[int, float]:
    """Extract {node_id: risk_0_to_1} from /cave_lora/node_status_json or /cave_lora/risk_map_json."""
    obj = json.loads(raw_json)
    out: Dict[int, float] = {}
    if isinstance(obj.get("risk_map"), dict):
        for k, v in obj["risk_map"].items():
            try:
                out[int(k)] = float(v)
            except (TypeError, ValueError):
                pass
    elif isinstance(obj.get("nodes"), dict):
        for k, v in obj["nodes"].items():
            if isinstance(v, dict):
                try:
                    out[int(v.get("node_id", k))] = float(v.get("risk_score", 0.0)) / 100.0
                except (TypeError, ValueError):
                    pass
    elif all(str(k).isdigit() for k in obj.keys()):
        for k, v in obj.items():
            try:
                out[int(k)] = float(v)
            except (TypeError, ValueError):
                pass
    return out


def wait_for_lora_risk_targets(
    cfg: Dict[str, Any],
    topic: str = "/cave_lora/node_status_json",
    timeout_s: float = 300.0,
    settle_window_s: float = 3.0,
) -> Dict[int, float]:
    """Block until at least one configured UAV target node crosses lora_risk_threshold over LoRa."""
    import rospy
    from std_msgs.msg import String

    thresh = float(cfg.get("lora_risk_threshold", 0.45))
    watch_nodes = {int(v.get("node_id", -1)) for v in (cfg.get("targets") or {}).values()}
    latest: Dict[int, float] = {}
    first_trigger_wall: Optional[float] = None
    lock = threading.Lock()

    def _cb(msg: String) -> None:
        nonlocal first_trigger_wall
        try:
            parsed = parse_lora_risk_snapshot(msg.data)
        except Exception:
            return
        with lock:
            latest.update(parsed)
            triggered = [nid for nid in watch_nodes if latest.get(nid, 0.0) >= thresh]
            if triggered and first_trigger_wall is None:
                first_trigger_wall = time.monotonic()
                rospy.loginfo("[inspection] LoRa high-risk trigger received for UAV nodes %s; collecting %.1fs...", triggered, settle_window_s)

    sub = rospy.Subscriber(topic, String, _cb, queue_size=5)
    deadline = time.monotonic() + max(5.0, float(timeout_s))
    rospy.loginfo("[inspection] Waiting on %s for UAV nodes %s >= %.2f (timeout %.0fs)...", topic, sorted(watch_nodes), thresh, timeout_s)
    try:
        while not rospy.is_shutdown():
            now = time.monotonic()
            with lock:
                if first_trigger_wall is not None and (now - first_trigger_wall) >= settle_window_s:
                    return dict(latest)
            if now >= deadline:
                raise TimeoutError(f"Timed out waiting for LoRa risk trigger on {topic}")
            time.sleep(0.1)
    finally:
        sub.unregister()
    return dict(latest)


class MissionCommandGate:
    """HTTP standby/unlock command gate for ground-station synchronized UAV launch."""

    def __init__(self, vehicle_id: str = "UAV-01", bind: str = "0.0.0.0", port: int = 8095) -> None:
        self.vehicle_id = vehicle_id
        self.bind = bind
        self.port = int(port)
        self.lock = threading.RLock()
        self.phase = "MONITORING"
        self.detail = "waiting_for_standby"
        self.target_ids: Optional[List[int]] = None
        self.node_ids: Optional[List[int]] = None
        self.lora_risks: Dict[int, float] = {}
        self.auto_arm: bool = False
        self.start_event = threading.Event()
        self.abort_event = threading.Event()
        self.updated_at = time.time()
        self.server: Optional[ThreadingHTTPServer] = None

    def set_state(self, phase: str, detail: str = "", *, target_ids: Optional[List[int]] = None, node_ids: Optional[List[int]] = None) -> None:
        with self.lock:
            self.phase = phase
            self.detail = detail
            if target_ids is not None:
                self.target_ids = list(target_ids)
            if node_ids is not None:
                self.node_ids = list(node_ids)
            self.updated_at = time.time()

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "ok": True,
                "vehicle_id": self.vehicle_id,
                "phase": self.phase,
                "detail": self.detail,
                "target_ids": self.target_ids,
                "node_ids": self.node_ids,
                "lora_risks": {str(k): v for k, v in self.lora_risks.items()},
                "auto_arm": self.auto_arm,
                "updated_at": round(self.updated_at, 3),
            }

    def start_http(self) -> None:
        gate = self

        class _H(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def _send(self, obj: Dict[str, Any], code: int = 200) -> None:
                data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self) -> Dict[str, Any]:
                n = min(int(self.headers.get("Content-Length", "0") or "0"), 65536)
                return json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}

            def do_GET(self):
                if self.path.split("?", 1)[0] in ("/status", "/health"):
                    self._send(gate.snapshot())
                else:
                    self._send({"error": "not_found"}, 404)

            def do_POST(self):
                p = self.path.split("?", 1)[0]
                try:
                    body = self._body()
                except Exception as exc:
                    self._send({"error": str(exc)}, 400)
                    return
                with gate.lock:
                    if isinstance(body.get("target_ids"), list) and body["target_ids"]:
                        gate.target_ids = [int(x) for x in body["target_ids"]]
                    if isinstance(body.get("node_ids"), list) and body["node_ids"]:
                        gate.node_ids = [int(x) for x in body["node_ids"]]
                    if isinstance(body.get("lora_risks"), dict):
                        for k, v in body["lora_risks"].items():
                            try:
                                gate.lora_risks[int(k)] = float(v)
                            except (TypeError, ValueError):
                                pass
                    if p == "/standby":
                        gate.phase = "STANDBY_READY"
                        gate.detail = "ground_station_standby"
                        gate.updated_at = time.time()
                    elif p == "/start":
                        if "auto_arm" in body:
                            gate.auto_arm = bool(body["auto_arm"])
                        gate.phase = "UNLOCKED"
                        gate.detail = "ground_launch_command_received"
                        gate.updated_at = time.time()
                        gate.start_event.set()
                    elif p == "/abort":
                        gate.phase = "ABORTED"
                        gate.detail = "ground_abort_command"
                        gate.updated_at = time.time()
                        gate.abort_event.set()
                        gate.start_event.set()
                    else:
                        self._send({"error": "not_found"}, 404)
                        return
                self._send(gate.snapshot())

        self.server = ThreadingHTTPServer((self.bind, self.port), _H)
        threading.Thread(target=self.server.serve_forever, daemon=True, name="uav-cmd-gate").start()

    def stop_http(self) -> None:
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/inspection_targets.yaml")
    ap.add_argument("--targets", default="", help="Comma-separated target IDs to inspect, e.g. '1,3' or '2'")
    ap.add_argument("--wait-lora", action="store_true", help="Wait for /cave_lora/node_status_json risk trigger before takeoff")
    ap.add_argument("--wait-command", action="store_true", help="Enter STANDBY_READY after LoRa/ground trigger and wait for POST /start unlock")
    ap.add_argument("--cmd-port", type=int, default=8095, help="HTTP port for ground station standby/start/abort control")
    ap.add_argument("--auto-arm-offboard", action="store_true", help="Automatically request PX4 OFFBOARD + arming upon /start unlock")
    ap.add_argument("--lora-topic", default="/cave_lora/node_status_json", help="ROS topic publishing LoRa node risk snapshot")
    ap.add_argument("--lora-timeout", type=float, default=300.0, help="Max seconds to wait for LoRa risk trigger")
    ap.add_argument("--lora-risk-json", default="", help="Offline/dry-run JSON map of {node_id: risk_0_1} to test lora_risk resolution")
    ap.add_argument("--seg-url", default="http://127.0.0.1:8090")
    ap.add_argument("--mission-dir", default="/home/nvidia/28com_uav_riskmap/logs/inspection_flights/latest")
    ap.add_argument("--dry-run", action="store_true", help="Validate plan + test hover segmentation without arming or commanding PX4")
    args = ap.parse_args()

    cfg = yaml.safe_load(pathlib.Path(args.config).read_text(encoding="utf-8"))
    cli_targets = [int(x.strip()) for x in args.targets.split(",") if x.strip()] if args.targets else None
    lora_risks: Optional[Dict[int, float]] = None
    if args.lora_risk_json:
        cfg = dict(cfg)
        cfg["target_source"] = "lora_risk"
        lora_risks = parse_lora_risk_snapshot(args.lora_risk_json)

    if args.dry_run:
        selected = resolve_targets(cfg, cli_targets=cli_targets, lora_risks=lora_risks)
        steps = build_mission_plan(cfg, selected)
        errs = validate_mission_plan(cfg, steps, require_calibrated=False)
        print(f"[dry-run] selected targets={[t['id'] for t in selected]} | steps={len(steps)} | plan_errs={errs}", flush=True)
        for i, st in enumerate(steps):
            print(f"  {i:02d}. {st['kind']:11s} {st['label']:24s} pose={st['pose']}", flush=True)
        try:
            h = http_json(args.seg_url.rstrip("/") + "/health", timeout_s=2.0)
            print(f"[dry-run] seg service health: {h}", flush=True)
        except Exception as exc:
            print(f"[dry-run] seg service check skipped/offline: {exc}", flush=True)
        return 0 if not errs else 1

    import rospy

    rospy.init_node("lidar_inspection_mission", anonymous=False)
    gate = MissionCommandGate(vehicle_id="UAV-01", port=args.cmd_port)
    gate.auto_arm = bool(args.auto_arm_offboard)
    gate.start_http()
    try:
        if not cli_targets and (args.wait_lora or cfg.get("target_source") == "lora_risk") and lora_risks is None:
            gate.set_state("MONITORING", "listening_lora_risk")
            cfg = dict(cfg)
            cfg["target_source"] = "lora_risk"
            lora_risks = wait_for_lora_risk_targets(cfg, topic=args.lora_topic, timeout_s=args.lora_timeout)
            with gate.lock:
                gate.lora_risks.update(lora_risks)
        if args.wait_command:
            preview_targets = resolve_targets(cfg, cli_targets=cli_targets or gate.target_ids, lora_risks=lora_risks or gate.lora_risks or None)
            gate.set_state(
                "STANDBY_READY",
                "awaiting_ground_start_unlock",
                target_ids=[t["id"] for t in preview_targets],
                node_ids=[int(t.get("node_id", -1)) for t in preview_targets],
            )
            rospy.loginfo("[inspection] STANDBY_READY on :%d (targets=%s); waiting for POST /start unlock...", args.cmd_port, gate.target_ids)
            while not rospy.is_shutdown() and not gate.start_event.is_set():
                time.sleep(0.1)
            if gate.abort_event.is_set() or rospy.is_shutdown():
                gate.set_state("ABORTED", "aborted_in_standby")
                return 1
            if gate.target_ids:
                cli_targets = list(gate.target_ids)
            elif gate.node_ids:
                nid_set = set(gate.node_ids)
                matched = [int(v.get("id", k)) for k, v in (cfg.get("targets") or {}).items() if int(v.get("node_id", -1)) in nid_set]
                if matched:
                    cli_targets = sorted(matched)
            if gate.lora_risks and not lora_risks:
                lora_risks = dict(gate.lora_risks)
        selected = resolve_targets(cfg, cli_targets=cli_targets, lora_risks=lora_risks)
        steps = build_mission_plan(cfg, selected)
        gate.set_state("RUNNING", f"executing_{len(selected)}_targets", target_ids=[t["id"] for t in selected], node_ids=[int(t.get("node_id", -1)) for t in selected])
        runner = LidarInspectionRunner(
            cfg, steps, args.seg_url, pathlib.Path(args.mission_dir),
            dry_run=False, auto_arm_offboard=gate.auto_arm,
        )
        rc = runner.run()
        gate.set_state("COMPLETED" if rc == 0 else "ABORTED", runner.state_reason)
        return rc
    finally:
        gate.stop_http()


if __name__ == "__main__":
    sys.exit(main())
