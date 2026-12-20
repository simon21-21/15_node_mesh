#!/usr/bin/env python3
"""Core V4 CSV parser, packet deduplicator, and risk engine for UAV LoRa receiver.

Compatible with Python 3.8+ (Ubuntu 20.04 / ROS1 Noetic on Jetson NX) and has
zero third-party dependencies.
"""
import csv
import datetime as dt
import json
import math
import pathlib
import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


GATEWAY_FIELDS = (
    "mcu_rx_ms", "node_id", "node_kind", "sequence", "via_node",
    "rssi_dbm", "snr_db", "hops", "valid_mask", "report_interval_ms",
    "sample_uptime_ms",
    "acc_x_g", "acc_y_g", "acc_z_g",
    "vel_x_mm_s", "vel_y_mm_s", "vel_z_mm_s",
    "disp_x_um", "disp_y_um", "disp_z_um",
    "freq_x_hz", "freq_y_hz", "freq_z_hz",
    "sensor_temp_c", "distance_mm", "roll_deg", "pitch_deg", "yaw_deg",
    "ambient_temp_c", "relative_humidity_pct", "leak_raw",
)

INTEGER_FIELDS = {
    "mcu_rx_ms", "node_id", "node_kind", "sequence", "via_node", "hops",
    "valid_mask", "report_interval_ms", "sample_uptime_ms", "leak_raw",
}

NODE_KIND_NAMES = {
    1: "distance",
    2: "inclinometer",
    4: "environment",
    5: "temphum",
    6: "water",
}

NODE_KIND_CN = {
    1: "振动+距离",
    2: "振动+倾角",
    4: "振动+温湿度+水浸",
    5: "振动+温湿度",
    6: "振动+距离+水浸",
}

EXPECTED_VALID_MASK = {
    1: 0x03,
    2: 0x05,
    4: 0x39,
    5: 0x19,
    6: 0x23,
}

ALLOWED_REPORT_INTERVALS = (500, 1000, 3000)
SENSOR_NODE_IDS = range(1, 16)
LEVELS = ("normal", "warning", "high")
LEVEL_CODES = {"normal": 0, "warning": 1, "high": 2}


def local_time_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def _parse_kv_fields(parts: List[str]) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for item in parts:
        if "=" in item:
            k, v = item.split("=", 1)
            result[k.strip()] = v.strip()
    return result


def parse_sniffer_line(line: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Classify and parse one serial line from the E290 UAV sniffer."""
    line = line.strip()
    if not line:
        return "empty", None

    if line.startswith("PONG,"):
        return "pong", _parse_kv_fields(line.split(",")[1:])

    if line.startswith("STATUS,"):
        return "status", _parse_kv_fields(line.split(",")[1:])

    if line.startswith("INSPECT_RX,"):
        parts = line.split(",")
        if len(parts) != 10:
            return "malformed", None
        try:
            return "inspection_rx", {
                "rx_time_iso": local_time_iso(),
                "mcu_rx_ms": int(parts[1]),
                "node_id": int(parts[2]),
                "duration_s": int(parts[3]),
                "sensor_mask": int(parts[4]),
                "demand_percent": int(parts[5]),
                "request_id": int(parts[6]),
                "rssi_dbm": float(parts[7]),
                "snr_db": float(parts[8]),
                "hops": int(parts[9]),
                "action_mode": "relax" if (int(parts[4]) & 0x80) else "boost",
            }
        except ValueError:
            return "malformed", None

    if line.startswith("RISKGEAR_RX,"):
        parts = line.split(",")
        if len(parts) != 9:
            return "malformed", None
        try:
            mcu_rx_ms = int(parts[1])
            target_node = int(parts[2])
            interval_ms = int(parts[3])
            request_id = int(parts[4])
            via_node = int(parts[5])
            rssi_dbm = float(parts[6])
            snr_db = float(parts[7])
            hops = int(parts[8])
        except ValueError:
            return "malformed", None
        if target_node not in SENSOR_NODE_IDS or interval_ms not in ALLOWED_REPORT_INTERVALS:
            return "malformed", None
        return "risk_gear", {
            "rx_time_iso": local_time_iso(),
            "mcu_rx_ms": mcu_rx_ms,
            "node_id": target_node,
            "interval_ms": interval_ms,
            "request_id": request_id,
            "via_node": via_node,
            "rssi_dbm": rssi_dbm,
            "snr_db": snr_db,
            "hops": hops,
        }

    try:
        row = next(csv.reader([line]))
    except csv.Error:
        return "malformed", None

    if tuple(row) == GATEWAY_FIELDS:
        return "header", None

    if len(row) != len(GATEWAY_FIELDS):
        return "info", {"text": line}

    record: Dict[str, Any] = {"rx_time_iso": local_time_iso()}
    try:
        for field_name, raw_val in zip(GATEWAY_FIELDS, row):
            raw_val = raw_val.strip()
            if not raw_val:
                record[field_name] = None
            elif field_name in INTEGER_FIELDS:
                number = float(raw_val)
                if not math.isfinite(number) or not number.is_integer():
                    return "malformed", None
                record[field_name] = int(number)
            else:
                number = float(raw_val)
                record[field_name] = number if math.isfinite(number) else None
    except (ValueError, OverflowError):
        return "malformed", None

    node_id = record["node_id"]
    node_kind = record["node_kind"]
    if node_id not in SENSOR_NODE_IDS or node_kind not in NODE_KIND_NAMES:
        return "malformed", None

    bounds = {
        "sequence": (0, 65535),
        "hops": (0, 4),
        "valid_mask": (0, 63),
        "mcu_rx_ms": (0, 0xFFFFFFFF),
        "sample_uptime_ms": (0, 0xFFFFFFFF),
    }
    for key, (low, high) in bounds.items():
        val = record[key]
        if not isinstance(val, int) or not (low <= val <= high):
            return "malformed", None

    if (
        record["via_node"] not in SENSOR_NODE_IDS
        or record["report_interval_ms"] not in ALLOWED_REPORT_INTERVALS
    ):
        return "malformed", None

    record["node_kind_name"] = NODE_KIND_NAMES.get(node_kind, "unknown")
    return "data", record


class PacketDeduplicator:
    """Deduplicate direct + relayed copies heard by passive LoRa sniffer.

    A passive sniffer hears both direct transmissions and parent-relayed copies
    of the exact same logical packet (same origin node_id + sequence +
    sample_uptime_ms). Deduplicating before risk analysis prevents multi-hop
    duplicates from distorting rolling windows and hysteresis counts.
    """

    def __init__(self, cache_size_per_node: int = 32) -> None:
        self._cache_size = max(8, int(cache_size_per_node))
        self._seen: Dict[int, deque] = {
            nid: deque(maxlen=self._cache_size) for nid in SENSOR_NODE_IDS
        }
        self._last_uptime: Dict[int, int] = {}

    def is_duplicate(self, record: Dict[str, Any]) -> bool:
        node_id = int(record["node_id"])
        sequence = int(record["sequence"])
        sample_uptime = int(record["sample_uptime_ms"])
        if node_id not in self._seen:
            return False

        # Detect node reboot: sample_uptime_ms drops significantly.
        prev_uptime = self._last_uptime.get(node_id)
        if prev_uptime is not None and sample_uptime + 5000 < prev_uptime:
            self._seen[node_id].clear()
        self._last_uptime[node_id] = sample_uptime

        key = (sequence, sample_uptime)
        if key in self._seen[node_id]:
            return True
        self._seen[node_id].append(key)
        return False


def _finite(record: Dict[str, Any], field_name: str) -> Optional[float]:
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


def _range_score(
    value: float,
    normal_min: float,
    normal_max: float,
    danger_min: float,
    danger_max: float,
) -> float:
    if normal_min <= value <= normal_max:
        return 0.0
    if value < normal_min:
        span = max(1e-9, normal_min - danger_min)
        return min(1.0, (normal_min - value) / span)
    span = max(1e-9, danger_max - normal_max)
    return min(1.0, (value - normal_max) / span)


@dataclass
class NodeRiskRuntime:
    samples: deque
    recent_scores: deque = field(default_factory=lambda: deque(maxlen=5))
    level: str = "normal"
    score: float = 0.0
    reasons: List[str] = field(default_factory=list)
    stable_count: int = 0
    last_change_monotonic: float = field(default_factory=time.monotonic)
    last_seen_monotonic: Optional[float] = None
    last_alert_monotonic: float = 0.0
    last_alert_level: str = "normal"
    last_alert_reasons: Tuple[str, ...] = ()
    angle_baseline: Optional[Tuple[float, float, float]] = None
    baseline_candidates: List[Tuple[float, float, float]] = field(default_factory=list)
    leak_baseline: Optional[int] = None
    latest_record: Optional[Dict[str, Any]] = None
    source: str = "local_analyzer"
    packet_count: int = 0
    gateway_gear_ms: Optional[int] = None
    gateway_gear_monotonic: Optional[float] = None
    modality_scores: Dict[str, float] = field(default_factory=dict)
    dst_belief: float = 0.0
    dst_uncertainty: float = 1.0
    dst_conflict: float = 0.0
    synergy_gain: float = 0.0
    synergy_state: str = "baseline"


_MODALITY_RELIABILITY = {
    "vibration": 0.82, "distance": 0.88, "inclination": 0.88,
    "water": 0.85, "environment": 0.68, "vision": 0.92, "fault": 0.86,
}
_MODALITY_BETA_NEG = {
    "vibration": 0.45, "distance": 0.48, "inclination": 0.48,
    "water": 0.35, "environment": 0.30, "vision": 0.65, "fault": 0.25,
}
_PHYSICAL_COUPLING = {
    ("vibration", "distance"): 0.90, ("vibration", "inclination"): 0.85,
    ("distance", "inclination"): 0.92, ("water", "distance"): 0.82,
    ("water", "inclination"): 0.82, ("water", "vibration"): 0.72,
    ("environment", "water"): 0.74, ("environment", "vibration"): 0.38,
    ("environment", "distance"): 0.40, ("environment", "inclination"): 0.40,
}


def _dst_fuse_modalities(modality_scores: Dict[str, float]) -> Dict[str, Any]:
    """Self-contained Deng-Modified DST fusion matching tools/sensor_fusion.py."""
    items = []
    for mod, raw in modality_scores.items():
        if mod == "fault" or raw is None or not math.isfinite(float(raw)):
            continue
        r = max(0.0, min(1.0, float(raw)))
        alpha = _MODALITY_RELIABILITY.get(mod, 0.78)
        beta = _MODALITY_BETA_NEG.get(mod, 0.45)
        ma = alpha * r
        mn = alpha * beta * (1.0 - r)
        mt = max(0.0, 1.0 - ma - mn)
        items.append((mod, r, (ma, mn, mt)))
    if not items:
        return {"dst_belief": 0.0, "dst_uncertainty": 1.0, "dst_conflict": 0.0, "synergy_gain": 0.0, "synergy_state": "baseline"}
    max_b = max(r for _, r, _ in items)
    active = [m for m, r, _ in items if r >= 0.35]
    if len(items) == 1:
        b = items[0][2]
        return {
            "dst_belief": round(b[0], 4), "dst_uncertainty": round(b[2], 4),
            "dst_conflict": 0.0, "synergy_gain": round(b[0] - max_b, 4),
            "synergy_state": "single_modal" if active else "baseline",
        }

    def _jdist(b1, b2):
        da, dn, dt = b1[0] - b2[0], b1[1] - b2[1], b1[2] - b2[2]
        return math.sqrt(max(0.0, 0.5 * (da * da + dn * dn + dt * dt + da * dt + dn * dt)))

    def _pair(b1, b2):
        k = b1[0] * b2[1] + b1[1] * b2[0]
        den = max(1e-6, 1.0 - k)
        ma = (b1[0] * b2[0] + b1[0] * b2[2] + b1[2] * b2[0]) / den
        mn = (b1[1] * b2[1] + b1[1] * b2[2] + b1[2] * b2[1]) / den
        mt = (b1[2] * b2[2]) / den
        s = ma + mn + mt
        return (ma / s, mn / s, mt / s), k

    n = len(items)
    supports = [0.0] * n
    conflicts = []
    active_conflict = 0.0
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            mi, mj = items[i][0], items[j][0]
            c = _PHYSICAL_COUPLING.get((mi, mj), _PHYSICAL_COUPLING.get((mj, mi), 0.50))
            supports[i] += c * (1.0 - _jdist(items[i][2], items[j][2]))
            if j > i:
                _, k_ij = _pair(items[i][2], items[j][2])
                conflicts.append(k_ij)
                if mi in active and mj in active:
                    active_conflict = max(active_conflict, k_ij)
    tot = sum(s + 0.05 for s in supports)
    creds = [(s + 0.05) / tot for s in supports]
    mcred = max(creds)
    disc = []
    for (_, _, b), w in zip(items, creds):
        f = 0.65 + 0.35 * (w / max(1e-6, mcred))
        ma, mn = b[0] * f, b[1] * f
        disc.append((ma, mn, max(0.0, 1.0 - ma - mn)))
    fused = disc[0]
    for nxt in disc[1:]:
        fused, _ = _pair(fused, nxt)
    bel = max(0.0, min(1.0, fused[0]))
    state = "corroborated" if len(active) >= 2 else ("single_modal" if len(active) == 1 else "baseline")
    return {
        "dst_belief": round(bel, 4),
        "dst_uncertainty": round(max(0.0, min(1.0, fused[2])), 4),
        "dst_conflict": round(max(conflicts) if conflicts else 0.0, 4),
        "synergy_gain": round(bel - max_b, 4),
        "synergy_state": state,
    }


class UavRiskEngine:
    """Onboard risk analyzer & point-alert generator for the 15-node cave mesh."""

    def __init__(
        self,
        risk_config: Dict[str, Any],
        point_map: Optional[Dict[str, Any]] = None,
        alert_repeat_sec: float = 2.0,
        node_timeout_sec: float = 30.0,
        platform: str = "uav",
        assigned_nodes: Optional[List[int]] = None,
    ) -> None:
        self.config = risk_config
        self.point_map = (point_map or {}).get("points", {})
        self.alert_repeat_sec = max(0.2, float(alert_repeat_sec))
        self.node_timeout_sec = max(5.0, float(node_timeout_sec))
        self.platform = str(platform or "uav").lower()
        self.assigned_nodes = set(int(x) for x in assigned_nodes) if assigned_nodes else None
        window_size = max(5, int(self.config.get("window_samples", 20)))
        self.nodes: Dict[int, NodeRiskRuntime] = {
            nid: NodeRiskRuntime(samples=deque(maxlen=window_size))
            for nid in SENSOR_NODE_IDS
        }

    @classmethod
    def from_files(
        cls,
        risk_config_path: pathlib.Path,
        point_map_path: Optional[pathlib.Path] = None,
        alert_repeat_sec: float = 2.0,
        node_timeout_sec: float = 30.0,
        platform: str = "uav",
        assigned_nodes: Optional[List[int]] = None,
    ) -> "UavRiskEngine":
        risk_cfg = json.loads(risk_config_path.read_text(encoding="utf-8"))
        pt_map = None
        if point_map_path is not None and point_map_path.exists():
            pt_map = json.loads(point_map_path.read_text(encoding="utf-8"))
        return cls(
            risk_cfg,
            pt_map,
            alert_repeat_sec=alert_repeat_sec,
            node_timeout_sec=node_timeout_sec,
            platform=platform,
            assigned_nodes=assigned_nodes,
        )

    def point_info(self, node_id: int) -> Dict[str, str]:
        info = self.point_map.get(str(node_id), {})
        return {
            "point_name": str(info.get("point_name") or f"P{node_id:02d}"),
            "sensor_group": str(info.get("sensor_group") or ""),
            "zone": str(info.get("zone") or f"tunnel_point_{node_id:02d}"),
        }

    def _node_config(self, node_id: int) -> Dict[str, Any]:
        merged = dict(self.config)
        override = self.config.get("per_node", {}).get(str(node_id), {})
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                copy_dict = dict(merged[key])
                copy_dict.update(value)
                merged[key] = copy_dict
            else:
                merged[key] = value
        return merged

    def process_record(
        self,
        record: Dict[str, Any],
        now_monotonic: Optional[float] = None,
    ) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
        """Process one deduplicated sensor record.

        Returns (node_state_dict, alert_dict_or_None).
        """
        now = time.monotonic() if now_monotonic is None else now_monotonic
        node_id = int(record["node_id"])
        runtime = self.nodes[node_id]
        runtime.samples.append(record)
        runtime.latest_record = record
        runtime.last_seen_monotonic = now
        runtime.packet_count += 1

        score, reasons = self._calculate_score(node_id, runtime, record)
        runtime.score = score
        runtime.reasons = reasons
        runtime.recent_scores.append(score)
        candidate = self._candidate_level(runtime)
        prev_level = runtime.level
        self._apply_hysteresis(node_id, runtime, candidate, now)
        runtime.source = "local_analyzer"

        alert = self._maybe_build_alert(
            node_id, runtime, prev_level=prev_level, now=now
        )
        return self.node_summary(node_id, now), alert

    def process_gateway_gear(
        self,
        gear_event: Dict[str, Any],
        now_monotonic: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Incorporate a gateway RiskGearSet packet heard over LoRa.

        If the ground gateway escalates a node to 500ms (high) or 1000ms
        (warning), propagate that escalation if local analysis has not already
        classified the node at an equal or higher level.
        """
        now = time.monotonic() if now_monotonic is None else now_monotonic
        node_id = int(gear_event["node_id"])
        if node_id not in self.nodes:
            return None
        interval_ms = int(gear_event["interval_ms"])
        runtime = self.nodes[node_id]
        runtime.gateway_gear_ms = interval_ms
        runtime.gateway_gear_monotonic = now

        if interval_ms == 500:
            gw_level, gw_score, gw_reason = "high", 0.90, "网关下发高风险档位(500ms)"
        elif interval_ms == 1000:
            gw_level, gw_score, gw_reason = "warning", 0.55, "网关下发关注档位(1000ms)"
        else:
            return None

        prev_level = runtime.level
        if LEVELS.index(gw_level) > LEVELS.index(runtime.level):
            runtime.level = gw_level
            runtime.score = max(runtime.score, gw_score)
            if gw_reason not in runtime.reasons:
                runtime.reasons = [gw_reason] + list(runtime.reasons)
            runtime.stable_count = 0
            runtime.last_change_monotonic = now
            runtime.source = "gateway_gear"
            return self._build_alert(
                node_id,
                runtime,
                now=now,
                override_meta={
                    "sequence": int(gear_event.get("request_id", 0)),
                    "hops": int(gear_event.get("hops", 0)),
                    "rssi_dbm": float(gear_event.get("rssi_dbm", 0.0)),
                    "snr_db": float(gear_event.get("snr_db", 0.0)),
                },
            )

        return self._maybe_build_alert(
            node_id, runtime, prev_level=prev_level, now=now
        )

    def _calculate_score(
        self,
        node_id: int,
        runtime: NodeRiskRuntime,
        record: Dict[str, Any],
    ) -> Tuple[float, List[str]]:
        cfg = self._node_config(node_id)
        scores: List[Tuple[float, str]] = []
        node_kind = int(record.get("node_kind") or 0)
        valid_mask = int(record.get("valid_mask") or 0)
        expected = EXPECTED_VALID_MASK.get(node_kind, 0)
        if expected and (valid_mask & expected) != expected:
            scores.append((0.85, "传感器读取不完整"))

        if valid_mask & 0x01:
            vib = cfg["vibration"]
            velocity = max(
                abs(_finite(record, f"vel_{axis}_mm_s") or 0.0) for axis in "xyz"
            )
            acceleration = max(
                abs(_finite(record, f"acc_{axis}_g") or 0.0) for axis in "xyz"
            )
            displacement = max(
                abs(_finite(record, f"disp_{axis}_um") or 0.0) for axis in "xyz"
            )
            scores.extend([
                (
                    _upper_score(
                        velocity,
                        vib["velocity_normal_mm_s"],
                        vib["velocity_danger_mm_s"],
                    ),
                    "振动速度偏高",
                ),
                (
                    _upper_score(
                        acceleration,
                        vib["acceleration_normal_g"],
                        vib["acceleration_danger_g"],
                    ),
                    "振动加速度偏高",
                ),
                (
                    _upper_score(
                        displacement,
                        vib["displacement_normal_um"],
                        vib["displacement_danger_um"],
                    ),
                    "振动位移偏高",
                ),
            ])

        if valid_mask & 0x02:
            distance = _finite(record, "distance_mm")
            dist = cfg["distance_mm"]
            if distance is None or not (0.0 < distance < 100000.0):
                scores.append((1.0, "距离数据越界"))
            else:
                deviation = max(
                    dist["normal_min"] - distance,
                    distance - dist["normal_max"],
                    0.0,
                )
                scores.append((
                    min(1.0, deviation / dist["danger_deviation"]),
                    "距离偏离基准区间",
                ))

        if node_kind == 2 and (valid_mask & 0x04):
            angles = tuple(
                _finite(record, field_name)
                for field_name in ("roll_deg", "pitch_deg", "yaw_deg")
            )
            if all(v is not None for v in angles):
                current = (float(angles[0]), float(angles[1]), float(angles[2]))
                inc = cfg["inclination"]
                if runtime.angle_baseline is None:
                    runtime.baseline_candidates.append(current)
                    if len(runtime.baseline_candidates) >= int(inc["baseline_samples"]):
                        runtime.angle_baseline = tuple(
                            statistics.median(vals)
                            for vals in zip(*runtime.baseline_candidates)
                        )
                if runtime.angle_baseline is not None:
                    deviation = max(
                        abs(a - b) for a, b in zip(current, runtime.angle_baseline)
                    )
                    scores.append((
                        _upper_score(
                            deviation,
                            inc["deviation_normal_deg"],
                            inc["deviation_danger_deg"],
                        ),
                        "倾角偏离安装基准",
                    ))
                recent_angles = []
                for sample in list(runtime.samples)[-5:]:
                    vals = tuple(
                        _finite(sample, fn)
                        for fn in ("roll_deg", "pitch_deg", "yaw_deg")
                    )
                    if all(v is not None for v in vals):
                        recent_angles.append(
                            (float(vals[0]), float(vals[1]), float(vals[2]))
                        )
                if len(recent_angles) >= 3:
                    angle_range = max(
                        max(axis_vals) - min(axis_vals)
                        for axis_vals in zip(*recent_angles)
                    )
                    scores.append((
                        _upper_score(
                            angle_range,
                            inc["short_range_normal_deg"],
                            inc["short_range_danger_deg"],
                        ),
                        "短时倾角变化",
                    ))

        if valid_mask & 0x08:
            temperature = _finite(record, "ambient_temp_c")
            env = cfg["environment"]
            if temperature is not None:
                scores.append((
                    _range_score(
                        temperature,
                        env["temperature_normal_min_c"],
                        env["temperature_normal_max_c"],
                        env["temperature_danger_min_c"],
                        env["temperature_danger_max_c"],
                    ),
                    "环境温度异常",
                ))

        if valid_mask & 0x10:
            humidity = _finite(record, "relative_humidity_pct")
            env = cfg["environment"]
            if humidity is not None:
                scores.append((
                    _range_score(
                        humidity,
                        env["humidity_normal_min_pct"],
                        env["humidity_normal_max_pct"],
                        env["humidity_danger_min_pct"],
                        env["humidity_danger_max_pct"],
                    ),
                    "环境湿度异常",
                ))

        if valid_mask & 0x20:
            leak = _finite(record, "leak_raw")
            leak_cfg = cfg["water_leak"]
            if leak is not None:
                leak_value = int(leak)
                configured_alarm = leak_cfg.get("alarm_value")
                if configured_alarm is not None and leak_value == int(configured_alarm):
                    scores.append((1.0, "检测到水浸报警状态"))
                elif runtime.leak_baseline is None:
                    runtime.leak_baseline = leak_value
                elif (
                    leak_cfg.get("treat_change_from_startup_as_high", True)
                    and leak_value != runtime.leak_baseline
                ):
                    scores.append((1.0, "水浸状态偏离启动基准"))

        scores = [
            (max(0.0, min(1.0, s)), r) for s, r in scores if s > 0.0
        ]
        # Compute per-modality DST synergy summary alongside peak risk
        mod_map: Dict[str, float] = {}
        if valid_mask & 0x01:
            mod_map["vibration"] = max([s for s, r in scores if "振动" in r] + [0.0])
        if valid_mask & 0x02:
            mod_map["distance"] = max([s for s, r in scores if "距离" in r] + [0.0])
        if node_kind == 2 and (valid_mask & 0x04):
            mod_map["inclination"] = max([s for s, r in scores if "倾角" in r] + [0.0])
        if valid_mask & 0x18:
            mod_map["environment"] = max([s for s, r in scores if "环境" in r] + [0.0])
        if valid_mask & 0x20:
            mod_map["water"] = max([s for s, r in scores if "水浸" in r] + [0.0])
        if expected and (valid_mask & expected) != expected:
            mod_map["fault"] = 0.85
        dst = _dst_fuse_modalities(mod_map)
        runtime.modality_scores = mod_map
        runtime.dst_belief = float(dst["dst_belief"])
        runtime.dst_uncertainty = float(dst["dst_uncertainty"])
        runtime.dst_conflict = float(dst["dst_conflict"])
        runtime.synergy_gain = float(dst["synergy_gain"])
        runtime.synergy_state = str(dst["synergy_state"])
        if not scores:
            return 0.0, []
        scores.sort(key=lambda item: item[0], reverse=True)
        effective = max(scores[0][0], runtime.dst_belief) if runtime.synergy_state == "corroborated" else scores[0][0]
        reasons = [r for s, r in scores if s >= 0.35][:3]
        if runtime.synergy_state == "corroborated" and len(reasons) < 3:
            reasons.append("多传感器DST协同互证")
        return effective, reasons

    def _candidate_level(self, runtime: NodeRiskRuntime) -> str:
        risk = self.config["risk_levels"]
        if runtime.score >= float(risk["high_score"]):
            return "high"
        recent = list(runtime.recent_scores)[-3:]
        if sum(s >= float(risk["warning_score"]) for s in recent) >= int(
            self.config.get("warning_confirm_samples", 2)
        ):
            return "warning"
        return "normal"

    def _apply_hysteresis(
        self,
        node_id: int,
        runtime: NodeRiskRuntime,
        candidate: str,
        now: float,
    ) -> None:
        if LEVELS.index(candidate) > LEVELS.index(runtime.level):
            runtime.level = candidate
            runtime.stable_count = 0
            runtime.last_change_monotonic = now
            return
        if candidate == runtime.level:
            runtime.stable_count = 0
            return
        runtime.stable_count += 1
        cfg = self._node_config(node_id)
        if (
            runtime.stable_count >= int(cfg["downgrade_stable_samples"])
            and now - runtime.last_change_monotonic
            >= float(cfg["minimum_level_hold_seconds"])
        ):
            runtime.level = candidate
            runtime.stable_count = 0
            runtime.last_change_monotonic = now

    def _maybe_build_alert(
        self,
        node_id: int,
        runtime: NodeRiskRuntime,
        prev_level: str,
        now: float,
    ) -> Optional[Dict[str, Any]]:
        reasons_key = tuple(runtime.reasons)
        level_changed = runtime.level != prev_level
        in_risk = runtime.level in ("warning", "high")
        reasons_changed = in_risk and reasons_key != runtime.last_alert_reasons
        repeat_due = in_risk and (now - runtime.last_alert_monotonic >= self.alert_repeat_sec)

        if level_changed or reasons_changed or repeat_due:
            return self._build_alert(node_id, runtime, now=now)
        return None

    def _build_alert(
        self,
        node_id: int,
        runtime: NodeRiskRuntime,
        now: float,
        override_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        runtime.last_alert_monotonic = now
        runtime.last_alert_level = runtime.level
        runtime.last_alert_reasons = tuple(runtime.reasons)

        pinfo = self.point_info(node_id)
        rec = runtime.latest_record or {}
        meta = override_meta or {}
        node_kind = int(rec.get("node_kind") or 0)
        sensor_snapshot: Dict[str, Any] = {}
        for k in (
            "distance_mm", "roll_deg", "pitch_deg", "yaw_deg",
            "ambient_temp_c", "relative_humidity_pct", "leak_raw",
            "vel_x_mm_s", "vel_y_mm_s", "vel_z_mm_s",
            "acc_x_g", "acc_y_g", "acc_z_g", "valid_mask",
        ):
            if k in rec and rec[k] is not None:
                sensor_snapshot[k] = rec[k]

        return {
            "timestamp": local_time_iso(),
            "node_id": node_id,
            "point_name": pinfo["point_name"],
            "zone": pinfo["zone"],
            "node_kind": node_kind,
            "node_kind_name": NODE_KIND_NAMES.get(node_kind, pinfo["sensor_group"] or "unknown"),
            "risk_level": runtime.level,
            "risk_level_code": LEVEL_CODES[runtime.level],
            "risk_score": round(runtime.score * 100.0, 1),
            "dst_belief": runtime.dst_belief,
            "dst_uncertainty": runtime.dst_uncertainty,
            "dst_conflict": runtime.dst_conflict,
            "synergy_gain": runtime.synergy_gain,
            "synergy_state": runtime.synergy_state,
            "reasons": list(runtime.reasons),
            "sequence": int(meta.get("sequence", rec.get("sequence") or 0)),
            "hops": int(meta.get("hops", rec.get("hops") or 0)),
            "rssi_dbm": float(meta.get("rssi_dbm", rec.get("rssi_dbm") or 0.0)),
            "snr_db": float(meta.get("snr_db", rec.get("snr_db") or 0.0)),
            "source": runtime.source,
            "sensors": sensor_snapshot,
        }

    def active_risk_points(self, now_monotonic: Optional[float] = None, *, filter_assigned: bool = True) -> List[int]:
        """Return currently anomalous point IDs sorted by severity & score."""
        now = time.monotonic() if now_monotonic is None else now_monotonic
        ranked: List[Tuple[int, float, int]] = []
        for nid, rt in self.nodes.items():
            if filter_assigned and self.assigned_nodes is not None and nid not in self.assigned_nodes:
                continue
            if rt.level not in ("warning", "high"):
                continue
            # Keep gateway-escalated or recently heard risk nodes active
            latest_ts = rt.last_seen_monotonic
            if rt.gateway_gear_monotonic is not None:
                if latest_ts is None or rt.gateway_gear_monotonic > latest_ts:
                    latest_ts = rt.gateway_gear_monotonic
            if latest_ts is not None and (now - latest_ts) > self.node_timeout_sec * 3:
                continue
            ranked.append((LEVEL_CODES[rt.level], rt.score, -nid))
        ranked.sort(reverse=True)
        return [-item[2] for item in ranked]

    def risk_map(self, now_monotonic: Optional[float] = None) -> Dict[int, float]:
        """Return {node_id: risk_0_to_1} for all recently heard nodes."""
        now = time.monotonic() if now_monotonic is None else now_monotonic
        out: Dict[int, float] = {}
        for nid, rt in self.nodes.items():
            if rt.last_seen_monotonic is not None and (now - rt.last_seen_monotonic) <= self.node_timeout_sec * 3:
                out[nid] = round(rt.score, 4)
        return out

    def target_point_id(self, now_monotonic: Optional[float] = None) -> int:
        pts = self.active_risk_points(now_monotonic)
        return pts[0] if pts else 0

    def node_summary(self, node_id: int, now_monotonic: Optional[float] = None) -> Dict[str, Any]:
        now = time.monotonic() if now_monotonic is None else now_monotonic
        rt = self.nodes[node_id]
        pinfo = self.point_info(node_id)
        age = None if rt.last_seen_monotonic is None else round(now - rt.last_seen_monotonic, 1)
        online = age is not None and age <= self.node_timeout_sec
        return {
            "node_id": node_id,
            "point_name": pinfo["point_name"],
            "online": online,
            "age_sec": age,
            "packets": rt.packet_count,
            "risk_level": rt.level,
            "risk_level_code": LEVEL_CODES[rt.level],
            "risk_score": round(rt.score * 100.0, 1),
            "dst_belief": rt.dst_belief,
            "dst_uncertainty": rt.dst_uncertainty,
            "dst_conflict": rt.dst_conflict,
            "synergy_gain": rt.synergy_gain,
            "synergy_state": rt.synergy_state,
            "reasons": list(rt.reasons),
            "source": rt.source,
        }

    def full_status_snapshot(
        self,
        serial_state: Dict[str, Any],
        now_monotonic: Optional[float] = None,
    ) -> Dict[str, Any]:
        now = time.monotonic() if now_monotonic is None else now_monotonic
        active_pts = self.active_risk_points(now, filter_assigned=True)
        all_active_pts = self.active_risk_points(now, filter_assigned=False)
        heard_nodes = [
            nid for nid, rt in self.nodes.items() if rt.last_seen_monotonic is not None
        ]
        online_nodes = [
            nid
            for nid, rt in self.nodes.items()
            if rt.last_seen_monotonic is not None
            and (now - rt.last_seen_monotonic) <= self.node_timeout_sec
        ]
        return {
            "timestamp": local_time_iso(),
            "platform": self.platform,
            "assigned_nodes": sorted(self.assigned_nodes) if self.assigned_nodes is not None else None,
            "serial": serial_state,
            "heard_count": len(heard_nodes),
            "online_count": len(online_nodes),
            "target_point_id": active_pts[0] if active_pts else 0,
            "active_risk_points": active_pts,
            "all_active_risk_points": all_active_pts,
            "risk_map": {str(k): v for k, v in self.risk_map(now).items()},
            "nodes": {
                str(nid): self.node_summary(nid, now)
                for nid in SENSOR_NODE_IDS
                if self.nodes[nid].last_seen_monotonic is not None
                or self.nodes[nid].level != "normal"
            },
        }
