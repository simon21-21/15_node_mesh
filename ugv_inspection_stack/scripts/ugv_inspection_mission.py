#!/usr/bin/env python3
"""UGV LoRa-triggered autonomous tunnel inspection mission (U-tunnel opposite arm).

Uses the exact same TPSegFormer segmentation service (hover_seg_uploader.py --vehicle-id UGV-01)
as the UAV, receives fixed-node risk values over passive LoRa sniffer N16 (/cave_lora/node_status_json),
dispatches the UGV to triggered high-risk points on its assigned U-tunnel arm, runs visual crack/peeling
segmentation at each stop, pushes confirmed positive OR negative results back to the ground gateway
(triggering Bayesian Boost or Relax frequency adjustment on the fixed node), and returns to start.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional


def load_config(path: pathlib.Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return json.loads(text)
    try:
        import yaml  # type: ignore
        return yaml.safe_load(text)
    except ImportError:
        return json.loads(text)


def parse_lora_risk_snapshot(raw_json: str) -> Dict[int, float]:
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
    else:
        for k, v in obj.items():
            try:
                out[int(k)] = float(v)
            except (TypeError, ValueError):
                pass
    return out


def resolve_ugv_targets(
    cfg: Dict[str, Any],
    *,
    cli_targets: Optional[List[int]] = None,
    lora_risks: Optional[Dict[int, float]] = None,
) -> List[Dict[str, Any]]:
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
        assigned = set(int(x) for x in (cfg.get("assigned_nodes") or []))
        ranked = []
        for tid, tcfg in targets_map.items():
            nid = int(tcfg.get("node_id", -1))
            if assigned and nid not in assigned:
                continue
            sc = float(lora_risks.get(nid, 0.0))
            if sc >= thresh:
                ranked.append((sc, tid))
        ranked.sort(reverse=True)
        selected_ids = sorted(
            [tid for _sc, tid in ranked[:max_n]],
            key=lambda tid: int(targets_map[tid].get("corridor_index", tid)),
        )
    else:
        selected_ids = sorted(targets_map.keys())[: int(cfg.get("lora_max_targets", 3))]

    if not selected_ids:
        raise ValueError("No UGV inspection targets triggered or selected")
    return [targets_map[tid] for tid in selected_ids]


def build_ugv_plan(cfg: Dict[str, Any], selected_targets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    steps: List[Dict[str, Any]] = []
    for tcfg in selected_targets:
        steps.append({
            "kind": "INSPECT",
            "target": tcfg,
            "pose": list(map(float, tcfg["pose"])),
            "burst_frames": int(tcfg.get("burst_frames", 3)),
            "label": f"ugv_T{tcfg['id']}_N{tcfg['node_id']}",
        })
    if cfg.get("return_to_home", True):
        steps.append({
            "kind": "RETURN_HOME",
            "pose": list(map(float, cfg.get("home_pose", [0.0, 0.0, 0.0]))),
            "label": "ugv_home",
        })
    return steps


def http_json(url: str, body: Optional[Dict[str, Any]] = None, timeout_s: float = 12.0) -> Dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


class UgvCommandGate:
    """HTTP standby/unlock command gate for ground-station synchronized UGV launch."""

    def __init__(self, vehicle_id: str = "UGV-01", bind: str = "0.0.0.0", port: int = 8096) -> None:
        self.vehicle_id = vehicle_id
        self.bind = bind
        self.port = int(port)
        self.lock = threading.RLock()
        self.phase = "MONITORING"
        self.detail = "waiting_for_standby"
        self.target_ids: Optional[List[int]] = None
        self.node_ids: Optional[List[int]] = None
        self.lora_risks: Dict[int, float] = {}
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
        threading.Thread(target=self.server.serve_forever, daemon=True, name="ugv-cmd-gate").start()

    def stop_http(self) -> None:
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass


def run_ros_ugv_mission(cfg: Dict[str, Any], steps: List[Dict[str, Any]], seg_url: str, mission_dir: pathlib.Path, abort_event: Optional[threading.Event] = None) -> int:
    import rospy
    from geometry_msgs.msg import PoseStamped
    from nav_msgs.msg import Odometry
    from tf.transformations import euler_from_quaternion, quaternion_from_euler

    mission_dir.mkdir(parents=True, exist_ok=True)
    pose_state = {"x": 0.0, "y": 0.0, "yaw": 0.0, "valid": False}
    lock = threading.Lock()

    def _cb_odom(msg: Odometry) -> None:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        _, _, yaw = euler_from_quaternion([q.x, q.y, q.z, q.w])
        with lock:
            pose_state.update(x=float(p.x), y=float(p.y), yaw=float(yaw), valid=True)

    rospy.Subscriber(str(cfg.get("odom_topic", "/odom")), Odometry, _cb_odom, queue_size=10)
    goal_pub = rospy.Publisher(str(cfg.get("goal_topic", "/move_base_simple/goal")), PoseStamped, queue_size=5)
    time.sleep(0.5)

    xy_tol = float(cfg.get("arrival_xy_tolerance_m", 0.30))
    settle_s = float(cfg.get("stop_settle_s", 2.0))
    timeout_s = float(cfg.get("goal_timeout_s", 90.0))
    results: List[Dict[str, Any]] = []

    for idx, st in enumerate(steps):
        gx, gy, gyaw = st["pose"]
        msg = PoseStamped()
        msg.header.frame_id = str(cfg.get("frame_id", "map"))
        msg.header.stamp = rospy.Time.now()
        msg.pose.position.x = gx
        msg.pose.position.y = gy
        qx, qy, qz, qw = quaternion_from_euler(0.0, 0.0, gyaw)
        msg.pose.orientation.x = qx
        msg.pose.orientation.y = qy
        msg.pose.orientation.z = qz
        msg.pose.orientation.w = qw

        rospy.loginfo("[ugv_mission] Step %d/%d %s -> (%.2f, %.2f, yaw=%.2f)", idx + 1, len(steps), st["label"], gx, gy, gyaw)
        goal_pub.publish(msg)
        t0 = time.monotonic()
        while not rospy.is_shutdown():
            if abort_event is not None and abort_event.is_set():
                rospy.logwarn("[ugv_mission] Abort requested during %s!", st["label"])
                return 1
            with lock:
                valid = pose_state["valid"]
                dist = math.hypot(pose_state["x"] - gx, pose_state["y"] - gy)
            if valid and dist <= xy_tol:
                break
            if time.monotonic() - t0 > timeout_s:
                rospy.logwarn("[ugv_mission] Goal timeout on %s (dist=%.2fm)", st["label"], dist)
                break
            time.sleep(0.2)

        time.sleep(settle_s)
        if st["kind"] == "INSPECT":
            tcfg = st["target"]
            with lock:
                cur_pose = {"x": pose_state["x"], "y": pose_state["y"], "z": 0.35}
            try:
                res = http_json(
                    seg_url.rstrip("/") + "/segment",
                    {
                        "target_id": int(tcfg["id"]),
                        "node_id": int(tcfg["node_id"]),
                        "label": str(tcfg.get("name", st["label"])),
                        "burst_frames": int(st.get("burst_frames", 3)),
                        "pose": cur_pose,
                    },
                    timeout_s=15.0,
                )
                results.append({"step": st["label"], "node_id": tcfg["node_id"], "result": res})
                rospy.loginfo("[ugv_mission] Segmentation done for N%s: ok=%s", tcfg["node_id"], res.get("ok"))
            except Exception as exc:
                rospy.logerr("[ugv_mission] Segmentation call failed: %s", exc)
                results.append({"step": st["label"], "node_id": tcfg["node_id"], "error": str(exc)})

    # Flush queued evidence & visual feedback back to ground station
    try:
        http_json(seg_url.rstrip("/") + "/flush", {}, timeout_s=5.0)
    except Exception:
        pass
    (mission_dir / "ugv_mission_summary.json").write_text(
        json.dumps({"completed_at": time.time(), "steps": len(steps), "results": results}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    rospy.loginfo("[ugv_mission] Mission complete & returned to start.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1] / "config" / "ugv_targets_template.json")
    ap.add_argument("--targets", default="", help="Optional comma-separated target IDs override")
    ap.add_argument("--wait-lora", action="store_true", help="Wait for /cave_lora/node_status_json trigger before departure")
    ap.add_argument("--wait-command", action="store_true", help="Enter STANDBY_READY after LoRa/ground trigger and wait for POST /start unlock")
    ap.add_argument("--cmd-port", type=int, default=8096, help="HTTP port for ground station standby/start/abort control")
    ap.add_argument("--lora-topic", default="/cave_lora/node_status_json")
    ap.add_argument("--lora-timeout", type=float, default=300.0)
    ap.add_argument("--lora-risk-json", default="", help="Offline JSON risk map for dry-run")
    ap.add_argument("--seg-url", default="http://127.0.0.1:8091")
    ap.add_argument("--mission-dir", type=pathlib.Path, default=pathlib.Path.home() / "ugv_inspection_logs" / "latest")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    cli_targets = [int(x.strip()) for x in args.targets.split(",") if x.strip()] if args.targets else None
    lora_risks = parse_lora_risk_snapshot(args.lora_risk_json) if args.lora_risk_json else None

    if args.dry_run:
        selected = resolve_ugv_targets(cfg, cli_targets=cli_targets, lora_risks=lora_risks)
        steps = build_ugv_plan(cfg, selected)
        print(f"[ugv dry-run] calibrated={cfg.get('calibrated')} selected={[t['id'] for t in selected]} steps={len(steps)}")
        for i, st in enumerate(steps):
            print(f"  {i:02d}. {st['kind']:11s} {st['label']:20s} pose={st['pose']}")
        return 0

    if not cfg.get("calibrated", False):
        print("ERROR: ugv_targets_template.json has calibrated=false! Fill measured tunnel coordinates first.", file=sys.stderr)
        return 2

    import rospy
    from std_msgs.msg import String

    rospy.init_node("ugv_inspection_mission", anonymous=False)
    gate = UgvCommandGate(vehicle_id="UGV-01", port=args.cmd_port)
    gate.start_http()
    try:
        if not cli_targets and (args.wait_lora or cfg.get("target_source") == "lora_risk") and lora_risks is None:
            gate.set_state("MONITORING", "listening_lora_risk")
            thresh = float(cfg.get("lora_risk_threshold", 0.45))
            watch = set(int(x) for x in (cfg.get("assigned_nodes") or []))
            latest: Dict[int, float] = {}
            triggered_at = {"t": None}
            lk = threading.Lock()

            def _cb(msg: String) -> None:
                try:
                    p = parse_lora_risk_snapshot(msg.data)
                except Exception:
                    return
                with lk:
                    latest.update(p)
                    if any(latest.get(nid, 0.0) >= thresh for nid in watch) and triggered_at["t"] is None:
                        triggered_at["t"] = time.monotonic()
                        rospy.loginfo("[ugv_mission] LoRa trigger received for UGV nodes; collecting 3.0s...")

            sub = rospy.Subscriber(args.lora_topic, String, _cb, queue_size=5)
            deadline = time.monotonic() + args.lora_timeout
            try:
                while not rospy.is_shutdown() and not gate.abort_event.is_set():
                    with lk:
                        if triggered_at["t"] is not None and time.monotonic() - triggered_at["t"] >= 3.0:
                            lora_risks = dict(latest)
                            break
                    if gate.start_event.is_set() or gate.phase == "STANDBY_READY":
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Timed out waiting for UGV LoRa risk trigger")
                    time.sleep(0.1)
            finally:
                sub.unregister()

        if args.wait_command:
            preview = resolve_ugv_targets(cfg, cli_targets=cli_targets or gate.target_ids, lora_risks=lora_risks or gate.lora_risks or None)
            gate.set_state(
                "STANDBY_READY",
                "awaiting_ground_start_unlock",
                target_ids=[t["id"] for t in preview],
                node_ids=[int(t.get("node_id", -1)) for t in preview],
            )
            rospy.loginfo("[ugv_mission] STANDBY_READY on :%d (nodes=%s); waiting for POST /start unlock...", args.cmd_port, gate.node_ids)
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

        selected = resolve_ugv_targets(cfg, cli_targets=cli_targets, lora_risks=lora_risks)
        steps = build_ugv_plan(cfg, selected)
        gate.set_state("RUNNING", f"executing_{len(selected)}_targets", target_ids=[t["id"] for t in selected], node_ids=[int(t.get("node_id", -1)) for t in selected])
        rc = run_ros_ugv_mission(cfg, steps, args.seg_url, args.mission_dir, abort_event=gate.abort_event)
        gate.set_state("COMPLETED" if rc == 0 else "ABORTED", "done" if rc == 0 else "aborted")
        return rc
    finally:
        gate.stop_http()


if __name__ == "__main__":
    sys.exit(main())
