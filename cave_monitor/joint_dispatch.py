"""Joint UAV+UGV standby/unlock coordinator & unified system health reporter.

Workflow:
  1. MONITORING: continuously evaluates fixed-node anomalies from the gateway
     snapshot (or explicit simulation overrides for offline rehearsals).
  2. STANDBY_READY: automatically entered once >= trigger_min_nodes (default 3,
     typical 3-4) fixed nodes cross risk_threshold. Locks partitioned targets
     (UAV right-arm nodes vs UGV opposite-arm nodes) and sends POST /standby
     to both vehicle command gates (:8095 UAV, :8096 UGV).
  3. DISPATCHED: operator sends explicit unlock command (POST /api/joint/launch),
     forwarding POST /start to UAV & UGV command gates so both depart, perform
     TPSegFormer inspection (driving Boost/Relax leases), and return to start.
  4. COMPLETED / ABORTED: tracks remote vehicle completion or emergency abort.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from urllib.request import Request, urlopen


def _http_json(url: str, body: Optional[Dict[str, Any]] = None, timeout_s: float = 1.5) -> Dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read(2_000_000).decode("utf-8"))


class JointDispatchCoordinator:
    def __init__(
        self,
        gateway_url: str = "http://127.0.0.1:8765",
        uav_cmd_url: str = "http://100.118.209.118:8095",
        ugv_cmd_url: str = "",
        *,
        trigger_min_nodes: int = 3,
        risk_threshold: float = 0.45,
        uav_nodes: Optional[List[int]] = None,
        ugv_nodes: Optional[List[int]] = None,
        http_client: Optional[Callable[..., Dict[str, Any]]] = None,
        validate_url: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        self.lock = threading.RLock()
        self.http = http_client or _http_json
        self.validate_url = validate_url
        self.gateway_url = gateway_url.rstrip("/")
        self.uav_cmd_url = uav_cmd_url.rstrip("/") if uav_cmd_url else ""
        self.ugv_cmd_url = ugv_cmd_url.rstrip("/") if ugv_cmd_url else ""
        self.trigger_min_nodes = max(1, min(10, int(trigger_min_nodes)))
        self.risk_threshold = max(0.1, min(0.99, float(risk_threshold)))
        self.uav_nodes = list(uav_nodes) if uav_nodes else [14, 12, 11]
        self.ugv_nodes = list(ugv_nodes) if ugv_nodes else [6, 7, 8, 9]

        self.phase = "MONITORING"
        self.phase_since = time.time()
        self.phase_reason = "等待固定节点异常达到联调触发阈值"
        self.locked_anomalies: List[Dict[str, Any]] = []
        self.uav_targets: List[int] = []
        self.ugv_targets: List[int] = []
        self.sim_anomalies: Dict[int, Dict[str, Any]] = {}
        self.last_dispatch: Dict[str, Any] = {}
        self.last_gateway_snap: Optional[Dict[str, Any]] = None
        self.last_gateway_err: Optional[str] = None
        self.last_poll_wall: float = 0.0
        self.vehicle_remote: Dict[str, Dict[str, Any]] = {
            "uav": {"reachable": False, "phase": "OFFLINE", "detail": "未连接", "last_error": None, "updated_at": None},
            "ugv": {"reachable": False, "phase": "OFFLINE", "detail": "未配置", "last_error": None, "updated_at": None},
        }
        self.history: List[Dict[str, Any]] = []

    def _record_event(self, event: str, detail: str) -> None:
        self.history.append({"t": round(time.time(), 2), "phase": self.phase, "event": event, "detail": detail})
        del self.history[:-40]

    def _check_url(self, raw: str, label: str) -> str:
        val = (raw or "").strip().rstrip("/")
        if not val:
            return ""
        if self.validate_url:
            return self.validate_url(val, label)
        return val

    def configure(self, body: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            if "trigger_min_nodes" in body:
                self.trigger_min_nodes = max(1, min(10, int(body["trigger_min_nodes"])))
            if "risk_threshold" in body:
                self.risk_threshold = max(0.1, min(0.99, float(body["risk_threshold"])))
            if "uav_nodes" in body and isinstance(body["uav_nodes"], list):
                self.uav_nodes = [int(x) for x in body["uav_nodes"] if 1 <= int(x) <= 15]
            if "ugv_nodes" in body and isinstance(body["ugv_nodes"], list):
                self.ugv_nodes = [int(x) for x in body["ugv_nodes"] if 1 <= int(x) <= 15]
            if "uav_cmd_url" in body:
                self.uav_cmd_url = self._check_url(str(body["uav_cmd_url"] or ""), "UAV command gate")
            if "ugv_cmd_url" in body:
                self.ugv_cmd_url = self._check_url(str(body["ugv_cmd_url"] or ""), "UGV command gate")
            if "gateway_url" in body and body["gateway_url"]:
                self.gateway_url = self._check_url(str(body["gateway_url"]), "Gateway")
            self._record_event("CONFIG_UPDATED", f"trigger>={self.trigger_min_nodes}, thr={self.risk_threshold:.2f}")
        return self.snapshot(refresh=False)

    def _partition_targets(self, anomalies: List[Dict[str, Any]]) -> tuple[List[int], List[int]]:
        anomalous_ids = {int(a["node_id"]) for a in anomalies}
        # Preserve corridor traversal order defined in uav_nodes / ugv_nodes
        uav = [nid for nid in self.uav_nodes if nid in anomalous_ids][:3]
        ugv = [nid for nid in self.ugv_nodes if nid in anomalous_ids][:3]
        return uav, ugv

    def _notify_vehicle(self, role: str, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = self.uav_cmd_url if role == "uav" else self.ugv_cmd_url
        if not url:
            res = {"ok": False, "reachable": False, "error": "未配置控制地址"}
            with self.lock:
                self.vehicle_remote[role].update(reachable=False, phase="UNCONFIGURED", last_error=res["error"], updated_at=time.time())
            return res
        try:
            reply = self.http(url + path, payload, timeout_s=1.8)
            with self.lock:
                self.vehicle_remote[role].update(
                    reachable=True,
                    phase=str(reply.get("phase", "OK")),
                    detail=str(reply.get("detail", "")),
                    last_error=None,
                    updated_at=time.time(),
                )
            return {"ok": True, "reachable": True, "reply": reply}
        except Exception as exc:
            err = str(exc)[:180]
            with self.lock:
                self.vehicle_remote[role].update(reachable=False, phase="OFFLINE", last_error=err, updated_at=time.time())
            return {"ok": False, "reachable": False, "error": err}

    def _poll_vehicle(self, role: str) -> None:
        url = self.uav_cmd_url if role == "uav" else self.ugv_cmd_url
        if not url:
            with self.lock:
                self.vehicle_remote[role].update(reachable=False, phase="UNCONFIGURED", detail="未配置控制地址")
            return
        try:
            reply = self.http(url + "/status", None, timeout_s=0.9)
            with self.lock:
                self.vehicle_remote[role].update(
                    reachable=True,
                    phase=str(reply.get("phase", "ONLINE")),
                    detail=str(reply.get("detail", "")),
                    last_error=None,
                    updated_at=time.time(),
                )
        except Exception as exc:
            with self.lock:
                self.vehicle_remote[role].update(reachable=False, phase="OFFLINE", last_error=str(exc)[:140], updated_at=time.time())

    def refresh_from_gateway(self, *, poll_vehicles: bool = False) -> None:
        now = time.time()
        snap = None
        err = None
        try:
            snap = self.http(self.gateway_url + "/api/snapshot?limit=1", None, timeout_s=0.9)
        except Exception as exc:
            err = str(exc)[:160]

        if poll_vehicles:
            self._poll_vehicle("uav")
            self._poll_vehicle("ugv")

        anomalies: List[Dict[str, Any]] = []
        with self.lock:
            self.last_poll_wall = now
            self.last_gateway_snap = snap
            self.last_gateway_err = err
            if isinstance(snap, dict) and isinstance(snap.get("risks"), list):
                for r in snap["risks"]:
                    upd = r.get("updated_at")
                    if not isinstance(upd, (int, float)) or (now - upd) > 20.0:
                        continue
                    score_01 = float(r.get("score", 0.0)) / 100.0
                    if score_01 >= self.risk_threshold:
                        anomalies.append({
                            "node_id": int(r["node_id"]),
                            "score": round(score_01 * 100.0, 1),
                            "level": str(r.get("level", "warning")),
                            "synergy_state": str(r.get("synergy_state", "single_modal")),
                            "reasons": list(r.get("reasons") or []),
                            "source": "gateway_live",
                        })
            # Merge simulated anomalies (offline rehearsal / demo trigger)
            live_ids = {a["node_id"] for a in anomalies}
            for nid, item in sorted(self.sim_anomalies.items()):
                if nid not in live_ids and float(item.get("score", 0.0)) / 100.0 >= self.risk_threshold:
                    anomalies.append(dict(item))
            anomalies.sort(key=lambda x: (-float(x["score"]), int(x["node_id"])))

            if self.phase == "MONITORING" and len(anomalies) >= self.trigger_min_nodes:
                self._enter_standby_locked(anomalies, reason=f"监测到 {len(anomalies)} 个固定节点异常 (>= {self.trigger_min_nodes})，自动进入空地待命")
            elif self.phase == "STANDBY_READY" and len(anomalies) >= self.trigger_min_nodes:
                # Keep locked target union up-to-date while in standby
                self.locked_anomalies = anomalies
                self.uav_targets, self.ugv_targets = self._partition_targets(anomalies)
            elif self.phase == "DISPATCHED":
                uav_done = (not self.uav_targets) or (self.vehicle_remote["uav"]["phase"] == "COMPLETED")
                ugv_done = (not self.ugv_targets) or (self.vehicle_remote["ugv"]["phase"] == "COMPLETED")
                any_reachable = self.vehicle_remote["uav"]["reachable"] or self.vehicle_remote["ugv"]["reachable"]
                if any_reachable and uav_done and ugv_done:
                    self.phase = "COMPLETED"
                    self.phase_since = now
                    self.phase_reason = "无人机与无人车均已完成检测并返航"
                    self._record_event("MISSION_COMPLETED", self.phase_reason)

    def _enter_standby_locked(self, anomalies: List[Dict[str, Any]], reason: str) -> None:
        self.phase = "STANDBY_READY"
        self.phase_since = time.time()
        self.phase_reason = reason
        self.locked_anomalies = list(anomalies)
        self.uav_targets, self.ugv_targets = self._partition_targets(anomalies)
        self._record_event("ENTER_STANDBY", f"{reason} | UAV={self.uav_targets} UGV={self.ugv_targets}")
        risk_map = {str(a["node_id"]): round(float(a["score"]) / 100.0, 3) for a in anomalies}
        uav_t = list(self.uav_targets)
        ugv_t = list(self.ugv_targets)
        # Notify vehicles asynchronously so gateway poll never stalls
        if uav_t:
            threading.Thread(
                target=self._notify_vehicle,
                args=("uav", "/standby", {"node_ids": uav_t, "lora_risks": risk_map}),
                daemon=True,
            ).start()
        if ugv_t:
            threading.Thread(
                target=self._notify_vehicle,
                args=("ugv", "/standby", {"node_ids": ugv_t, "lora_risks": risk_map}),
                daemon=True,
            ).start()

    def simulate_anomalies(self, nodes_payload: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Inject simulated sensor anomalies for offline rehearsal (triggers STANDBY_READY)."""
        with self.lock:
            self.sim_anomalies.clear()
            for item in nodes_payload:
                nid = int(item["node_id"])
                if not 1 <= nid <= 15:
                    continue
                sc = float(item.get("score", 85.0))
                if sc <= 1.0:
                    sc *= 100.0
                self.sim_anomalies[nid] = {
                    "node_id": nid,
                    "score": round(max(0.0, min(100.0, sc)), 1),
                    "level": "high" if sc >= 80.0 else "warning",
                    "synergy_state": str(item.get("synergy_state", "corroborated")),
                    "reasons": list(item.get("reasons") or ["仿真注入联调异常"]),
                    "source": "simulated_rehearsal",
                }
            self._record_event("SIM_ANOMALIES", f"injected {sorted(self.sim_anomalies.keys())}")
        self.refresh_from_gateway(poll_vehicles=False)
        return self.snapshot(refresh=False)

    def enter_standby(self, anomaly_nodes: Optional[List[int]] = None) -> Dict[str, Any]:
        self.refresh_from_gateway(poll_vehicles=False)
        with self.lock:
            if anomaly_nodes:
                anomalies = [
                    {"node_id": int(nid), "score": 85.0, "level": "high", "synergy_state": "corroborated", "reasons": ["手动指定联调待命点位"], "source": "manual"}
                    for nid in anomaly_nodes if 1 <= int(nid) <= 15
                ]
            else:
                anomalies = list(self.locked_anomalies)
                if not anomalies:
                    anomalies = [
                        {"node_id": nid, "score": 85.0, "level": "high", "synergy_state": "corroborated", "reasons": ["手动进入待命"], "source": "manual"}
                        for nid in (self.uav_nodes[:2] + self.ugv_nodes[:2])
                    ]
            self._enter_standby_locked(anomalies, reason="人工确认进入空地待命状态，等待解锁启动")
        return self.snapshot(refresh=False)

    def launch(self, *, platforms: Optional[List[str]] = None, auto_arm: bool = False, force: bool = False) -> Dict[str, Any]:
        with self.lock:
            if self.phase != "STANDBY_READY" and not force:
                raise ValueError(f"当前状态为 {self.phase}，须在 STANDBY_READY（检测到>={self.trigger_min_nodes}个异常进入待命）后才可启动解锁")
            req_platforms = [str(p).lower() for p in (platforms or ["uav", "ugv"])]
            uav_t = list(self.uav_targets) if "uav" in req_platforms else []
            ugv_t = list(self.ugv_targets) if "ugv" in req_platforms else []
            if not uav_t and not ugv_t and force:
                uav_t = list(self.uav_nodes[:2]) if "uav" in req_platforms else []
                ugv_t = list(self.ugv_nodes[:2]) if "ugv" in req_platforms else []
            risk_map = {str(a["node_id"]): round(float(a["score"]) / 100.0, 3) for a in self.locked_anomalies}

        dispatch_res: Dict[str, Any] = {}
        if "uav" in req_platforms:
            dispatch_res["uav"] = self._notify_vehicle(
                "uav", "/start",
                {"node_ids": uav_t, "lora_risks": risk_map, "auto_arm": bool(auto_arm)},
            ) if uav_t else {"ok": True, "skipped": True, "reason": "无 UAV 侧异常点位"}
        if "ugv" in req_platforms:
            dispatch_res["ugv"] = self._notify_vehicle(
                "ugv", "/start",
                {"node_ids": ugv_t, "lora_risks": risk_map},
            ) if ugv_t else {"ok": True, "skipped": True, "reason": "无 UGV 侧异常点位"}

        with self.lock:
            self.phase = "DISPATCHED"
            self.phase_since = time.time()
            self.phase_reason = f"已发出启动解锁指令 (UAV={uav_t}, UGV={ugv_t}, auto_arm={auto_arm})"
            self.last_dispatch = {"at": round(time.time(), 2), "auto_arm": bool(auto_arm), "results": dispatch_res}
            self._record_event("LAUNCH_UNLOCKED", self.phase_reason)
        return self.snapshot(refresh=False)

    def abort(self) -> Dict[str, Any]:
        uav_r = self._notify_vehicle("uav", "/abort", {"reason": "ground_abort"})
        ugv_r = self._notify_vehicle("ugv", "/abort", {"reason": "ground_abort"})
        with self.lock:
            self.phase = "ABORTED"
            self.phase_since = time.time()
            self.phase_reason = "已向无人机与无人车发出紧急中止指令"
            self.last_dispatch = {"at": round(time.time(), 2), "abort": {"uav": uav_r, "ugv": ugv_r}}
            self._record_event("ABORTED", self.phase_reason)
        return self.snapshot(refresh=False)

    def reset(self) -> Dict[str, Any]:
        with self.lock:
            self.phase = "MONITORING"
            self.phase_since = time.time()
            self.phase_reason = "已重置联调状态，等待固定节点异常触发"
            self.locked_anomalies = []
            self.uav_targets = []
            self.ugv_targets = []
            self.sim_anomalies.clear()
            self.last_dispatch = {}
            self._record_event("RESET", self.phase_reason)
        return self.snapshot(refresh=False)

    def snapshot(self, *, refresh: bool = True, poll_vehicles: bool = False) -> Dict[str, Any]:
        if refresh:
            self.refresh_from_gateway(poll_vehicles=poll_vehicles)
        with self.lock:
            now = time.time()
            snap = self.last_gateway_snap if isinstance(self.last_gateway_snap, dict) else {}
            gw_status = snap.get("status") or {}
            gw_connected = bool(gw_status.get("connected"))
            online_nodes = []
            for r in (snap.get("risks") or []):
                upd = r.get("updated_at")
                if isinstance(upd, (int, float)) and (now - upd) <= 20.0:
                    online_nodes.append(int(r["node_id"]))

            # Build live anomaly list
            cur_anomalies: List[Dict[str, Any]] = []
            for r in (snap.get("risks") or []):
                upd = r.get("updated_at")
                if isinstance(upd, (int, float)) and (now - upd) <= 20.0:
                    sc = float(r.get("score", 0.0)) / 100.0
                    if sc >= self.risk_threshold:
                        cur_anomalies.append({
                            "node_id": int(r["node_id"]),
                            "score": round(sc * 100.0, 1),
                            "level": str(r.get("level", "warning")),
                            "synergy_state": str(r.get("synergy_state", "single_modal")),
                            "reasons": list(r.get("reasons") or []),
                            "source": "gateway_live",
                        })
            live_ids = {a["node_id"] for a in cur_anomalies}
            for nid, item in sorted(self.sim_anomalies.items()):
                if nid not in live_ids:
                    cur_anomalies.append(dict(item))
            cur_anomalies.sort(key=lambda x: (-float(x["score"]), int(x["node_id"])))

            active_anomalies = self.locked_anomalies if self.phase in ("STANDBY_READY", "DISPATCHED", "COMPLETED") and self.locked_anomalies else cur_anomalies
            uav_t, ugv_t = (self.uav_targets, self.ugv_targets) if self.phase in ("STANDBY_READY", "DISPATCHED", "COMPLETED") else self._partition_targets(cur_anomalies)

            # Collect actionable issues / exceptions report
            issues: List[Dict[str, str]] = []
            if self.last_gateway_err:
                issues.append({"severity": "error", "component": "gateway", "message": f"地面网关服务不可达: {self.last_gateway_err}"})
            elif not gw_connected:
                issues.append({"severity": "warn", "component": "gateway", "message": f"网关串口未连接 ({gw_status.get('connection_state') or '等待插线'})"})
            elif len(online_nodes) == 0:
                issues.append({"severity": "warn", "component": "nodes", "message": "网关已连接但尚未收到固定节点数据包"})
            if not self.vehicle_remote["uav"]["reachable"]:
                issues.append({"severity": "warn", "component": "uav", "message": f"无人机控制接口 ({self.uav_cmd_url or '未配置'}) 当前离线"})
            if not self.vehicle_remote["ugv"]["reachable"]:
                issues.append({"severity": "warn", "component": "ugv", "message": f"无人车控制接口 ({self.ugv_cmd_url or '未配置'}) 当前离线"})
            for a in active_anomalies:
                issues.append({
                    "severity": "error" if a["level"] == "high" else "warn",
                    "component": f"N{a['node_id']}",
                    "message": f"节点 N{a['node_id']} 异常 ({a['score']}分 / {a['synergy_state']}): {'、'.join(a['reasons']) or '超阈值'}",
                })

            return {
                "phase": self.phase,
                "phase_since": round(self.phase_since, 2),
                "phase_reason": self.phase_reason,
                "config": {
                    "trigger_min_nodes": self.trigger_min_nodes,
                    "risk_threshold": self.risk_threshold,
                    "uav_nodes": self.uav_nodes,
                    "ugv_nodes": self.ugv_nodes,
                    "uav_cmd_url": self.uav_cmd_url,
                    "ugv_cmd_url": self.ugv_cmd_url,
                    "gateway_url": self.gateway_url,
                },
                "gateway": {
                    "reachable": self.last_gateway_err is None,
                    "connected": gw_connected,
                    "serial_port": gw_status.get("serial_port"),
                    "connection_state": gw_status.get("connection_state"),
                    "received": gw_status.get("received", 0),
                    "output_file": gw_status.get("output_file"),
                    "online_nodes": sorted(online_nodes),
                    "online_count": len(online_nodes),
                    "error": self.last_gateway_err,
                },
                "anomaly_count": len(active_anomalies),
                "trigger_ready": len(active_anomalies) >= self.trigger_min_nodes,
                "anomalies": active_anomalies,
                "uav": {
                    "assigned_targets": uav_t,
                    "cmd_url": self.uav_cmd_url,
                    **self.vehicle_remote["uav"],
                },
                "ugv": {
                    "assigned_targets": ugv_t,
                    "cmd_url": self.ugv_cmd_url,
                    **self.vehicle_remote["ugv"],
                },
                "inspection": snap.get("inspection"),
                "last_dispatch": self.last_dispatch,
                "issues": issues,
                "history": list(self.history[-10:]),
                "server_time": round(now, 2),
            }
