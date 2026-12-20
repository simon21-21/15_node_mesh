#!/usr/bin/env python3
"""On-demand hover TPSegFormer segmentation + Wi-Fi blackout-resilient uploader.

Key properties:
  1. Single-owner D435i safe: subscribes to ROS /camera/color/image_raw/compressed
     (published by realsense2_camera) instead of opening /dev/video* directly.
  2. Zero in-flight GPU load: TensorRT engine loads once at startup and stays
     completely idle until triggered during hover via POST http://127.0.0.1:8092/segment.
  3. Wi-Fi blackout resilient (Store-and-Forward):
     - Every hover capture is saved immediately to <mission_dir>/captures/ and
       persisted atomically to <mission_dir>/upload_queue/queue.json.
     - Background thread retries pushing pending captures to --frontend-url
       (POST /api/evidence & POST /api/uav/telemetry) every 2s whenever Wi-Fi recovers.
     - Also serves the standard :8090 pull API (GET /api/uav/telemetry &
       GET /api/uav/captures/<id>.jpg) so cave_monitor automatically pulls all
       accumulated captures upon Wi-Fi reconnect even if --frontend-url is unset.
"""
import argparse
import base64
import json
import math
import os
import pathlib
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple


def quat_to_yaw(qx: float, qy: float, qz: float, qw: float) -> float:
    siny = 2.0 * (qw * qz + qx * qy)
    cosy = 1.0 - 2.0 * (qy * qy + qz * qz)
    return math.atan2(siny, cosy)


class PersistentUploadQueue:
    """Crash-safe, Wi-Fi-outage-resilient store-and-forward queue for hover captures."""

    def __init__(self, queue_file: pathlib.Path, frontend_url: Optional[str] = None, vehicle_id: str = "UAV-01") -> None:
        self.lock = threading.RLock()
        self.queue_file = queue_file
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)
        self.frontend_url = frontend_url.rstrip("/") if frontend_url else None
        self.vehicle_id = vehicle_id
        self.items: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if self.queue_file.is_file():
            try:
                data = json.loads(self.queue_file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.items = data
            except Exception:
                self.items = []

    def _save(self) -> None:
        tmp = self.queue_file.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(json.dumps(self.items, indent=2, ensure_ascii=False) + "\n")
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        tmp.replace(self.queue_file)

    def enqueue(self, capture_meta: Dict[str, Any], image_path: pathlib.Path) -> Dict[str, Any]:
        with self.lock:
            entry = {
                "id": capture_meta["id"],
                "capture": capture_meta,
                "image_path": str(image_path),
                "enqueued_at": time.time(),
                "uploaded": False,
                "uploaded_at": None,
                "attempts": 0,
                "last_error": None,
            }
            self.items.append(entry)
            self._save()
            return entry

    def stats(self) -> Dict[str, int]:
        with self.lock:
            uploaded = sum(1 for x in self.items if x.get("uploaded"))
            return {"total": len(self.items), "uploaded": uploaded, "pending": len(self.items) - uploaded}

    def all_captures(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [dict(x["capture"]) for x in self.items]

    def flush_once(self, timeout_s: float = 2.5) -> int:
        """Attempt to push all pending captures to frontend_url; returns number uploaded this pass."""
        if not self.frontend_url:
            return 0
        with self.lock:
            pending = [x for x in self.items if not x.get("uploaded")]
        if not pending:
            return 0
        sent = 0
        for entry in pending:
            img_path = pathlib.Path(entry["image_path"])
            if not img_path.is_file():
                with self.lock:
                    entry["last_error"] = "image_file_missing"
                    self._save()
                continue
            cap = entry["capture"]
            try:
                b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
                payload = {
                    "nodeId": int(cap["nodeId"]),
                    "image_base64": b64,
                    "mime": "image/jpeg",
                    "defect": cap.get("defect", "现场检测"),
                    "defect_en": cap.get("defect_en", "INSPECTION"),
                    "confidence": cap.get("confidence", 0.9),
                    "caption": cap.get("caption", ""),
                    "position": cap.get("position"),
                    "simulated": bool(cap.get("simulated", False)),
                }
                req = urllib.request.Request(
                    self.frontend_url + "/api/evidence",
                    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                    if 200 <= resp.status < 300:
                        # Also push confirmed hover/stop visual decision (positive OR negative)
                        # to /api/uav/telemetry (or /api/ugv/telemetry) so the Bayesian
                        # visual-to-period controller immediately issues Boost or Relax over LoRa!
                        try:
                            is_ugv = self.vehicle_id.upper().startswith("UGV")
                            telem_ep = "/api/ugv/telemetry" if is_ugv else "/api/uav/telemetry"
                            pos = cap["position"]
                            age = max(0.0, time.time() - float(cap["timestamp"]))
                            if not cap.get("pose_valid", False):
                                raise ValueError("Capture lacks verified pose")
                            crack_r = float(cap["crack_ratio"])
                            peel_r = float(cap["peeling_ratio"])
                            telem = {
                                "connected": True,
                                "vehicle_id": self.vehicle_id,
                                "uav_id": self.vehicle_id,
                                "simulated": bool(cap.get("simulated", False)),
                                "hover_confirmed": True,
                                "target_node_id": int(cap["nodeId"]),
                                "pose": {
                                    "valid": True,
                                    "stale": False,
                                    "age_sec": age,
                                    "x": float(pos["x"]),
                                    "y": float(pos["y"]),
                                    "z": float(pos.get("z", 1.1)),
                                },
                                "segmentation": {
                                    "online": True,
                                    "simulated": bool(cap.get("simulated", False)),
                                    "hover_confirmed": True,
                                    "frame": int(cap["frame"]),
                                    "timestamp": cap.get("timestamp"),
                                    "confidence_source": cap.get("confidence_source", "area_proxy"),
                                    "defect_detected": bool(crack_r >= 0.002 or peel_r >= 0.002),
                                    "crack_ratio": crack_r,
                                    "peeling_ratio": peel_r,
                                    "confidence": cap.get("confidence"),
                                    "defect_cn": str(cap.get("defect", "现场检测")),
                                    "target_node_id": int(cap["nodeId"]),
                                },
                            }
                            treq = urllib.request.Request(
                                self.frontend_url + telem_ep,
                                data=json.dumps(telem, ensure_ascii=False).encode("utf-8"),
                                headers={"Content-Type": "application/json"},
                                method="POST",
                            )
                            with urllib.request.urlopen(treq, timeout=timeout_s):
                                pass
                        except Exception:
                            pass
                        with self.lock:
                            entry["uploaded"] = True
                            entry["uploaded_at"] = time.time()
                            entry["attempts"] = int(entry.get("attempts", 0)) + 1
                            entry["last_error"] = None
                            self._save()
                        sent += 1
            except Exception as exc:
                with self.lock:
                    entry["attempts"] = int(entry.get("attempts", 0)) + 1
                    entry["last_error"] = str(exc)[:160]
                    self._save()
                # Wi-Fi likely offline right now; stop early and retry on next cycle
                break
        return sent


class HoverSegService:
    """Holds latest ROS D435i frame, pose, lazy-triggered TensorRT runner, and upload queue."""

    def __init__(
        self,
        mission_dir: pathlib.Path,
        seg_dir: pathlib.Path,
        frontend_url: Optional[str] = None,
        mock_mode: bool = False,
        camera_topic: str = "/camera/color/image_raw/compressed",
        pose_topic: str = "/mavros/local_position/odom",
        fallback_pose_topic: str = "/riskmap_lio/odometry",
        vehicle_id: str = "UAV-01",
    ) -> None:
        self.lock = threading.RLock()
        self.seg_lock = threading.Lock()
        self.mission_dir = mission_dir
        self.capture_dir = mission_dir / "captures"
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.vehicle_id = str(vehicle_id or "UAV-01")
        self.queue = PersistentUploadQueue(
            mission_dir / "upload_queue" / "queue.json",
            frontend_url=frontend_url,
            vehicle_id=self.vehicle_id,
        )
        self.frontend_url = frontend_url.rstrip("/") if frontend_url else None
        self.mock_mode = mock_mode
        self.seg_dir = seg_dir
        self.camera_topic = camera_topic
        self.pose_topic = pose_topic
        self.fallback_pose_topic = fallback_pose_topic

        self.latest_jpg: Optional[bytes] = None
        self.latest_img_wall: float = 0.0
        self.img_seq: int = 0
        self.seg_frame_seq: int = 0
        self.pose_wall: float = 0.0
        self.img_cond = threading.Condition()

        self.pose: Dict[str, Any] = {"valid": False, "stale": False, "age_sec": 999.0, "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "fusion_mode": "LIDAR_ONLY"}
        self.trajectory: deque = deque(maxlen=2000)
        self._last_traj_pt: Optional[Tuple[float, float, float]] = None
        self.last_seg_status: Dict[str, Any] = {
            "online": True,
            "mode": "on_demand_hover",
            "defect_detected": False,
            "crack_ratio": 0.0,
            "peeling_ratio": 0.0,
            "confidence": None,
            "infer_ms": None,
        }
        self.hover_status: Dict[str, Any] = {"state": "IDLE", "captures_sent": 0}

        self.runner = None
        self.meta: Optional[Dict[str, Any]] = None
        self.model_ready = False
        self.model_error: Optional[str] = None

    def load_model(self) -> None:
        if self.mock_mode:
            self.model_ready = True
            return
        try:
            import numpy as np

            sys.path.insert(0, str(self.seg_dir))
            from infer import TensorRTRunner, resolve_model

            class _Args:
                engine = None
                metadata = None
                model_config = str(self.seg_dir / "active_model.json")

            engine, metadata = resolve_model(_Args())
            self.meta = json.loads(metadata.read_text())
            self.runner = TensorRTRunner(engine)
            for _ in range(2):
                self.runner(np.zeros(self.meta["input_shape"], np.float32))
            self.model_ready = True
            print(f"[hover_seg] TensorRT engine loaded & warmed up (idle until hover trigger).", flush=True)
        except Exception as exc:
            self.model_error = str(exc)
            print(f"[hover_seg] ERROR loading TensorRT engine: {exc}", file=sys.stderr, flush=True)

    def on_compressed_image(self, jpg_bytes: bytes) -> None:
        with self.img_cond:
            self.latest_jpg = jpg_bytes
            self.latest_img_wall = time.monotonic()
            self.img_seq += 1
            self.img_cond.notify_all()

    def on_pose(self, x: float, y: float, z: float, yaw: float, topic: str) -> None:
        with self.lock:
            self.pose_wall = time.monotonic()
            self.pose = {
                "valid": True,
                "stale": False,
                "age_sec": 0.0,
                "x": round(x, 3),
                "y": round(y, 3),
                "z": round(z, 3),
                "yaw": round(yaw, 4),
                "topic": topic,
                "fusion_mode": "LIDAR_ONLY",
            }
            if self._last_traj_pt is None or math.sqrt(
                (x - self._last_traj_pt[0]) ** 2 + (y - self._last_traj_pt[1]) ** 2 + (z - self._last_traj_pt[2]) ** 2
            ) >= 0.08:
                self.trajectory.append([round(x, 3), round(y, 3), round(z, 3), round(time.time(), 2)])
                self._last_traj_pt = (x, y, z)

    def _collect_fresh_frames(self, burst_frames: int, timeout_s: float = 3.0) -> List[Tuple[bytes, float]]:
        frames: List[Tuple[bytes, float]] = []
        deadline = time.monotonic() + timeout_s
        with self.img_cond:
            last_seq = self.img_seq
            if self.latest_jpg is not None and (time.monotonic() - self.latest_img_wall) <= 1.0:
                frames.append((self.latest_jpg, self.latest_img_wall))
            while len(frames) < max(1, burst_frames) and time.monotonic() < deadline:
                rem = max(0.05, deadline - time.monotonic())
                self.img_cond.wait(timeout=rem)
                if self.img_seq > last_seq and self.latest_jpg is not None:
                    frames.append((self.latest_jpg, self.latest_img_wall))
                    last_seq = self.img_seq
        return frames

    def trigger_hover_segment(
        self,
        target_id: int = 1,
        node_id: int = 14,
        label: str = "悬停目标",
        pose_override: Optional[Dict[str, float]] = None,
        burst_frames: int = 3,
    ) -> Dict[str, Any]:
        """Run on-demand TPSegFormer segmentation on fresh hover frames and enqueue for Wi-Fi upload."""
        with self.seg_lock:
            self.hover_status["state"] = "HOVER_SEGMENTING"
            pose = dict(pose_override) if pose_override else dict(self.pose)
            pose_valid = (all(k in pose for k in ("x", "y")) and not pose.get("stale")
                          and (pose.get("valid", True) if pose_override else
                               pose.get("valid", False) and time.monotonic() - self.pose_wall <= 5))
            pos_dict = {
                "x": float(pose.get("x", 0.0)),
                "y": float(pose.get("y", 0.0)),
                "z": float(pose.get("z", 1.1)),
            }

            if self.mock_mode:
                # Minimal synthetic JPEG for unit tests / dry-run without GPU or camera
                cap_id = uuid.uuid4().hex[:12]
                out_jpg = self.capture_dir / f"{cap_id}.jpg"
                out_jpg.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9")
                cap_meta = {
                    "id": cap_id,
                    "target_id": target_id,
                    "nodeId": int(node_id),
                    "node_name": label,
                    "url": f"/api/uav/captures/{cap_id}.jpg",
                    "position": pos_dict,
                    "crack_ratio": 0.012,
                    "peeling_ratio": 0.0,
                    "defect": "裂缝 Crack (dry-run)",
                    "defect_en": "CRACK",
                    "confidence": 0.92,
                    "infer_ms": 1.0,
                    "caption": f"{label} · dry-run 模拟分割",
                    "timestamp": time.time(),
                    "simulated": True,
                }
                self.queue.enqueue(cap_meta, out_jpg)
                self.hover_status = {"state": "HOVER_SENT", "captures_sent": self.queue.stats()["total"]}
                return {"ok": True, "capture": cap_meta, "queue": self.queue.stats()}

            if not self.model_ready or self.runner is None or self.meta is None:
                self.hover_status["state"] = "ERROR"
                return {"ok": False, "error": self.model_error or "TensorRT model not loaded"}

            raw_frames = self._collect_fresh_frames(burst_frames=burst_frames, timeout_s=3.5)
            if not raw_frames:
                self.hover_status["state"] = "NO_CAMERA_FRAME"
                return {"ok": False, "error": "No fresh D435i frame received within timeout"}

            import cv2
            import numpy as np

            sys.path.insert(0, str(self.seg_dir))
            from infer import segment

            best = None
            for jpg, received in raw_frames:
                img = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    continue
                mask, overlay, infer_ms = segment(self.runner, img, self.meta)
                total = max(1, mask.size)
                crack_ratio = float(np.count_nonzero(mask == 1)) / total
                peel_ratio = float(np.count_nonzero(mask == 2)) / total
                sharp = float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
                score = (crack_ratio + peel_ratio) * 1000.0 + min(sharp, 300.0) * 0.01
                if best is None or score > best["score"]:
                    best = {
                        "score": score,
                        "raw": img,
                        "overlay": overlay,
                        "crack_ratio": crack_ratio,
                        "peeling_ratio": peel_ratio,
                        "infer_ms": infer_ms,
                        "sharpness": sharp,
                        "received": received,
                    }

            if best is None:
                self.hover_status["state"] = "DECODE_ERROR"
                return {"ok": False, "error": "Failed to decode camera frames"}

            crack_r = best["crack_ratio"]
            peel_r = best["peeling_ratio"]
            has_c = crack_r >= 0.002
            has_p = peel_r >= 0.002
            if has_c and has_p:
                defect_cn, defect_en = "裂缝 + 剥落", "CRACK + PEELING"
            elif has_c:
                defect_cn, defect_en = "裂缝 Crack", "CRACK"
            elif has_p:
                defect_cn, defect_en = "剥落 Peeling", "PEELING"
            else:
                defect_cn, defect_en = "未见明显缺陷", "NORMAL"
            conf = round(min(0.97, 0.78 + min(0.19, (crack_r + peel_r) * 12.0)), 2) if (has_c or has_p) else 0.85

            overlay = best["overlay"]
            ascii_label = f"Board {int(target_id)} (S{int(node_id):02d})"
            banner = f"{ascii_label} | Crack {crack_r*100:.2f}% | Peeling {peel_r*100:.2f}% | {best['infer_ms']:.0f}ms"
            cv2.rectangle(overlay, (0, 0), (overlay.shape[1], 34), (12, 22, 16), -1)
            cv2.putText(overlay, banner, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (130, 255, 200), 2)

            cap_id = uuid.uuid4().hex[:12]
            raw_path = self.capture_dir / f"{cap_id}_raw.jpg"
            seg_path = self.capture_dir / f"{cap_id}.jpg"
            cv2.imwrite(str(raw_path), best["raw"], [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            cv2.imwrite(str(seg_path), overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 90])

            self.seg_frame_seq += 1
            cap_meta = {
                "id": cap_id,
                "frame": self.seg_frame_seq,
                "vehicle_id": self.vehicle_id,
                "target_id": int(target_id),
                "nodeId": int(node_id),
                "node_name": label,
                "url": f"/api/uav/captures/{cap_id}.jpg",
                "position": pos_dict,
                "pose_valid": bool(pose_valid),
                "crack_ratio": round(crack_r, 5),
                "peeling_ratio": round(peel_r, 5),
                "defect": defect_cn,
                "defect_en": defect_en,
                "confidence": conf,
                "confidence_source": "area_proxy",
                "infer_ms": round(best["infer_ms"], 1),
                "caption": f"[{self.vehicle_id}] {label} 悬停实测分割 · 裂缝 {crack_r*100:.2f}% / 剥落 {peel_r*100:.2f}% · ({pos_dict['x']:.2f}, {pos_dict['y']:.2f}, {pos_dict['z']:.2f}) m",
                "timestamp": time.time() - (time.monotonic() - best["received"]),
                "simulated": False,
            }
            self.queue.enqueue(cap_meta, seg_path)
            with self.lock:
                self.last_seg_status = {
                    "online": bool(pose_valid),
                    "simulated": False,
                    "mode": "on_demand_hover",
                    "frame": self.seg_frame_seq,
                    "timestamp": cap_meta["timestamp"],
                    "hover_confirmed": True,
                    "target_node_id": int(node_id),
                    "defect_detected": (has_c or has_p),
                    "defect_cn": defect_cn,
                    "crack_ratio": cap_meta["crack_ratio"],
                    "peeling_ratio": cap_meta["peeling_ratio"],
                    "confidence": conf,
                    "confidence_source": "area_proxy",
                    "infer_ms": cap_meta["infer_ms"],
                }
                self.hover_status = {"state": "HOVER_SENT", "captures_sent": self.queue.stats()["total"]}

            # Best-effort immediate push (non-blocking if Wi-Fi is out in tunnel!)
            threading.Thread(target=self.queue.flush_once, kwargs={"timeout_s": 1.8}, daemon=True).start()
            return {"ok": True, "capture": cap_meta, "queue": self.queue.stats()}

    def telemetry_payload(self) -> Dict[str, Any]:
        with self.lock:
            pose_copy = dict(self.pose)
            if self.pose_wall > 0:
                age = round(max(0.0, time.monotonic() - self.pose_wall), 2)
                pose_copy["age_sec"] = age
                pose_copy["stale"] = age > 5.0
            return {
                "connected": True,
                "vehicle_id": self.vehicle_id,
                "uav_id": self.vehicle_id,
                "timestamp": time.time(),
                "ros_connected": True,
                "pose": pose_copy,
                "trajectory": list(self.trajectory),
                "segmentation": dict(self.last_seg_status),
                "hover": dict(self.hover_status),
                "captures": self.queue.all_captures(),
                "upload_queue": self.queue.stats(),
                "mission": {"dir": str(self.mission_dir), "recorded_points": len(self.trajectory)},
            }

    def push_telemetry_once(self, timeout_s: float = 1.5) -> bool:
        if not self.frontend_url:
            return False
        try:
            endpoint = "/api/ugv/telemetry" if self.vehicle_id.upper().startswith("UGV") else "/api/uav/telemetry"
            body = json.dumps(self.telemetry_payload(), ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                self.frontend_url + endpoint,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False


def make_handler(svc: HoverSegService):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _json(self, obj: Any, status: int = 200) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/health":
                cam_age = round(time.monotonic() - svc.latest_img_wall, 2) if svc.latest_img_wall > 0 else None
                self._json(
                    {
                        "ok": True,
                        "model_ready": svc.model_ready,
                        "model_error": svc.model_error,
                        "camera_ready": svc.mock_mode or (cam_age is not None and cam_age < 3.0),
                        "camera_age_s": cam_age,
                        "pose_valid": bool(svc.pose.get("valid")),
                        "queue": svc.queue.stats(),
                    }
                )
                return
            if path == "/api/uav/telemetry":
                self._json(svc.telemetry_payload())
                return
            if path.startswith("/api/uav/captures/"):
                name = pathlib.Path(path).name
                if "/" in name or "\\" in name or not name.endswith(".jpg"):
                    self.send_error(400)
                    return
                f = svc.capture_dir / name
                if not f.is_file():
                    self.send_error(404)
                    return
                data = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_error(404)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = {}
            if length > 0:
                try:
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                except Exception:
                    body = {}
            if path in ("/segment", "/api/uav/capture"):
                res = svc.trigger_hover_segment(
                    target_id=int(body.get("target_id", 1)),
                    node_id=int(body.get("node_id", 14)),
                    label=str(body.get("label", "手动抓拍")),
                    pose_override=body.get("pose"),
                    burst_frames=int(body.get("burst_frames", 3)),
                )
                self._json(res, 200 if res.get("ok") else 503)
                return
            if path == "/flush":
                sent = svc.queue.flush_once()
                self._json({"ok": True, "flushed": sent, "queue": svc.queue.stats()})
                return
            if path == "/api/uav/reset_trajectory":
                with svc.lock:
                    svc.trajectory.clear()
                    svc._last_traj_pt = None
                self._json({"ok": True})
                return
            self.send_error(404)

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mission-dir", required=True, help="Mission directory for captures and persistent upload queue")
    ap.add_argument("--seg-dir", default="/home/nvidia/28com_uav_riskmap/tpsegformer")
    ap.add_argument("--frontend-url", default="", help="Optional cave_monitor URL (e.g. http://100.78.x.x:8790) for proactive push")
    ap.add_argument("--port", type=int, default=8090, help="HTTP port serving both /segment trigger and /api/uav/telemetry")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--camera-topic", default="/camera/color/image_raw/compressed")
    ap.add_argument("--pose-topic", default="/mavros/local_position/odom")
    ap.add_argument("--fallback-pose-topic", default="/riskmap_lio/odometry")
    ap.add_argument("--vehicle-id", default="UAV-01", help="Platform ID: UAV-01 or UGV-01")
    ap.add_argument("--mock", action="store_true", help="Run without ROS or TensorRT for dry-run / testing")
    args = ap.parse_args()

    svc = HoverSegService(
        mission_dir=pathlib.Path(args.mission_dir),
        seg_dir=pathlib.Path(args.seg_dir),
        frontend_url=args.frontend_url or None,
        mock_mode=args.mock,
        camera_topic=args.camera_topic,
        pose_topic=args.pose_topic,
        fallback_pose_topic=args.fallback_pose_topic,
        vehicle_id=args.vehicle_id,
    )
    svc.load_model()

    if not args.mock:
        import rospy
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import CompressedImage

        rospy.init_node("hover_seg_uploader", anonymous=False)
        rospy.Subscriber(args.camera_topic, CompressedImage, lambda msg: svc.on_compressed_image(bytes(msg.data)), queue_size=2)
        has_primary = {"ok": False}

        def _cb_primary(msg):
            has_primary["ok"] = True
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            svc.on_pose(float(p.x), float(p.y), float(p.z), quat_to_yaw(q.x, q.y, q.z, q.w), args.pose_topic)

        def _cb_fallback(msg):
            if not has_primary["ok"]:
                p = msg.pose.pose.position
                q = msg.pose.pose.orientation
                svc.on_pose(float(p.x), float(p.y), float(p.z), quat_to_yaw(q.x, q.y, q.z, q.w), args.fallback_pose_topic)

        rospy.Subscriber(args.pose_topic, Odometry, _cb_primary, queue_size=10)
        rospy.Subscriber(args.fallback_pose_topic, Odometry, _cb_fallback, queue_size=10)

    stop_evt = threading.Event()

    def _uploader_loop():
        while not stop_evt.is_set():
            try:
                sent = svc.queue.flush_once(timeout_s=2.0)
                if sent > 0:
                    print(f"[hover_seg] Wi-Fi recovered: flushed {sent} queued capture(s) to {svc.frontend_url}", flush=True)
                svc.push_telemetry_once(timeout_s=1.2)
            except Exception:
                pass
            stop_evt.wait(2.0)

    threading.Thread(target=_uploader_loop, daemon=True).start()

    server = ThreadingHTTPServer((args.bind, args.port), make_handler(svc))
    print(f"[hover_seg] Listening on http://{args.bind}:{args.port} (frontend={args.frontend_url or 'pull-only'})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_evt.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
