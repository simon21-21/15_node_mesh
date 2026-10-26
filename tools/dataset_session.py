"""Current-run dataset labels and disk-backed statistics (no browser history limit)."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import pathlib
import sqlite3
import threading
import time

try:
    from .risk_analyzer import EXPECTED_VALID_MASK
except ImportError:
    from risk_analyzer import EXPECTED_VALID_MASK


METRICS = {
    "risk_score": ("风险分数", "分"),
    "velocity": ("三轴最大振动速度", "mm/s"),
    "acceleration": ("三轴最大绝对加速度", "g"),
    "displacement": ("三轴最大振动位移", "μm"),
    "distance": ("距离", "mm"),
    "inclination": ("相对安装基准最大倾角偏差", "°"),
    "temperature": ("环境温度", "°C"),
    "humidity": ("相对湿度", "%RH"),
    "water": ("水浸原始状态", "RAW"),
}
LABEL_FIELDS = (
    "record_id", "source_epoch", "is_unique_sample", "sample_quality", "training_eligible",
    "risk_score", "score_band", "risk_level", "risk_types", "risk_reasons",
    "baseline_ready", "angle_baseline", "leak_baseline",
)
TYPE_RULES = (
    ("振动速度", "vibration_velocity"), ("振动加速度", "vibration_acceleration"),
    ("振动位移", "vibration_displacement"), ("距离", "distance"),
    ("倾角", "inclination"), ("温度", "temperature"), ("湿度", "humidity"),
    ("水浸", "water_leak"), ("读取不完整", "sensor_fault"),
)
REQUIRED = {
    1: [f"{prefix}_{axis}_{unit}" for prefix, unit in
        (("acc", "g"), ("vel", "mm_s"), ("disp", "um"), ("freq", "hz")) for axis in "xyz"],
    2: ["distance_mm"], 4: ["roll_deg", "pitch_deg", "yaw_deg"],
    8: ["ambient_temp_c"], 16: ["relative_humidity_pct"], 32: ["leak_raw"],
}


def finite(value):
    return isinstance(value, (float, int)) and math.isfinite(value)


class DatasetSession:
    def __init__(self, config: dict, fields: tuple[str, ...], *, demo: bool = False):
        self.config = json.loads(json.dumps(config))
        self.fields = fields
        self.demo = demo
        self.lock = threading.RLock()
        self.db = None
        self.paths: dict[str, pathlib.Path] = {}
        self.file = None
        self.writer = None
        self.started = time.time()
        self.sources: dict[int, tuple[int, int, int]] = {}
        self.baselines: dict[str, dict] = {}
        self.error: str | None = None

    def begin(self, raw_path: pathlib.Path):
        with self.lock:
            try:
                self._begin(raw_path)
            except (OSError, sqlite3.Error) as exc:
                self.close()
                self.error = f"数据集文件创建失败：{exc}"

    def _begin(self, raw_path: pathlib.Path):
        with self.lock:
            if self.db is not None:
                return
            self.paths = {"raw": raw_path,
                "labeled": raw_path.with_name(raw_path.stem + "_labeled.csv"),
                "metadata": raw_path.with_name(raw_path.stem + "_session.json"),
                "index": raw_path.with_name(raw_path.stem + "_dataset.sqlite3")}
            self.db = sqlite3.connect(self.paths["index"], check_same_thread=False)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, ts REAL, node INTEGER, kind INTEGER, "
                "unique_sample INTEGER, quality TEXT, eligible INTEGER, level TEXT, band TEXT, "
                + ", ".join(f"{key} REAL" for key in METRICS) + ")")
            self.db.execute("CREATE INDEX records_time ON records(ts)")
            self.db.execute("CREATE INDEX records_node_time ON records(node, ts)")
            self.db.execute("CREATE TABLE seen (node INTEGER, epoch INTEGER, uptime INTEGER, PRIMARY KEY(node, epoch, uptime))")
            self.db.execute("CREATE TABLE types (record_id INTEGER, type TEXT)")
            self.db.execute("CREATE INDEX types_record ON types(record_id)")
            self.db.commit()
            self.file = self.paths["labeled"].open("x", encoding="utf-8-sig", newline="")
            self.writer = csv.writer(self.file)
            self.writer.writerow(("pc_time_iso",) + self.fields + LABEL_FIELDS)
            self.file.flush()
            self._metadata()

    def _metadata(self):
        payload = {"schema_version": 1, "protocol_version": 4, "demo": self.demo,
            "started_at": dt.datetime.fromtimestamp(self.started).astimezone().isoformat(),
            "risk_config": self.config, "node_baselines": self.baselines,
            "files": {key: str(path.resolve()) for key, path in self.paths.items()},
            "label_source": "configured_rule_engine_not_ground_truth",
            "quality_values": ["ready", "warming_up", "invalid", "unsupported"],
            "unique_sample_rule": "node + inferred source epoch + sample_uptime_ms; reboot inferred from decreasing sample uptime and sequence; not a hardware boot ID",
            "training_eligible_rule": "unique sample with complete finite sensor fields and established baseline",
            "risk_types_multilabel": True,
            "risk_level_note": "stateful confirmation/hysteresis; score_band uses instantaneous score thresholds"}
        target = self.paths["metadata"]
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(target)

    def _config(self, node):
        result = dict(self.config)
        for key, value in self.config.get("per_node", {}).get(str(node), {}).items():
            result[key] = {**result[key], **value} if isinstance(value, dict) and isinstance(result.get(key), dict) else value
        return result

    @staticmethod
    def _metrics(record, label):
        mask = int(record.get("valid_mask") or 0)
        out = dict.fromkeys(METRICS)
        out["risk_score"] = label["risk_score"]
        for key, prefix, unit in (("velocity", "vel", "mm_s"), ("acceleration", "acc", "g"), ("displacement", "disp", "um")):
            values = [record.get(f"{prefix}_{axis}_{unit}") for axis in "xyz"]
            if mask & 1 and all(finite(v) for v in values):
                out[key] = max(abs(v) for v in values)
        for key, field, bit in (("distance", "distance_mm", 2), ("temperature", "ambient_temp_c", 8),
                                ("humidity", "relative_humidity_pct", 16), ("water", "leak_raw", 32)):
            if mask & bit and finite(record.get(field)):
                out[key] = record[field]
        if out["water"] not in (0, 1):
            out["water"] = None
        angles = [record.get(f"{axis}_deg") for axis in ("roll", "pitch", "yaw")]
        if mask & 4 and label.get("angle_baseline") and all(finite(v) for v in angles):
            out["inclination"] = max(abs(a-b) for a, b in zip(angles, label["angle_baseline"]))
        return out

    def add(self, record: dict, label: dict):
        with self.lock:
            try:
                self._add(record, label)
            except (OSError, sqlite3.Error) as exc:
                # Preserve raw collection and risk control; expose export failure prominently.
                if self.db is not None:
                    self.db.rollback()
                self.error = f"数据集标签保存失败：{exc}"

    def _add(self, record, label):
        if self.db is None:
            return
        node = int(record["node_id"])
        kind = int(record.get("node_kind") or 0)
        mask = int(record.get("valid_mask") or 0)
        expected = EXPECTED_VALID_MASK.get(kind)
        complete = bool(expected) and mask & expected == expected and all(
            finite(record.get(field)) for bit, fields in REQUIRED.items() if expected & bit for field in fields)
        if expected and expected & 32 and record.get("leak_raw") not in (0, 1):
            complete = False
        if not isinstance(record.get("sample_uptime_ms"), int) or record["sample_uptime_ms"] < 0:
            complete = False
        quality = "unsupported" if expected is None else "invalid" if not complete else "ready" if label["baseline_ready"] else "warming_up"
        uptime = int(record["sample_uptime_ms"]) if finite(record.get("sample_uptime_ms")) else -int(record["_record_id"])
        sequence = int(record.get("sequence") or 0)
        epoch, previous_uptime, previous_sequence = self.sources.get(node, (0, uptime, sequence))
        # A sequence wrap alone is not a reboot. On-air reordering is not a new epoch.
        if (previous_uptime - uptime > 5000 and sequence <= 4 and previous_sequence > 8
                and previous_sequence - sequence < 32768):
            epoch += 1
        self.sources[node] = epoch, uptime, sequence
        before = self.db.total_changes
        self.db.execute("INSERT OR IGNORE INTO seen VALUES (?, ?, ?)", (node, epoch, uptime))
        unique = self.db.total_changes > before
        reasons = label.get("risk_reasons", [])
        types = sorted({code for text, code in TYPE_RULES if any(text in reason for reason in reasons)})
        if not complete and expected:
            types = sorted(set(types) | {"sensor_fault"})
        metrics = self._metrics(record, label)
        timestamp = dt.datetime.fromisoformat(str(record["pc_time_iso"])).timestamp()
        eligible = unique and quality == "ready"
        record_id = int(record["_record_id"])
        values = [record_id, timestamp, node, kind, int(unique), quality, int(eligible),
                  label["risk_level"], label["score_band"], *metrics.values()]
        self.db.execute("INSERT INTO records VALUES (" + ",".join("?" for _ in values) + ")", values)
        self.db.executemany("INSERT INTO types VALUES (?, ?)", [(record_id, value) for value in types])
        exported = {**label, "record_id": record_id, "source_epoch": epoch,
                    "is_unique_sample": int(unique), "sample_quality": quality,
                    "training_eligible": int(eligible), "risk_types": types}
        self.writer.writerow([record.get("pc_time_iso"), *[record.get(f) for f in self.fields],
            *[json.dumps(exported[f], ensure_ascii=False) if isinstance(exported.get(f), (list, tuple))
              else exported.get(f) for f in LABEL_FIELDS]])
        self.file.flush()
        self.db.commit()
        baseline = {"angle_baseline": label.get("angle_baseline"), "leak_baseline": label.get("leak_baseline")}
        if self.baselines.get(str(node)) != baseline:
            self.baselines[str(node)] = baseline
            self._metadata()

    def snapshot(self, *, node=0, window=0, metric="risk_score", population="unique"):
        if metric not in METRICS or window not in (0, 300, 1800) or population not in ("records", "unique", "eligible"):
            raise ValueError("无效的数据集筛选条件")
        with self.lock:
            now = time.time()
            result = {"started_at": self.started, "server_time": now, "demo": self.demo,
                "error": self.error, "files": {k: str(p.resolve()) for k, p in self.paths.items() if k != "index" and p.is_file()},
                "processed_records": 0,
                "nodes": [], "summary": {"records": 0, "unique_samples": 0, "eligible": 0, "invalid": 0, "warming_up": 0, "unsupported": 0},
                "levels": {}, "bands": {}, "types": {}, "thresholds": [],
                "metrics": [{"key": k, "label": v[0], "unit": v[1]} for k, v in METRICS.items()],
                "histogram": {"metric": metric, "unit": METRICS[metric][1], "bins": [], "count": 0},
                "selection": {"node": node, "window": window, "population": population}}
            if self.db is None:
                return result
            self.db.row_factory = sqlite3.Row
            all_nodes = self.db.execute("SELECT node, kind, COUNT(*) records, SUM(unique_sample) unique_samples, SUM(eligible) eligible, MAX(ts) last_seen FROM records GROUP BY node ORDER BY node").fetchall()
            result["nodes"] = [{**dict(row), "online": now - row["last_seen"] <= 45} for row in all_nodes]
            result["processed_records"] = sum(row["records"] for row in all_nodes)
            clauses, args = ["1=1"], []
            if node:
                clauses.append("node=?")
                args.append(node)
            if window:
                clauses.append("ts>=?")
                args.append(now-window)
            where = " AND ".join(clauses)
            summary = self.db.execute(f"SELECT COUNT(*) records, COALESCE(SUM(unique_sample),0) unique_samples, COALESCE(SUM(eligible),0) eligible, COALESCE(SUM(quality='invalid'),0) invalid, COALESCE(SUM(quality='warming_up'),0) warming_up, COALESCE(SUM(quality='unsupported'),0) unsupported FROM records WHERE {where}", args).fetchone()
            result["summary"] = dict(summary)
            if population == "unique":
                where += " AND unique_sample=1"
            elif population == "eligible":
                where += " AND eligible=1"
            for column, key in (("level", "levels"), ("band", "bands")):
                result[key] = dict(self.db.execute(f"SELECT {column},COUNT(*) FROM records WHERE {where} GROUP BY {column}", args).fetchall())
            result["types"] = dict(self.db.execute(f"SELECT type,COUNT(*) FROM types JOIN records ON records.id=types.record_id WHERE {where} GROUP BY type ORDER BY COUNT(*) DESC", args).fetchall())
            metric_bit = {"velocity": 1, "acceleration": 1, "displacement": 1, "distance": 2,
                          "inclination": 4, "temperature": 8, "humidity": 16, "water": 32}.get(metric, 0)
            selected_nodes = [row["node"] for row in all_nodes if (not node or row["node"] == node)
                              and (not metric_bit or EXPECTED_VALID_MASK.get(row["kind"], 0) & metric_bit)]
            result["thresholds"] = [self._threshold(n, metric) for n in selected_nodes]
            ranges = self.db.execute(f"SELECT MIN({metric}),MAX({metric}),COUNT({metric}) FROM records WHERE {where}", args).fetchone()
            low, high, count = ranges
            result["histogram"]["count"] = count
            if not count:
                return result
            if metric == "risk_score":
                edges = sorted(set([float(v) for v in range(0, 101, 5)] + [
                    float(self.config["risk_levels"][key])*100 for key in ("warning_score", "high_score")]))
            elif metric == "water":
                edges = [-0.5, 0.5, 1.5]
            else:
                margin = max(abs(low)*0.05, 0.5) if low == high else (high-low)*0.04
                low, high = low-margin, high+margin
                edges = [low+(high-low)*i/24 for i in range(25)]
            # Bin and group in one scan rather than scanning the session once per bar.
            bins = [{"low": left, "high": right, "count": 0, "bands": {}}
                    for left, right in zip(edges, edges[1:])]
            cases = " ".join(f"WHEN {metric} < ? THEN {i}" for i in range(len(bins)-1))
            rows = self.db.execute(f"SELECT CASE {cases} ELSE {len(bins)-1} END bucket,band,COUNT(*) "
                f"FROM records WHERE {where} AND {metric} IS NOT NULL GROUP BY bucket,band",
                [*edges[1:-1], *args]).fetchall()
            for bucket, band, amount in rows:
                bins[bucket]["bands"][band] = amount
                bins[bucket]["count"] += amount
            result["histogram"]["bins"] = bins
            return result

    def _threshold(self, node, metric):
        cfg = self._config(node)
        result = {"node": node, "metric": metric, "warning_score": self.config["risk_levels"]["warning_score"]*100,
                  "high_score": self.config["risk_levels"]["high_score"]*100}
        if metric == "risk_score":
            result.update(mode="score", low=0, high=100)
        elif metric in ("velocity", "acceleration", "displacement", "inclination"):
            keys = {"velocity": ("vibration", "velocity_normal_mm_s", "velocity_danger_mm_s"),
                    "acceleration": ("vibration", "acceleration_normal_g", "acceleration_danger_g"),
                    "displacement": ("vibration", "displacement_normal_um", "displacement_danger_um"),
                    "inclination": ("inclination", "deviation_normal_deg", "deviation_danger_deg")}
            group, normal, danger = keys[metric]
            a, b = float(cfg[group][normal]), float(cfg[group][danger])
            result.update(mode="upper", normal=a, danger=b,
                          warning=a+(b-a)*result["warning_score"]/100,
                          high=a+(b-a)*result["high_score"]/100)
        elif metric == "distance":
            d = cfg["distance_mm"]
            result.update(mode="range", normal_low=d["normal_min"], normal_high=d["normal_max"],
                warning_low=d["normal_min"]-d["danger_deviation"]*result["warning_score"]/100,
                warning_high=d["normal_max"]+d["danger_deviation"]*result["warning_score"]/100,
                high_low=d["normal_min"]-d["danger_deviation"]*result["high_score"]/100,
                high_high=d["normal_max"]+d["danger_deviation"]*result["high_score"]/100)
        elif metric in ("temperature", "humidity"):
            stem, unit = ("temperature", "c") if metric == "temperature" else ("humidity", "pct")
            env = cfg["environment"]
            a,b,c,d = [float(env[f"{stem}_{name}_{unit}"]) for name in ("normal_min", "normal_max", "danger_min", "danger_max")]
            result.update(mode="range", normal_low=a, normal_high=b,
                warning_low=a-(a-c)*result["warning_score"]/100, warning_high=b+(d-b)*result["warning_score"]/100,
                high_low=a-(a-c)*result["high_score"]/100, high_high=b+(d-b)*result["high_score"]/100)
        else:
            result.update(mode="state", alarm_value=cfg["water_leak"]["alarm_value"],
                          track_change=cfg["water_leak"].get("treat_change_from_startup_as_high", True),
                          baseline=self.baselines.get(str(node), {}).get("leak_baseline")
                          if cfg["water_leak"]["alarm_value"] is None else None)
        return result

    def close(self):
        with self.lock:
            if self.file:
                self.file.close()
                self.file = None
            if self.db:
                self.db.close()
                self.db = None
