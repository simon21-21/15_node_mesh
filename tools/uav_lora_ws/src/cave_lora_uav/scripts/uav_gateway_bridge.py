#!/usr/bin/env python3
"""Drone-side telemetry & live crack/peeling segmentation bridge for CAVE gateway.

Runs on Jetson NX (default HTTP port 8090):
  - Subscribes to ROS1 pose/odometry topics (/riskmap_lio/odometry, /Odometry,
    /mavros/local_position/odom, /mavros/local_position/pose,
    /mavros/vision_pose/pose) whenever roscore is online, recording the real
    UAV 3D trajectory in camera_init coordinates.
  - Connects to local tpsegformer camera_live.py (auto-probing ports 8080/8000)
    to gather live crack/peeling segmentation metrics, MJPEG stream, and
    automatically capture defect snapshots tagged with the UAV's 3D pose.
  - Exposes unified HTTP endpoints for cave_monitor/server.py to pull:
      GET  /api/uav/telemetry
      GET  /api/uav/stream.mjpg
      GET  /api/uav/latest.jpg
      GET  /api/uav/captures/<id>.jpg
      POST /api/uav/capture
      POST /api/uav/reset_trajectory
      POST /api/uav/pose
  - Optionally pushes telemetry & defect evidence directly to a gateway URL
    when --push-gateway is configured.
"""
import argparse
import base64
import json
import math
import os
import pathlib
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple


# Default 15 sensor node coordinates in cave_monitor camera_init frame (meters)
DEFAULT_NODE_COORDS: Dict[int, Tuple[float, float, float]] = {
    1: (-2.75, 2.31, -0.21),
    2: (-2.97, -0.55, -0.21),
    3: (-0.99, 3.63, -0.22),
    4: (0.11, -0.11, -0.21),
    5: (1.87, 2.97, -0.19),
    6: (6.05, 3.63, 0.22),
    7: (8.47, 3.63, 0.37),
    8: (11.99, 3.19, 0.37),
    9: (15.29, 2.53, 0.27),
    10: (14.41, 0.99, 0.44),
    11: (12.65, -2.80, 0.37),
    12: (10.23, -2.75, 0.37),
    13: (7.15, -2.55, 0.25),
    14: (2.97, -1.10, -0.13),
    15: (5.39, -2.53, 0.15),
}


def quat_to_yaw(qx: float, qy: float, qz: float, qw: float) -> float:
    siny = 2.0 * (qw * qz + qx * qy)
    cosy = 1.0 - 2.0 * (qy * qy + qz * qz)
    return math.atan2(siny, cosy)


def nearest_node_id(x: float, y: float) -> int:
    best_id = 1
    best_d2 = float("inf")
    for nid, (nx, ny, _nz) in DEFAULT_NODE_COORDS.items():
        d2 = (x - nx) ** 2 + (y - ny) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_id = nid
    return best_id


class BridgeState:
    def __init__(
        self,
        capture_dir: pathlib.Path,
        offset_xyz: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        yaw_offset_deg: float = 0.0,
        max_trajectory: int = 2000,
        auto_capture_interval_sec: float = 4.0,
        auto_capture_min_dist_m: float = 0.45,
        push_gateway: Optional[str] = None,
    ) -> None:
        self.lock = threading.RLock()
        self.capture_dir = capture_dir
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.offset_xyz = offset_xyz
        self.yaw_offset_rad = math.radians(yaw_offset_deg)
        self.auto_capture_interval_sec = auto_capture_interval_sec
        self.auto_capture_min_dist_m = auto_capture_min_dist_m
        self.push_gateway = push_gateway.rstrip("/") if push_gateway else None

        self.ros_connected = False
        self.active_pose_priority = 999
        self.pose: Dict[str, Any] = {
            "valid": False,
            "x": 0.0,
            "y": 0.0,
            "z": 0.0,
            "yaw": 0.0,
            "frame": "camera_init",
            "topic": None,
            "timestamp": 0.0,
            "monotonic": 0.0,
        }
        self.trajectory: deque = deque(maxlen=max_trajectory)
        self._last_traj_pt: Optional[Tuple[float, float, float, float]] = None

        self.seg_url_active: Optional[str] = None
        self.segmentation: Dict[str, Any] = {
            "online": False,
            "frame": 0,
            "fps": 0.0,
            "inference_ms": 0.0,
            "model": None,
            "defect_detected": False,
            "defect_cn": "等待图像",
            "defect_en": "Standby",
            "crack_ratio": 0.0,
            "peeling_ratio": 0.0,
            "defect_ratio": 0.0,
            "confidence": None,
            "bbox": None,
            "timestamp": 0.0,
        }
        self.lora: Dict[str, Any] = {
            "target_point_id": 0,
            "active_risk_points": [],
            "online": False,
        }
        self.captures: deque = deque(maxlen=40)
        self._last_capture_monotonic = 0.0
        self._last_capture_xyz: Optional[Tuple[float, float, float]] = None

    def _transform_pose(
        self, x: float, y: float, z: float, yaw: float
    ) -> Tuple[float, float, float, float]:
        c = math.cos(self.yaw_offset_rad)
        s = math.sin(self.yaw_offset_rad)
        tx = c * x - s * y + self.offset_xyz[0]
        ty = s * x + c * y + self.offset_xyz[1]
        tz = z + self.offset_xyz[2]
        tyaw = yaw + self.yaw_offset_rad
        return tx, ty, tz, tyaw

    def update_pose(
        self,
        x: float,
        y: float,
        z: float,
        yaw: float,
        topic: str,
        frame: str = "camera_init",
        priority: int = 5,
    ) -> None:
        if not all(math.isfinite(v) for v in (x, y, z, yaw)):
            return
        now_m = time.monotonic()
        now_w = time.time()
        tx, ty, tz, tyaw = self._transform_pose(x, y, z, yaw)

        with self.lock:
            # Prefer higher-priority topic unless it went stale (> 1.5s)
            stale = (now_m - self.pose["monotonic"]) > 1.5
            if (
                self.pose["valid"]
                and not stale
                and priority > self.active_pose_priority
            ):
                return
            self.active_pose_priority = priority
            self.pose = {
                "valid": True,
                "x": round(tx, 4),
                "y": round(ty, 4),
                "z": round(tz, 4),
                "yaw": round(tyaw, 4),
                "frame": frame or "camera_init",
                "topic": topic,
                "timestamp": now_w,
                "monotonic": now_m,
            }
            should_append = False
            if self._last_traj_pt is None:
                should_append = True
            else:
                lx, ly, lz, lt = self._last_traj_pt
                dist = math.sqrt((tx - lx) ** 2 + (ty - ly) ** 2 + (tz - lz) ** 2)
                if dist >= 0.06 or (now_m - lt >= 0.35 and dist >= 0.015):
                    should_append = True
            if should_append:
                pt = [round(tx, 3), round(ty, 3), round(tz, 3), round(now_w, 2)]
                self.trajectory.append(pt)
                self._last_traj_pt = (tx, ty, tz, now_m)

    def reset_trajectory(self) -> None:
        with self.lock:
            self.trajectory.clear()
            self._last_traj_pt = None
            if self.pose["valid"]:
                pt = [
                    round(self.pose["x"], 3),
                    round(self.pose["y"], 3),
                    round(self.pose["z"], 3),
                    round(time.time(), 2),
                ]
                self.trajectory.append(pt)
                self._last_traj_pt = (
                    self.pose["x"],
                    self.pose["y"],
                    self.pose["z"],
                    time.monotonic(),
                )

    def update_segmentation(
        self, seg_url: Optional[str], status: Optional[Dict[str, Any]]
    ) -> bool:
        """Update live segmentation status. Returns True if an auto-capture should fire."""
        now_m = time.monotonic()
        with self.lock:
            self.seg_url_active = seg_url
            if not status:
                self.segmentation["online"] = False
                return False
            self.segmentation = {
                "online": bool(status.get("online", True)),
                "frame": int(status.get("frame", 0)),
                "fps": float(status.get("fps", 0.0)),
                "inference_ms": float(status.get("inference_ms", 0.0)),
                "model": status.get("model"),
                "defect_detected": bool(status.get("defect_detected", False)),
                "defect_cn": str(status.get("defect_cn") or "正常表面"),
                "defect_en": str(status.get("defect_en") or "Normal"),
                "crack_ratio": float(status.get("crack_ratio", 0.0)),
                "peeling_ratio": float(status.get("peeling_ratio", 0.0)),
                "defect_ratio": float(status.get("defect_ratio", 0.0)),
                "confidence": status.get("confidence"),
                "bbox": status.get("bbox"),
                "width": status.get("width"),
                "height": status.get("height"),
                "timestamp": float(status.get("timestamp", time.time())),
            }
            if not self.segmentation["defect_detected"]:
                return False
            time_ok = (now_m - self._last_capture_monotonic) >= self.auto_capture_interval_sec
            moved_ok = False
            if self.pose["valid"] and self._last_capture_xyz is not None:
                lx, ly, lz = self._last_capture_xyz
                dist = math.sqrt(
                    (self.pose["x"] - lx) ** 2
                    + (self.pose["y"] - ly) ** 2
                    + (self.pose["z"] - lz) ** 2
                )
                moved_ok = dist >= self.auto_capture_min_dist_m
            return time_ok or moved_ok

    def save_capture(self, jpeg_bytes: bytes, manual: bool = False) -> Dict[str, Any]:
        now_m = time.monotonic()
        now_w = time.time()
        cap_id = uuid.uuid4().hex[:12]
        filename = f"{cap_id}.jpg"
        (self.capture_dir / filename).write_bytes(jpeg_bytes)

        with self.lock:
            pose_valid = self.pose["valid"]
            px = float(self.pose["x"]) if pose_valid else 0.0
            py = float(self.pose["y"]) if pose_valid else 0.0
            pz = float(self.pose["z"]) if pose_valid else 0.0
            nid = (
                int(self.lora["target_point_id"])
                if (not pose_valid and self.lora.get("target_point_id", 0) in range(1, 16))
                else nearest_node_id(px, py)
            )
            seg = dict(self.segmentation)
            defect_cn = seg.get("defect_cn") or "实时分割图像"
            defect_en = seg.get("defect_en") or "Segmentation"
            crack_pct = round(float(seg.get("crack_ratio", 0.0)) * 100.0, 2)
            peel_pct = round(float(seg.get("peeling_ratio", 0.0)) * 100.0, 2)
            conf = seg.get("confidence")
            caption = (
                f"{'手动抓拍' if manual else '自动检出'} · "
                f"裂缝 {crack_pct:.2f}% / 剥落 {peel_pct:.2f}%"
                + (f" · 位姿 ({px:.2f}, {py:.2f}, {pz:.2f})m" if pose_valid else "")
            )
            item = {
                "id": cap_id,
                "filename": filename,
                "url": f"/api/uav/captures/{filename}",
                "timestamp": now_w,
                "nodeId": nid,
                "pose_valid": pose_valid,
                "position": {"x": round(px, 3), "y": round(py, 3), "z": round(pz, 3)} if pose_valid else None,
                "defect": defect_cn,
                "defect_en": defect_en,
                "confidence": conf,
                "crack_ratio": seg.get("crack_ratio", 0.0),
                "peeling_ratio": seg.get("peeling_ratio", 0.0),
                "bbox": seg.get("bbox"),
                "caption": caption,
                "manual": manual,
                "simulated": False,
            }
            self.captures.append(item)
            self._last_capture_monotonic = now_m
            if pose_valid:
                self._last_capture_xyz = (px, py, pz)

        if self.push_gateway:
            threading.Thread(
                target=self._push_evidence_to_gateway,
                args=(item, jpeg_bytes),
                daemon=True,
            ).start()
        return item

    def _push_evidence_to_gateway(self, item: Dict[str, Any], jpeg_bytes: bytes) -> None:
        if not self.push_gateway:
            return
        payload: Dict[str, Any] = {
            "nodeId": item["nodeId"],
            "image_base64": base64.b64encode(jpeg_bytes).decode("ascii"),
            "mime": "image/jpeg",
            "caption": item["caption"],
            "defect": item["defect"],
            "defect_en": item["defect_en"],
            "confidence": item["confidence"],
            "simulated": False,
        }
        if item.get("position"):
            payload["position"] = item["position"]
        if item.get("bbox"):
            payload["annotation"] = {"box": item["bbox"], "polygon": None}
        req = urllib.request.Request(
            f"{self.push_gateway}/api/evidence",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0):
                pass
        except Exception:
            pass

    def snapshot(self) -> Dict[str, Any]:
        now_m = time.monotonic()
        with self.lock:
            pose_copy = dict(self.pose)
            age = None if not pose_copy["valid"] else round(now_m - pose_copy["monotonic"], 2)
            pose_copy["age_sec"] = age
            pose_copy.pop("monotonic", None)
            if age is not None and age > 5.0:
                pose_copy["stale"] = True
            else:
                pose_copy["stale"] = False
            return {
                "connected": True,
                "uav_id": "UAV-01",
                "timestamp": time.time(),
                "ros_connected": self.ros_connected,
                "seg_source": self.seg_url_active,
                "pose": pose_copy,
                "trajectory": list(self.trajectory),
                "segmentation": dict(self.segmentation),
                "lora": dict(self.lora),
                "captures": list(self.captures),
            }


def start_ros_thread(state: BridgeState, custom_pose_topic: Optional[str]) -> threading.Thread:
    """Attach to ROS1 Noetic pose & LoRa topics whenever roscore is available."""

    def _worker() -> None:
        try:
            import rosgraph
            import rospy
            from geometry_msgs.msg import PoseStamped
            from nav_msgs.msg import Odometry
            from std_msgs.msg import String, UInt8
        except Exception as exc:
            print(f"[ROS] ROS1 Python packages unavailable ({exc}); running HTTP/camera-only.", flush=True)
            return

        while True:
            try:
                if rosgraph.is_master_online():
                    break
            except Exception:
                pass
            time.sleep(2.0)

        try:
            rospy.init_node("uav_gateway_bridge", anonymous=True, disable_signals=True)
            state.ros_connected = True
            print("[ROS] Connected to ROS1 master; subscribing to pose & LoRa topics.", flush=True)

            def _make_odom_cb(topic_name: str, prio: int):
                def _cb(msg: Odometry) -> None:
                    p = msg.pose.pose.position
                    q = msg.pose.pose.orientation
                    yaw = quat_to_yaw(q.x, q.y, q.z, q.w)
                    frame = msg.header.frame_id or "camera_init"
                    state.update_pose(p.x, p.y, p.z, yaw, topic_name, frame, priority=prio)
                return _cb

            def _make_pose_cb(topic_name: str, prio: int):
                def _cb(msg: PoseStamped) -> None:
                    p = msg.pose.position
                    q = msg.pose.orientation
                    yaw = quat_to_yaw(q.x, q.y, q.z, q.w)
                    frame = msg.header.frame_id or "camera_init"
                    state.update_pose(p.x, p.y, p.z, yaw, topic_name, frame, priority=prio)
                return _cb

            if custom_pose_topic:
                rospy.Subscriber(custom_pose_topic, Odometry, _make_odom_cb(custom_pose_topic, 0), queue_size=10)
            rospy.Subscriber("/riskmap_lio/odometry", Odometry, _make_odom_cb("/riskmap_lio/odometry", 1), queue_size=10)
            rospy.Subscriber("/Odometry", Odometry, _make_odom_cb("/Odometry", 2), queue_size=10)
            rospy.Subscriber("/mavros/local_position/odom", Odometry, _make_odom_cb("/mavros/local_position/odom", 3), queue_size=10)
            rospy.Subscriber("/mavros/local_position/pose", PoseStamped, _make_pose_cb("/mavros/local_position/pose", 4), queue_size=10)
            rospy.Subscriber("/mavros/vision_pose/pose", PoseStamped, _make_pose_cb("/mavros/vision_pose/pose", 5), queue_size=10)

            def _on_target(msg: UInt8) -> None:
                with state.lock:
                    state.lora["target_point_id"] = int(msg.data)
                    state.lora["online"] = True

            def _on_status(msg: String) -> None:
                try:
                    data = json.loads(msg.data)
                    with state.lock:
                        state.lora["online"] = True
                        state.lora["target_point_id"] = int(data.get("target_point_id", 0))
                        state.lora["active_risk_points"] = list(data.get("active_risk_points", []))
                except Exception:
                    pass

            rospy.Subscriber("/cave_lora/target_point_id", UInt8, _on_target, queue_size=10)
            rospy.Subscriber("/cave_lora/node_status_json", String, _on_status, queue_size=10)

            while not rospy.is_shutdown():
                time.sleep(0.5)
        except Exception as exc:
            print(f"[ROS] Subscriber loop ended: {exc}", flush=True)
            state.ros_connected = False

    t = threading.Thread(target=_worker, daemon=True, name="ros-bridge")
    t.start()
    return t


def start_seg_poller(
    state: BridgeState, seg_urls: List[str], stop_event: threading.Event
) -> threading.Thread:
    """Poll local camera_live.py /status.json and auto-capture defect frames."""

    def _fetch_bytes(url: str, timeout: float = 0.8) -> Optional[bytes]:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                return resp.read(5_000_000)
        except Exception:
            return None

    def _worker() -> None:
        active_url: Optional[str] = None
        while not stop_event.is_set():
            candidates = [active_url] + [u for u in seg_urls if u != active_url] if active_url else list(seg_urls)
            got = False
            for base in candidates:
                raw = _fetch_bytes(f"{base}/status.json", timeout=0.6)
                if raw is None:
                    continue
                try:
                    status = json.loads(raw.decode("utf-8"))
                except Exception:
                    continue
                active_url = base
                got = True
                should_capture = state.update_segmentation(base, status)
                if should_capture:
                    jpg = _fetch_bytes(f"{base}/latest.jpg", timeout=1.0)
                    if jpg and jpg.startswith(b"\xff\xd8\xff"):
                        cap = state.save_capture(jpg, manual=False)
                        print(
                            f"[CAPTURE] auto id={cap['id']} defect={cap['defect']} "
                            f"node=S{cap['nodeId']:02d} conf={cap['confidence']}",
                            flush=True,
                        )
                break
            if not got:
                state.update_segmentation(None, None)
            stop_event.wait(0.2 if got else 1.0)

    t = threading.Thread(target=_worker, daemon=True, name="seg-poller")
    t.start()
    return t


def start_push_worker(
    state: BridgeState, stop_event: threading.Event
) -> Optional[threading.Thread]:
    if not state.push_gateway:
        return None

    def _worker() -> None:
        while not stop_event.is_set():
            snap = state.snapshot()
            req = urllib.request.Request(
                f"{state.push_gateway}/api/uav/telemetry",
                data=json.dumps(snap, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=1.0):
                    pass
            except Exception:
                pass
            stop_event.wait(0.2)

    t = threading.Thread(target=_worker, daemon=True, name="gateway-pusher")
    t.start()
    return t


def start_sim_pose_thread(
    state: BridgeState, stop_event: threading.Event
) -> threading.Thread:
    """Optional simulated UAV flight inside the U-shaped cave corridor for testing."""
    waypoints = [
        (-2.5, 0.2, 1.1),
        (0.0, -0.5, 1.1),
        (3.0, -1.2, 1.15),
        (7.0, -2.2, 1.25),
        (12.0, -2.2, 1.35),
        (14.3, 0.8, 1.35),
        (12.0, 2.8, 1.35),
        (7.0, 3.2, 1.3),
        (2.0, 2.5, 1.15),
        (-2.0, 1.8, 1.1),
    ]

    def _worker() -> None:
        idx = 0
        t_seg = 0.0
        step = 0.1
        while not stop_event.is_set():
            a = waypoints[idx % len(waypoints)]
            b = waypoints[(idx + 1) % len(waypoints)]
            dist = max(0.1, math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2))
            dur = dist / 0.8
            u = min(1.0, t_seg / dur)
            x = a[0] + (b[0] - a[0]) * u
            y = a[1] + (b[1] - a[1]) * u
            z = a[2] + (b[2] - a[2]) * u
            yaw = math.atan2(b[1] - a[1], b[0] - a[0])
            state.update_pose(x, y, z, yaw, "/sim/odometry", "camera_init", priority=10)
            t_seg += step
            if t_seg >= dur:
                t_seg = 0.0
                idx += 1
            stop_event.wait(step)

    t = threading.Thread(target=_worker, daemon=True, name="sim-pose")
    t.start()
    return t


def make_handler(state: BridgeState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def _send_json(self, payload: Any, code: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/", "/health", "/api/health"):
                self._send_json({
                    "ok": True,
                    "service": "uav-gateway-bridge",
                    "ros_connected": state.ros_connected,
                    "seg_source": state.seg_url_active,
                })
                return

            if path == "/api/uav/telemetry":
                self._send_json(state.snapshot())
                return

            if path == "/api/uav/latest.jpg":
                seg_url = state.seg_url_active
                if not seg_url:
                    self.send_error(503, "Segmentation camera_live.py offline")
                    return
                try:
                    with urllib.request.urlopen(f"{seg_url}/latest.jpg", timeout=1.5) as resp:
                        data = resp.read(5_000_000)
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except Exception as exc:
                    self.send_error(503, f"Segmentation frame error: {exc}")
                return

            if path == "/api/uav/stream.mjpg":
                seg_url = state.seg_url_active
                if not seg_url:
                    self.send_error(503, "Segmentation camera_live.py offline")
                    return
                try:
                    upstream = urllib.request.urlopen(f"{seg_url}/stream.mjpg", timeout=5.0)
                except Exception as exc:
                    self.send_error(503, f"Upstream stream error: {exc}")
                    return
                try:
                    self.send_response(200)
                    self.send_header(
                        "Content-Type",
                        upstream.headers.get(
                            "Content-Type",
                            "multipart/x-mixed-replace; boundary=frame",
                        ),
                    )
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    while True:
                        chunk = upstream.read(16384)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    try:
                        upstream.close()
                    except Exception:
                        pass
                return

            if path.startswith("/api/uav/captures/"):
                name = os.path.basename(path)
                file_path = state.capture_dir / name
                if not name.endswith(".jpg") or not file_path.is_file():
                    self.send_error(404)
                    return
                data = file_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            self.send_error(404)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(min(length, 2_000_000)) if length > 0 else b""

            if path == "/api/uav/reset_trajectory":
                state.reset_trajectory()
                self._send_json({"ok": True})
                return

            if path == "/api/uav/capture":
                seg_url = state.seg_url_active
                if not seg_url:
                    self._send_json({"error": "Segmentation server offline"}, 503)
                    return
                try:
                    with urllib.request.urlopen(f"{seg_url}/latest.jpg", timeout=1.5) as resp:
                        jpg = resp.read(5_000_000)
                    if not jpg.startswith(b"\xff\xd8\xff"):
                        raise ValueError("Invalid JPEG frame")
                    item = state.save_capture(jpg, manual=True)
                    self._send_json(item, 201)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 503)
                return

            if path == "/api/uav/pose":
                try:
                    data = json.loads(body.decode("utf-8"))
                    state.update_pose(
                        float(data["x"]),
                        float(data["y"]),
                        float(data.get("z", 1.1)),
                        float(data.get("yaw", 0.0)),
                        topic=str(data.get("topic", "/http/pose")),
                        frame=str(data.get("frame", "camera_init")),
                        priority=0,
                    )
                    self._send_json({"ok": True})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            self.send_error(404)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument(
        "--seg-url",
        default="",
        help="Explicit camera_live.py base URL (default: auto-probe :8080 and :8000)",
    )
    parser.add_argument("--pose-topic", default="", help="Optional extra nav_msgs/Odometry topic")
    parser.add_argument("--offset-x", type=float, default=0.0)
    parser.add_argument("--offset-y", type=float, default=0.0)
    parser.add_argument("--offset-z", type=float, default=0.0)
    parser.add_argument("--yaw-offset-deg", type=float, default=0.0)
    parser.add_argument(
        "--capture-dir",
        type=pathlib.Path,
        default=pathlib.Path.home() / "cave_lora_logs" / "captures",
    )
    parser.add_argument("--auto-capture-sec", type=float, default=4.0)
    parser.add_argument("--push-gateway", default="", help="Optional gateway URL to push telemetry/evidence")
    parser.add_argument(
        "--simulate-pose",
        action="store_true",
        help="Generate simulated UAV flight trajectory inside cave corridor (for offline testing)",
    )
    args = parser.parse_args()

    seg_urls = (
        [args.seg_url.rstrip("/")]
        if args.seg_url
        else ["http://127.0.0.1:8080", "http://127.0.0.1:8000"]
    )

    state = BridgeState(
        capture_dir=args.capture_dir,
        offset_xyz=(args.offset_x, args.offset_y, args.offset_z),
        yaw_offset_deg=args.yaw_offset_deg,
        auto_capture_interval_sec=args.auto_capture_sec,
        push_gateway=args.push_gateway or None,
    )

    stop_event = threading.Event()
    start_ros_thread(state, args.pose_topic or None)
    start_seg_poller(state, seg_urls, stop_event)
    start_push_worker(state, stop_event)
    if args.simulate_pose:
        start_sim_pose_thread(state, stop_event)

    server = ThreadingHTTPServer((args.bind, args.port), make_handler(state))
    server.daemon_threads = True

    def _stop(_sig: int, _frame: Any) -> None:
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"UAV Gateway Bridge READY: http://{args.bind}:{args.port} "
        f"(seg candidates={seg_urls}, push={state.push_gateway or 'disabled'})",
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        stop_event.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
