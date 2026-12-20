"""Windowed risk analysis and automatic node gear control.

The defaults are deliberately configuration data rather than firmware safety
limits. They are starting points for experiments and must be calibrated against
the installation and an engineering risk model before safety use.
"""
from __future__ import annotations

import json
import math
import pathlib
import queue
import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

try:
    from .sensor_fusion import fuse_modalities
except ImportError:
    from sensor_fusion import fuse_modalities


LEVELS = ("normal", "warning", "high")
EXPECTED_VALID_MASK = {1: 0x03, 2: 0x05, 4: 0x39, 5: 0x19, 6: 0x23}


def _finite(record: dict[str, object], field_name: str) -> float | None:
    value = record.get(field_name)
    if not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _upper_score(value: float, normal: float, danger: float) -> float:
    if value <= normal:
        return 0.0
    if danger <= normal:
        return 1.0
    return min(1.0, (value - normal) / (danger - normal))


def _range_score(value: float, normal_min: float, normal_max: float,
                 danger_min: float, danger_max: float) -> float:
    if normal_min <= value <= normal_max:
        return 0.0
    if value < normal_min:
        span = max(1e-9, normal_min - danger_min)
        return min(1.0, (normal_min - value) / span)
    span = max(1e-9, danger_max - normal_max)
    return min(1.0, (value - normal_max) / span)


@dataclass
class NodeRiskRuntime:
    samples: deque[dict[str, object]]
    recent_scores: deque[float] = field(default_factory=lambda: deque(maxlen=5))
    level: str = "normal"
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    stable_count: int = 0
    last_change_monotonic: float = field(default_factory=time.monotonic)
    desired_interval_ms: int = 1000
    applied_interval_ms: int | None = None
    angle_baseline: tuple[float, float, float] | None = None
    baseline_candidates: list[tuple[float, float, float]] = field(default_factory=list)
    leak_baseline: int | None = None
    contributions: list[tuple[float, str]] = field(default_factory=list)
    modality_scores: dict[str, float] = field(default_factory=dict)
    fusion: dict[str, object] = field(default_factory=dict)
    max_baseline_score: float = 0.0


@dataclass
class PendingGear:
    interval_ms: int
    request_id: int
    sent_at: float
    attempts: int = 1


class RiskAnalyzer:
    """Analyze records on a worker thread and request 0.5/1/3-second gears."""

    def __init__(
        self,
        config_path: pathlib.Path,
        state_callback: Callable[[int, dict[str, object]], None],
        gear_sender: Callable[[int, int, int], None] | None = None,
        record_callback: Callable[[dict[str, object], dict[str, object]], None] | None = None,
    ) -> None:
        self.config_path = config_path
        self.config = json.loads(config_path.read_text(encoding="utf-8"))
        self.state_callback = state_callback
        self.gear_sender = gear_sender
        self.record_callback = record_callback
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="risk-analyzer")
        size = int(self.config.get("window_samples", 20))
        self.nodes = {
            node_id: NodeRiskRuntime(samples=deque(maxlen=max(5, size)))
            for node_id in range(1, 16)
        }
        self.enabled = {node_id: True for node_id in range(1, 16)}
        self.pending: dict[int, PendingGear] = {}
        self._request_id = int(time.time_ns() // 1_000_000) & 0xFFFF

    def set_gear_sender(self, sender: Callable[[int, int, int], None]) -> None:
        self.gear_sender = sender

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._queue.put(("stop", None))
        self._thread.join()

    def submit(self, record: dict[str, object]) -> None:
        self._queue.put(("record", record.copy()))

    def handle_ack(self, ack: dict[str, int]) -> None:
        self._queue.put(("ack", ack.copy()))

    def set_enabled(self, node_id: int, enabled: bool) -> None:
        self._queue.put(("enabled", (node_id, enabled)))

    def _next_request_id(self) -> int:
        self._request_id = (self._request_id + 1) & 0xFFFF
        if self._request_id == 0:
            self._request_id = 1
        return self._request_id

    def _node_config(self, node_id: int) -> dict[str, object]:
        merged = dict(self.config)
        override = self.config.get("per_node", {}).get(str(node_id), {})
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        return merged

    def _run(self) -> None:
        # Stop is a FIFO sentinel: drain accepted records before closing exports.
        while True:
            try:
                kind, payload = self._queue.get(timeout=0.25)
            except queue.Empty:
                self._retry_expired()
                continue
            if kind == "stop":
                break
            if kind == "record":
                self._process_record(payload)  # type: ignore[arg-type]
            elif kind == "ack":
                self._process_ack(payload)  # type: ignore[arg-type]
            elif kind == "enabled":
                node_id, enabled = payload  # type: ignore[misc]
                self.enabled[int(node_id)] = bool(enabled)
                if not enabled:
                    self.pending.pop(int(node_id), None)
                else:
                    self._request_if_needed(int(node_id))
            self._retry_expired()

    def _process_record(self, record: dict[str, object]) -> None:
        node_id = int(record["node_id"])
        if node_id not in self.nodes:
            return
        runtime = self.nodes[node_id]
        runtime.samples.append(record)
        telemetry_status = None
        interval = record.get("report_interval_ms")
        if isinstance(interval, int) and interval in (500, 1000, 3000):
            runtime.applied_interval_ms = interval
            pending = self.pending.get(node_id)
            if pending is not None and pending.interval_ms == interval:
                self.pending.pop(node_id, None)
                telemetry_status = "applied"

        score, reasons = self._calculate_score(node_id, runtime, record)
        runtime.score = score
        runtime.reasons = reasons
        runtime.recent_scores.append(score)
        candidate = self._candidate_level(runtime)
        self._apply_hysteresis(node_id, runtime, candidate)
        gear = self._node_config(node_id)["gears_ms"]
        warming_up = len(runtime.samples) < int(
            self._node_config(node_id).get("minimum_window_samples", 5)
        )
        if warming_up and runtime.level == "normal":
            runtime.desired_interval_ms = int(gear["warning"])
            if not runtime.reasons:
                runtime.reasons = ["正在建立风险基线"]
        else:
            runtime.desired_interval_ms = int(gear[runtime.level])
        self._publish(node_id, runtime, command_status=telemetry_status)
        if self.record_callback is not None:
            baseline_ready = not warming_up and (
                int(record.get("node_kind") or 0) != 2 or runtime.angle_baseline is not None
            )
            self.record_callback(record, {
                "risk_score": score * 100.0,
                "risk_level": runtime.level,
                "score_band": "high" if score >= float(self.config["risk_levels"]["high_score"])
                    else "warning" if score >= float(self.config["risk_levels"]["warning_score"])
                    else "normal",
                "risk_reasons": [reason for value, reason in runtime.contributions if value >= 0.35],
                "baseline_ready": baseline_ready,
                "angle_baseline": runtime.angle_baseline,
                "leak_baseline": runtime.leak_baseline,
            })
        self._request_if_needed(node_id)

    def _calculate_score(
        self, node_id: int, runtime: NodeRiskRuntime,
        record: dict[str, object],
    ) -> tuple[float, list[str]]:
        cfg = self._node_config(node_id)
        scores: list[tuple[float, str]] = []
        modality_scores: dict[str, float] = {}
        node_kind = int(record.get("node_kind") or 0)
        valid_mask = int(record.get("valid_mask") or 0)
        expected = EXPECTED_VALID_MASK.get(node_kind, 0)
        if expected and valid_mask & expected != expected:
            scores.append((0.85, "传感器读取不完整"))
            modality_scores["fault"] = 0.85

        if valid_mask & 0x01:
            vib = cfg["vibration"]
            velocity = max(abs(_finite(record, f"vel_{axis}_mm_s") or 0.0)
                           for axis in "xyz")
            acceleration = max(abs(_finite(record, f"acc_{axis}_g") or 0.0)
                               for axis in "xyz")
            displacement = max(abs(_finite(record, f"disp_{axis}_um") or 0.0)
                               for axis in "xyz")
            v_sc = _upper_score(velocity, vib["velocity_normal_mm_s"], vib["velocity_danger_mm_s"])
            a_sc = _upper_score(acceleration, vib["acceleration_normal_g"], vib["acceleration_danger_g"])
            d_sc = _upper_score(displacement, vib["displacement_normal_um"], vib["displacement_danger_um"])
            modality_scores["vibration"] = max(v_sc, a_sc, d_sc)
            scores.extend([
                (v_sc, "振动速度偏高"),
                (a_sc, "振动加速度偏高"),
                (d_sc, "振动位移偏高"),
            ])

        if valid_mask & 0x02:
            distance = _finite(record, "distance_mm")
            dist = cfg["distance_mm"]
            if distance is None or not 0.0 < distance < 100000.0:
                modality_scores["distance"] = 1.0
                scores.append((1.0, "距离数据越界"))
            else:
                deviation = max(dist["normal_min"] - distance,
                                distance - dist["normal_max"], 0.0)
                dist_sc = min(1.0, deviation / dist["danger_deviation"])
                modality_scores["distance"] = dist_sc
                scores.append((dist_sc, "距离偏离1.5–1.6 m基准"))

        if node_kind == 2 and valid_mask & 0x04:
            angles = tuple(_finite(record, field) for field in
                           ("roll_deg", "pitch_deg", "yaw_deg"))
            if all(value is not None for value in angles):
                current = tuple(float(value) for value in angles)  # type: ignore[arg-type]
                inc = cfg["inclination"]
                inc_sc = 0.0
                if runtime.angle_baseline is None:
                    runtime.baseline_candidates.append(current)
                    if len(runtime.baseline_candidates) >= int(inc["baseline_samples"]):
                        runtime.angle_baseline = tuple(
                            statistics.median(values)
                            for values in zip(*runtime.baseline_candidates)
                        )
                if runtime.angle_baseline is not None:
                    deviation = max(abs(a - b) for a, b in
                                    zip(current, runtime.angle_baseline))
                    dev_sc = _upper_score(
                        deviation, inc["deviation_normal_deg"],
                        inc["deviation_danger_deg"])
                    inc_sc = max(inc_sc, dev_sc)
                    scores.append((dev_sc, "倾角偏离安装基准"))
                recent_angles = []
                for sample in list(runtime.samples)[-5:]:
                    values = tuple(_finite(sample, field) for field in
                                   ("roll_deg", "pitch_deg", "yaw_deg"))
                    if all(value is not None for value in values):
                        recent_angles.append(tuple(float(v) for v in values))
                if len(recent_angles) >= 3:
                    angle_range = max(max(axis) - min(axis)
                                      for axis in zip(*recent_angles))
                    rng_sc = _upper_score(
                        angle_range, inc["short_range_normal_deg"],
                        inc["short_range_danger_deg"])
                    inc_sc = max(inc_sc, rng_sc)
                    scores.append((rng_sc, "短时倾角变化"))
                modality_scores["inclination"] = inc_sc

        env_sc = 0.0
        has_env = False
        if valid_mask & 0x08:
            temperature = _finite(record, "ambient_temp_c")
            env = cfg["environment"]
            if temperature is not None:
                has_env = True
                t_sc = _range_score(
                    temperature, env["temperature_normal_min_c"],
                    env["temperature_normal_max_c"],
                    env["temperature_danger_min_c"],
                    env["temperature_danger_max_c"])
                env_sc = max(env_sc, t_sc)
                scores.append((t_sc, "环境温度异常"))
        if valid_mask & 0x10:
            humidity = _finite(record, "relative_humidity_pct")
            env = cfg["environment"]
            if humidity is not None:
                has_env = True
                h_sc = _range_score(
                    humidity, env["humidity_normal_min_pct"],
                    env["humidity_normal_max_pct"],
                    env["humidity_danger_min_pct"],
                    env["humidity_danger_max_pct"])
                env_sc = max(env_sc, h_sc)
                scores.append((h_sc, "环境湿度异常"))
        if has_env:
            modality_scores["environment"] = env_sc
        if valid_mask & 0x20:
            leak = _finite(record, "leak_raw")
            leak_cfg = cfg["water_leak"]
            if leak is not None:
                leak_value = int(leak)
                configured_alarm = leak_cfg.get("alarm_value")
                w_sc = 0.0
                if configured_alarm is not None and leak_value == int(configured_alarm):
                    w_sc = 1.0
                    scores.append((1.0, "检测到水浸报警状态"))
                elif runtime.leak_baseline is None:
                    runtime.leak_baseline = leak_value
                elif (leak_cfg.get("treat_change_from_startup_as_high", True) and
                      leak_value != runtime.leak_baseline):
                    w_sc = 1.0
                    scores.append((1.0, "水浸状态偏离启动基准"))
                modality_scores["water"] = w_sc

        fusion = fuse_modalities(modality_scores)
        runtime.modality_scores = {k: round(v, 4) for k, v in modality_scores.items()}
        runtime.fusion = fusion
        scores = [(max(0.0, min(1.0, score)), reason)
                  for score, reason in scores if score > 0.0]
        runtime.contributions = scores
        if not scores:
            runtime.max_baseline_score = 0.0
            return 0.0, []
        scores.sort(reverse=True)
        runtime.max_baseline_score = scores[0][0]
        # Corroborated multi-sensor DST belief can super-additively elevate moderate
        # multi-modal anomalies while single-modal alarms retain safety alerting.
        effective = max(runtime.max_baseline_score, float(fusion["dst_belief"])) if fusion["synergy_state"] in ("corroborated", "visual_confirmed") else runtime.max_baseline_score
        reasons = [reason for score, reason in scores if score >= 0.35][:3]
        if fusion["synergy_state"] == "corroborated" and len(reasons) < 3:
            reasons.append("多传感器DST协同互证")
        return effective, reasons

    def _candidate_level(self, runtime: NodeRiskRuntime) -> str:
        risk = self.config["risk_levels"]
        if runtime.score >= float(risk["high_score"]):
            return "high"
        recent = list(runtime.recent_scores)[-3:]
        if sum(score >= float(risk["warning_score"]) for score in recent) >= int(
            self.config.get("warning_confirm_samples", 2)
        ):
            return "warning"
        return "normal"

    def _apply_hysteresis(self, node_id: int, runtime: NodeRiskRuntime,
                          candidate: str) -> None:
        now = time.monotonic()
        if LEVELS.index(candidate) > LEVELS.index(runtime.level):
            runtime.level = candidate
            runtime.stable_count = 0
            runtime.last_change_monotonic = now
            return
        if candidate == runtime.level:
            runtime.stable_count = 0
            return
        runtime.stable_count += 1
        config = self._node_config(node_id)
        if (runtime.stable_count >= int(config["downgrade_stable_samples"]) and
                now - runtime.last_change_monotonic >=
                float(config["minimum_level_hold_seconds"])):
            runtime.level = candidate
            runtime.stable_count = 0
            runtime.last_change_monotonic = now

    def _publish(self, node_id: int, runtime: NodeRiskRuntime,
                 *, command_status: str | None = None) -> None:
        pending = self.pending.get(node_id)
        fusion = runtime.fusion or {}
        self.state_callback(node_id, {
            "enabled": self.enabled[node_id],
            "score": round(runtime.score * 100.0, 1),
            "max_baseline_score": round(runtime.max_baseline_score * 100.0, 1),
            "dst_belief": round(float(fusion.get("dst_belief", runtime.score)), 4),
            "dst_plausibility": round(float(fusion.get("dst_plausibility", 1.0)), 4),
            "dst_uncertainty": round(float(fusion.get("dst_uncertainty", 1.0)), 4),
            "dst_conflict": round(float(fusion.get("dst_conflict", 0.0)), 4),
            "synergy_gain": round(float(fusion.get("synergy_gain", 0.0)), 4),
            "synergy_state": str(fusion.get("synergy_state", "baseline")),
            "modality_scores": dict(runtime.modality_scores),
            "shapley": dict(fusion.get("shapley", {})),
            "level": runtime.level,
            "reasons": runtime.reasons,
            "window_count": len(runtime.samples),
            "desired_interval_ms": runtime.desired_interval_ms,
            "applied_interval_ms": runtime.applied_interval_ms,
            "command_status": command_status or ("pending" if pending else "idle"),
            "request_id": pending.request_id if pending else None,
            "updated_at": time.time(),
        })

    def _request_if_needed(self, node_id: int) -> None:
        runtime = self.nodes[node_id]
        if (not self.enabled[node_id] or self.gear_sender is None or
                node_id in self.pending or
                runtime.desired_interval_ms == runtime.applied_interval_ms):
            return
        request_id = self._next_request_id()
        pending = PendingGear(runtime.desired_interval_ms, request_id,
                              time.monotonic())
        self.pending[node_id] = pending
        self.gear_sender(node_id, pending.interval_ms, pending.request_id)
        self._publish(node_id, runtime, command_status="pending")

    def _process_ack(self, ack: dict[str, int]) -> None:
        node_id = int(ack["node_id"])
        pending = self.pending.get(node_id)
        if pending is None or pending.request_id != int(ack["request_id"]):
            return
        runtime = self.nodes[node_id]
        if int(ack["status"]) == 0:
            runtime.applied_interval_ms = int(ack["interval_ms"])
            status = "applied"
        else:
            status = "rejected"
        self.pending.pop(node_id, None)
        self._publish(node_id, runtime, command_status=status)

    def _retry_expired(self) -> None:
        if self.gear_sender is None:
            return
        now = time.monotonic()
        timeout = float(self.config.get("command_timeout_seconds", 3))
        maximum = int(self.config.get("command_max_attempts", 3))
        for node_id, pending in list(self.pending.items()):
            if now - pending.sent_at < timeout:
                continue
            runtime = self.nodes[node_id]
            if pending.attempts >= maximum:
                self.pending.pop(node_id, None)
                self._publish(node_id, runtime, command_status="timeout")
                continue
            pending.attempts += 1
            pending.sent_at = now
            self.gear_sender(node_id, pending.interval_ms, pending.request_id)
            self._publish(node_id, runtime, command_status="retrying")
