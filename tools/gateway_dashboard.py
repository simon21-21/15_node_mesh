#!/usr/bin/env python3
"""Local serial logger and live dashboard for the E290 mesh gateway."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import math
import pathlib
import queue
import threading
import time
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse



try:
    from .risk_analyzer import RiskAnalyzer
    from .dataset_session import DatasetSession
    from .visual_inspection import InspectionCoordinator
except ImportError:
    from risk_analyzer import RiskAnalyzer
    from dataset_session import DatasetSession
    from visual_inspection import InspectionCoordinator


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
NODE_KIND_NAMES = {1: "距离", 2: "倾角", 4: "环境"}


NODE_KIND_NAMES.update({5: "温湿度", 6: "水浸"})
ALLOWED_REPORT_INTERVALS = (500, 1000, 3000)
SENSOR_NODE_IDS = range(1, 16)
COMPACT_PACKET_AIRTIME_MS = 25.664  # 54 bytes, SF7, BW500, CR 4/5, CRC on


def local_time_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def parse_gateway_line(line: str) -> tuple[str, dict[str, object] | None]:
    """Classify one gateway line as header, data, or status text."""
    line = line.strip()
    if not line:
        return "empty", None
    try:
        row = next(csv.reader([line]))
    except csv.Error:
        return "malformed", None
    if tuple(row) == GATEWAY_FIELDS:
        return "header", None
    if len(row) != len(GATEWAY_FIELDS):
        return "status", None

    record: dict[str, object] = {"pc_time_iso": local_time_iso()}
    try:
        for field, value in zip(GATEWAY_FIELDS, row):
            value = value.strip()
            if not value:
                record[field] = None
            elif field in INTEGER_FIELDS:
                number = float(value)
                if not math.isfinite(number) or not number.is_integer():
                    return "malformed", None
                record[field] = int(number)
            else:
                number = float(value)
                record[field] = number if math.isfinite(number) else None
    except (ValueError, OverflowError):
        return "malformed", None

    node_id = record["node_id"]
    node_kind = record["node_kind"]
    if node_id not in SENSOR_NODE_IDS or node_kind not in NODE_KIND_NAMES:
        return "malformed", None
    bounds = {"sequence": (0, 65535), "hops": (0, 4), "valid_mask": (0, 63),
              "mcu_rx_ms": (0, 0xFFFFFFFF), "sample_uptime_ms": (0, 0xFFFFFFFF)}
    if any(not isinstance(record[key], int) or not low <= record[key] <= high
           for key, (low, high) in bounds.items()):
        return "malformed", None
    if record["via_node"] not in SENSOR_NODE_IDS or record["report_interval_ms"] not in ALLOWED_REPORT_INTERVALS:
        return "malformed", None
    record["node_kind_name"] = NODE_KIND_NAMES.get(node_kind, "未知")
    return "data", record


def parse_config_ack(line: str) -> dict[str, int] | None:
    parts = line.strip().split(",")
    if len(parts) != 6 or parts[0] != "CFGACK":
        return None
    try:
        node_id, request_id, mode, interval_ms, status = map(int, parts[1:])
    except ValueError:
        return None
    if not 1 <= node_id <= 15 or mode not in (0, 1):
        return None
    return {
        "node_id": node_id,
        "request_id": request_id,
        "mode": mode,
        "interval_ms": interval_ms,
        "status": status,
    }


def parse_gear_ack(line: str) -> dict[str, int] | None:
    parts = line.strip().split(",")
    if len(parts) != 5 or parts[0] != "GEARACK":
        return None
    try:
        node_id, request_id, interval_ms, status = map(int, parts[1:])
    except ValueError:
        return None
    if not 1 <= node_id <= 15 or interval_ms not in ALLOWED_REPORT_INTERVALS:
        return None
    return {
        "node_id": node_id,
        "request_id": request_id,
        "interval_ms": interval_ms,
        "status": status,
    }


def parse_inspection_status(line):
    parts=line.strip().split(',')
    if len(parts)!=7 or parts[0] not in ('IACK','ISTATE'):return None
    try:values=list(map(int,parts[1:]))
    except ValueError:return None
    if parts[0]=='IACK':
        node,request,status,remaining,mask,demand=values;uptime=None
        if status not in (0,1,2):return None
    else:
        node,uptime,request,remaining,mask,demand=values;status=0
        if not 0<=uptime<=0xFFFFFFFF:return None
    valid_mask = (mask & 0x07) != 0 and (mask & ~0x87) == 0
    if not (1<=node<=15 and 0<=request<=65535 and 0<=remaining<=120 and valid_mask and 1<=demand<=100):return None
    return dict(kind='ack' if parts[0]=='IACK' else 'status',node_id=node,request_id=request,status=status,
                remaining_seconds=remaining,sensor_mask=mask,demand_percent=demand,
                action_mode='relax' if (mask & 0x80) else 'boost',node_uptime_ms=uptime)


SAMPLING_FIELDS = (
    "node_id", "node_uptime_ms", "sensor_id", "requested_millihz",
    "applied_hz", "poll_ms", "age_ms", "learned_samples",
    "risk_percent", "flags", "vibration_mode", "applied_setting",
)


def parse_sampling_status(line: str) -> dict[str, object] | None:
    parts = line.strip().split(",")
    if len(parts) not in (12, 13) or parts[0] != "SCTRL":
        return None
    try:
        values = list(map(int, parts[1:]))
    except ValueError:
        return None
    if len(values) == 11:
        values.append(255)  # original gateway status has no per-device setting
    node, uptime, sensor, target, applied, poll, age, count, risk, flags, mode, setting = values
    if (not 1 <= node <= 15 or not 0 <= sensor < 5 or
            not 0 <= uptime <= 0xFFFFFFFF or not 0 <= target <= 32000000 or
            not 0 <= applied <= 32000 or not 1 <= poll <= 65535 or
            not 0 <= age <= 65535 or not 0 <= count <= 65535 or
            not 0 <= risk <= 100 or not 0 <= flags <= 255 or
            mode not in (0, 1, 2, 255) or setting not in (*range(10), 254, 255) or
            (setting == 254 and sensor not in (3, 4)) or
            (sensor == 1 and setting not in (0, 1, 2, 255)) or
            (sensor == 2 and setting not in (*range(7), 255))):
        return None
    return {"pc_time_iso": local_time_iso(), **dict(zip(SAMPLING_FIELDS, values))}


class DashboardState:
    def __init__(self, output_dir: pathlib.Path, history_size: int = 1000) -> None:
        self.lock = threading.RLock()
        self.output_dir = output_dir
        self.started_at = local_time_iso()
        self.connection_state = "正在搜索串口"
        self.connected = False
        self.serial_port: str | None = None
        self.last_error: str | None = None
        self.last_serial_line: str | None = None
        self.received = 0
        self.malformed = 0
        self.latest: dict[int, dict[str, object]] = {}
        self.readings: deque[dict[str, object]] = deque(maxlen=history_size)
        self.node_configs: dict[int, dict[str, object]] = {
            node_id: {
                "node_id": node_id,
                "mode": "fixed",
                "interval_ms": 1000,
                "status": "unknown",
                "request_id": None,
                "updated_at": None,
            }
            for node_id in range(1, 16)
        }
        self.sampling_states: dict[int, dict[int, dict[str, object]]] = {}
        self.sampling_log_path: pathlib.Path | None = None
        self._sampling_file = None
        self._sampling_writer = None
        self.output_path: pathlib.Path | None = None
        self._output_file = None
        self._writer: csv.writer | None = None

        self.risk_states: dict[int, dict[str, object]] = {
            node_id: {
                "node_id": node_id,
                "enabled": True,
                "score": 0.0,
                "level": "normal",
                "reasons": [],
                "window_count": 0,
                "desired_interval_ms": 1000,
                "applied_interval_ms": None,
                "command_status": "waiting_data",
                "updated_at": None,
            }
            for node_id in range(1, 16)
        }
        self.dataset: DatasetSession | None = None
        self.inspection = None

    def set_connection(
        self,
        state: str,
        *,
        connected: bool = False,
        port: str | None = None,
        error: str | None = None,
    ) -> None:
        with self.lock:
            self.connection_state = state
            self.connected = connected
            self.serial_port = port
            self.last_error = error

    def note_line(self, line: str) -> None:
        with self.lock:
            self.last_serial_line = line[-300:]

    def note_malformed(self) -> None:
        with self.lock:
            self.malformed += 1

    def _ensure_writer(self) -> None:
        if self._writer is not None:
            return
        self.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.output_path = self.output_dir / f"sensor_mesh_{stamp}.csv"
        self._output_file = self.output_path.open(
            "w", newline="", encoding="utf-8-sig"
        )
        self._writer = csv.writer(self._output_file)
        self._writer.writerow(("pc_time_iso",) + GATEWAY_FIELDS)
        self._output_file.flush()
        if self.dataset is not None:
            self.dataset.begin(self.output_path)

    def add_reading(self, record: dict[str, object]) -> bool:
        with self.lock:
            node_id = record.get("node_id")
            if not isinstance(node_id, int) or node_id not in self.node_configs:
                self.malformed += 1
                return False
            self._ensure_writer()
            assert self._writer is not None and self._output_file is not None
            self._writer.writerow(
                [record.get("pc_time_iso")]
                + [record.get(field) for field in GATEWAY_FIELDS]
            )
            self._output_file.flush()
            self.received += 1
            record["_record_id"] = self.received
            self.latest[node_id] = record
            self.readings.append(record)
            interval = record.get("report_interval_ms")
            if isinstance(interval, int) and interval in ALLOWED_REPORT_INTERVALS:
                self.node_configs[node_id]["active_interval_ms"] = interval
            return True

    def config_pending(self, node_id: int, mode: str, interval_ms: int,
                       request_id: int) -> None:
        with self.lock:
            self.node_configs[node_id].update({
                "mode": mode,
                "interval_ms": interval_ms,
                "status": "pending",
                "request_id": request_id,
                "updated_at": local_time_iso(),
            })

    def config_ack(self, ack: dict[str, int]) -> None:
        with self.lock:
            config = self.node_configs[ack["node_id"]]
            if config.get("request_id") != ack["request_id"]:
                return
            config.update({
                "mode": "fixed",
                "interval_ms": ack["interval_ms"],
                "active_interval_ms": ack["interval_ms"],
                "status": "applied" if ack["status"] == 0 else "rejected",
                "updated_at": local_time_iso(),
            })

    def add_sampling_status(self, record: dict[str, object]) -> None:
        # This is node telemetry, not a server decision. Keep it in a sidecar
        # log so the original 31-column measurement CSV remains compatible.
        with self.lock:
            self._ensure_writer()
            node_id = int(record["node_id"])
            sensor_id = int(record["sensor_id"])
            self.sampling_states.setdefault(node_id, {})[sensor_id] = record.copy()
            if self._sampling_writer is None:
                assert self.output_path is not None
                self.sampling_log_path = self.output_path.with_name(
                    self.output_path.stem + "_sampling.csv"
                )
                self._sampling_file = self.sampling_log_path.open(
                    "w", newline="", encoding="utf-8-sig"
                )
                self._sampling_writer = csv.DictWriter(
                    self._sampling_file, fieldnames=("pc_time_iso",) + SAMPLING_FIELDS
                )
                self._sampling_writer.writeheader()
            self._sampling_writer.writerow(record)
            self._sampling_file.flush()

    def update_risk(self, node_id: int, values: dict[str, object]) -> None:
        # Ground-station rule labels are observational; node learning owns sampling.
        with self.lock:
            if node_id in self.risk_states:
                self.risk_states[node_id].update(values)
                self.risk_states[node_id]["command_status"] = "monitor_only"

    def snapshot(self, limit: int) -> dict[str, object]:
        # Do not acquire the inspection lock while holding the prior provider's lock.
        inspection = self.inspection.snapshot() if self.inspection else None
        with self.lock:
            nodes = [self.latest[node_id].copy() for node_id in sorted(self.latest)]
            readings = list(self.readings)[-limit:]
            configs = [self.node_configs[node_id].copy() for node_id in range(1, 16)]
            occupancy = 0.0
            for config in configs:
                interval = int(config.get("active_interval_ms") or
                               config.get("interval_ms") or 1000)
                occupancy += COMPACT_PACKET_AIRTIME_MS / interval * 100.0
            return {
                "status": {
                    "started_at": self.started_at,
                    "connection_state": self.connection_state,
                    "connected": self.connected,
                    "serial_port": self.serial_port,
                    "last_error": self.last_error,
                    "last_serial_line": self.last_serial_line,
                    "received": self.received,
                    "malformed": self.malformed,
                    "sampling_log_file": str(self.sampling_log_path) if self.sampling_log_path else None,
                    "output_file": str(self.output_path.resolve()) if self.output_path else None,
                },
                "nodes": nodes,
                "readings": readings,
                "configs": configs,
                "risks": [r.copy() for r in self.risk_states.values()],
                "inspection": inspection,
                "sampling": [record.copy() for sensors in self.sampling_states.values()
                             for record in sensors.values()],
                "channel": {
                    "estimated_occupancy_pct": round(occupancy, 1),
                    "packet_airtime_ms": COMPACT_PACKET_AIRTIME_MS,
                    "note": "单跳数据包估算，不含Beacon、配置、学习状态包和Mesh中继",
                },
                "server_time": local_time_iso(),
            }

    def close(self) -> None:
        with self.lock:
            if self._sampling_file is not None:
                self._sampling_file.close()
                self._sampling_file = None
                self._sampling_writer = None
            if self._output_file is not None:
                self._output_file.close()
                self._output_file = None
                self._writer = None


class SerialCollector:
    def __init__(
        self,
        state: DashboardState,
        preferred_port: str | None,
        baud: int,
        risk_analyzer: RiskAnalyzer | None = None,
    ) -> None:
        self.state = state
        self.baud = baud
        self.risk_analyzer = risk_analyzer
        self._preferred_port = preferred_port
        self._paused = False
        self._generation = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._commands: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, daemon=True)

    @staticmethod
    def available_ports() -> list[dict[str, str | None]]:
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        return [
            {
                "device": port.device,
                "description": port.description,
                "manufacturer": port.manufacturer,
            }
            for port in sorted(list_ports.comports(), key=lambda item: item.device)
        ]

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._generation += 1
        self._thread.join(timeout=3)

    def connect(self, port: str | None) -> None:
        with self._lock:
            self._preferred_port = port or None
            self._paused = False
            self._generation += 1
        self.state.set_connection("正在连接指定串口" if port else "正在自动搜索串口")

    def disconnect(self) -> None:
        with self._lock:
            self._paused = True
            self._generation += 1
        self.state.set_connection("已手动断开")

    def send_report_config(self, node_id: int, mode: str, interval_ms: int,
                           request_id: int) -> None:
        mode_value = 1
        self._commands.put(
            f"CFG,{node_id},{mode_value},{interval_ms},{request_id}\n"
        )

    def send_inspection(self,node,request,mask,demand,seconds,deadline):
        # Expiring queue entries cannot replay stale visual requests after reconnect.
        self._commands.put((f"INSPECT,{node},{seconds},{mask},{demand},{request}\n",deadline,self._configuration()[2]))

    def _configuration(self) -> tuple[str | None, bool, int]:
        with self._lock:
            return self._preferred_port, self._paused, self._generation

    def _wait(self, seconds: float) -> None:
        self._stop.wait(seconds)

    def _run(self) -> None:
        try:
            import serial
        except ImportError:
            self.state.set_connection(
                "缺少 pyserial",
                error="请先运行：python -m pip install pyserial",
            )
            return

        while not self._stop.is_set():
            preferred, paused, generation = self._configuration()
            if paused:
                self._wait(0.5)
                continue
            ports = self.available_ports()
            candidates = [preferred] if preferred else [p["device"] for p in ports]
            if not candidates:
                self.state.set_connection("未发现可用串口")
                self._wait(2)
                continue

            found_gateway = False
            for device in candidates:
                if self._stop.is_set() or self._configuration()[2] != generation:
                    break
                try:
                    port_found = self._read_port(serial, str(device), generation)
                except Exception as exc:
                    logging.getLogger(__name__).exception("Serial collector failed on %s", device)
                    self.state.set_connection("采集异常，将自动重试", port=str(device),
                        error=f"{type(exc).__name__}: {exc}")
                    break
                if port_found:
                    found_gateway = True
                    break
            if not found_gateway:
                self._wait(1.5)

    def _read_port(self, serial_module, device: str, generation: int) -> bool:
        self.state.set_connection(f"正在检查 {device}", port=device)
        try:
            with serial_module.Serial(device, self.baud, timeout=0.5) as port:
                deadline = time.monotonic() + 7.0
                header_seen = False
                while not self._stop.is_set() and self._configuration()[2] == generation:
                    if not header_seen and time.monotonic() >= deadline:
                        self.state.set_connection(f"{device} 不是 gateway 或暂无输出")
                        return False
                    while not self._commands.empty():
                        command=self._commands.get_nowait()
                        if isinstance(command,tuple):
                            command,expires,issued_generation=command
                            if time.monotonic()>=expires or issued_generation!=generation or not header_seen:continue
                        port.write(command.encode("ascii"))
                        port.flush()
                    raw = port.readline()
                    if not raw:
                        continue
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    self.state.note_line(line)
                    external=parse_inspection_status(line)
                    if external is not None:
                        if self.state.inspection:self.state.inspection.acknowledge(external)
                        continue
                    ack = parse_config_ack(line)
                    if ack is not None:
                        self.state.config_ack(ack)
                        continue
                    sampling = parse_sampling_status(line)
                    if sampling is not None:
                        self.state.add_sampling_status(sampling)
                        continue
                    kind, record = parse_gateway_line(line)
                    if kind == "header" or "node=240" in line:
                        header_seen = True
                        self.state.set_connection(
                            f"已连接 {device}", connected=True, port=device
                        )
                    elif kind == "data" and record is not None:
                        if not header_seen:
                            header_seen = True
                            self.state.set_connection(
                                f"已连接 {device}", connected=True, port=device
                            )
                        accepted = self.state.add_reading(record)
                        if accepted and self.risk_analyzer is not None:
                            self.risk_analyzer.submit(record)
                    elif kind == "malformed" and header_seen:
                        self.state.note_malformed()
                return header_seen
        except (OSError, serial_module.SerialException) as exc:
            self.state.set_connection(
                f"无法打开 {device}", port=device, error=str(exc)
            )
            return False


class DemoCollector:
    def __init__(self, state: DashboardState,
                 risk_analyzer: RiskAnalyzer | None = None) -> None:
        self.state = state
        self.risk_analyzer = risk_analyzer
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def available_ports(self) -> list[dict[str, str | None]]:
        return []

    def connect(self, _port: str | None) -> None:
        self.state.set_connection("演示数据运行中", connected=True, port="DEMO")

    def disconnect(self) -> None:
        self.state.set_connection("演示已暂停")

    def send_inspection(self,*args):
        return  # No simulated acknowledgement presented as real execution.

    def send_report_config(self, node_id: int, mode: str, interval_ms: int,
                           request_id: int) -> None:
        self.state.config_ack({
            "node_id": node_id,
            "request_id": request_id,
            "mode": 1,
            "interval_ms": interval_ms,
            "status": 0,
        })

    def _run(self) -> None:
        self.state.set_connection("演示数据运行中", connected=True, port="DEMO")
        sequence = 0
        while not self._stop.wait(0.7):
            sequence += 1
            node_id = (sequence - 1) % 15 + 1
            node_kind = 1 if node_id <= 3 else 2 if node_id <= 6 else 4 if node_id <= 9 else 5 if node_id <= 12 else 6
            phase = sequence / 5
            values = [
                int(time.monotonic() * 1000) & 0xFFFFFFFF, node_id, node_kind, sequence & 0xFFFF,
                node_id if node_id % 3 else max(1, node_id - 1),
                -58 - node_id * 2, 8.5 - node_id / 4, node_id % 3,
                3 if node_kind == 1 else 5 if node_kind == 2 else 57 if node_kind == 4 else 25 if node_kind == 5 else 35,
                1000, int(time.monotonic() * 1000) & 0xFFFFFFFF,
                *(round(math.sin(phase + i) * 0.02, 6) for i in range(3)),
                *(round(1.5 + abs(math.sin(phase + i)) * 3, 3) for i in range(3)),
                *(round(4 + abs(math.cos(phase + i)) * 8, 3) for i in range(3)),
                *(round(12 + i * 2 + math.sin(phase), 3) for i in range(3)),
                round(25 + math.sin(phase), 2),
                round(3200 + math.sin(phase) * 180, 3) if node_kind in {1, 6} else 0,
                round(21 + math.sin(phase), 3) if node_kind in {4, 5} else round(math.sin(phase) * 3, 3),
                round(56 + math.cos(phase) * 4, 3) if node_kind in {4, 5} else round(math.cos(phase) * 2, 3),
                sequence % 2 if node_kind in {4, 6} else round(math.sin(phase) * 15, 3),
                round(21 + math.sin(phase), 2) if node_kind in {4, 5} else "",
                round(56 + math.cos(phase) * 4, 2) if node_kind in {4, 5} else "",
                sequence % 2 if node_kind in {4, 6} else "",
            ]
            line = ",".join(str(value) for value in values)
            kind, record = parse_gateway_line(line)
            if kind == "data" and record is not None:
                accepted = self.state.add_reading(record)
                if accepted and self.risk_analyzer is not None:
                    self.risk_analyzer.submit(record)


class DashboardHandler(BaseHTTPRequestHandler):
    server: "DashboardServer"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/inspection":
            self._send_json(self.server.state.inspection.snapshot() if self.server.state.inspection else {"enabled":False})
            return
        if parsed.path == "/api/dataset":
            query = parse_qs(parsed.query)
            try:
                dataset = self.server.state.dataset
                if dataset is None:
                    raise ValueError("数据集服务未启动")
                payload = dataset.snapshot(
                    node=int(query.get("node", ["0"])[0]),
                    window=int(query.get("window", ["0"])[0]),
                    metric=query.get("metric", ["risk_score"])[0],
                    population=query.get("population", ["unique"])[0])
                with self.server.state.lock:
                    payload["captured_records"] = self.server.state.received
                    payload["malformed_records"] = self.server.state.malformed
                self._send_json(payload)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if parsed.path == "/api/dataset/download":
            kind = parse_qs(parsed.query).get("file", ["labeled"])[0]
            dataset = self.server.state.dataset
            path = dataset.paths.get(kind) if dataset is not None and kind in {"raw", "labeled", "metadata"} else None
            if path is None or not path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            # Freeze the byte count so a live growing file cannot exceed Content-Length.
            lock = self.server.state.lock if kind == "raw" else dataset.lock
            with lock:
                if kind == "metadata":
                    body = path.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                file = path.open("rb")
                file.seek(0, 2)
                remaining = file.tell()
                file.seek(0)
            with file:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
                self.send_header("Content-Length", str(remaining))
                self.end_headers()
                try:
                    while remaining:
                        chunk = file.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            return
        if parsed.path == "/api/snapshot":
            try:
                limit = int(parse_qs(parsed.query).get("limit", ["80"])[0])
            except ValueError:
                limit = 80
            payload = self.server.state.snapshot(max(1, min(limit, 500)))
            payload["ports"] = self.server.collector.available_ports()
            self._send_json(payload)
            return

        static_files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/index.html": ("index.html", "text/html; charset=utf-8"),
            "/styles.css": ("styles.css", "text/css; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/dataset.js": ("dataset.js", "text/javascript; charset=utf-8"),
            "/dataset.css": ("dataset.css", "text/css; charset=utf-8"),
        }
        item = static_files.get(parsed.path)
        if item is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        filename, content_type = item
        path = self.server.static_dir / filename
        try:
            body = path.read_bytes()
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path not in {"/api/connect", "/api/disconnect", "/api/report-config", "/api/inspection/source", "/api/inspection/telemetry"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if parsed.path == "/api/disconnect":
            self.server.collector.disconnect()
            self._send_json({"ok": True})
            return

        try:
            length = min(int(self.headers.get("Content-Length", "0")), 4096)
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            self._send_json({"ok": False, "error": "请求格式错误"}, HTTPStatus.BAD_REQUEST)
            return
        if not isinstance(body,dict):
            self._send_json({"error":"请求必须为对象"},HTTPStatus.BAD_REQUEST);return
        if parsed.path == "/api/inspection/telemetry":
            if self.server.state.inspection is None:
                self._send_json({"error":"联动服务未启动"},HTTPStatus.SERVICE_UNAVAILABLE);return
            self._send_json(self.server.state.inspection.ingest(body));return
        if parsed.path == "/api/inspection/source":
            try:
                if self.server.state.inspection is None:raise ValueError("联动服务未启动")
                if isinstance(self.server.collector,DemoCollector) and body.get('enabled') is True:
                    raise ValueError("演示数据模式不能启用硬件联动")
                result=self.server.state.inspection.configure(uav_url=body.get('uav_url'),enabled=body.get('enabled'))
                self._send_json(result)
            except (ValueError,OSError,KeyError) as exc:
                self._send_json({"error":str(exc)},HTTPStatus.BAD_REQUEST)
            return
        if parsed.path == "/api/report-config":
            try:
                node_id = int(body.get("node_id"))
                mode = str(body.get("mode", "fixed"))
                interval_ms = int(body.get("interval_ms", 1000))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": "配置参数无效"}, HTTPStatus.BAD_REQUEST)
                return
            if (not 1 <= node_id <= 15 or mode != "fixed" or
                    interval_ms not in ALLOWED_REPORT_INTERVALS):
                self._send_json({"ok": False, "error": "仅支持节点1–15及0.5/1/3秒档位"}, HTTPStatus.BAD_REQUEST)
                return
            request_id = int(time.time_ns() // 1_000_000) & 0xFFFF
            self.server.state.config_pending(node_id, mode, interval_ms, request_id)
            self.server.collector.send_report_config(
                node_id, mode, interval_ms, request_id
            )
            self._send_json({"ok": True, "request_id": request_id})
            return

        port = body.get("port")
        available = {item["device"] for item in self.server.collector.available_ports()}
        if port and port not in available:
            self._send_json({"ok": False, "error": "所选串口当前不可用"}, HTTPStatus.BAD_REQUEST)
            return
        self.server.collector.connect(port)
        self._send_json({"ok": True})

    def _send_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *_args: object) -> None:
        return


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, state, collector, static_dir, legacy_static_dir=None) -> None:
        super().__init__(address, DashboardHandler)
        self.state = state
        self.collector = collector
        self.risk_analyzer = static_dir if legacy_static_dir is not None else None
        self.static_dir = legacy_static_dir if legacy_static_dir is not None else static_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="E290 gateway 本地实时数据看板")
    parser.add_argument("--serial-port", help="指定串口，如 COM7；不填则自动发现")
    parser.add_argument("--baud", type=int, default=115200, help="串口波特率")
    parser.add_argument("--output-dir", type=pathlib.Path, default=pathlib.Path("data"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--http-port", type=int, default=8765)
    parser.add_argument(
        "--risk-config", type=pathlib.Path,
        default=pathlib.Path(__file__).with_name("risk_config.json"),
        help="风险分析参数JSON文件",
    )
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器")
    parser.add_argument("--demo", action="store_true", help="使用模拟数据预览界面")
    parser.add_argument("--uav-url",default="http://100.78.101.166:8090",help="无人机位姿/病害桥接地址")
    parser.add_argument("--node-map",type=pathlib.Path,help="固定节点坐标 JSON（nodes 数组，和无人机同坐标系）")
    parser.add_argument("--no-visual-control",action="store_true",help="停用视觉病害加强监测联动")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    state = DashboardState(args.output_dir)
    risk_analyzer = RiskAnalyzer(args.risk_config, state.update_risk,
        record_callback=lambda record, label: state.dataset.add(record, label))
    state.dataset = DatasetSession(risk_analyzer.config, GATEWAY_FIELDS, demo=args.demo)
    collector = DemoCollector(state, risk_analyzer) if args.demo else SerialCollector(
        state, args.serial_port, args.baud, risk_analyzer
    )
    # Rule labels still have no gear sender. Visual evidence uses a separate bounded
    # bidirectional lease (bounded likelihood + discrete polling policy for Boost/Relax).
    def _prior_risk_for_node(nid: int) -> float | None:
        with state.lock:
            entry = state.risk_states.get(nid) or {}
            if not entry.get("updated_at") or time.time() - entry["updated_at"] > 15 or not entry.get("enabled"):
                return None
            return max(float(entry.get("dst_belief", 0)), float(entry.get("score", 0)) / 100)

    state.inspection=InspectionCoordinator(collector.send_inspection,
        lambda:state.connected and state.serial_port!='DEMO',uav_url=args.uav_url,
        node_map=args.node_map,enabled=not (args.demo or args.no_visual_control),
        risk_provider=_prior_risk_for_node,adaptive_policy=True)
    static_dir = pathlib.Path(__file__).with_name("gateway_dashboard")
    if not (static_dir / "index.html").is_file():
        raise SystemExit(f"前端文件不存在：{static_dir}")
    server = DashboardServer((args.host, args.http_port), state, collector,
                             risk_analyzer, static_dir)
    state.inspection.start()
    risk_analyzer.start()
    collector.start()
    url = f"http://{args.host}:{args.http_port}"
    print(f"Gateway dashboard: {url}")
    print(f"CSV output directory: {args.output_dir.resolve()}")
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        state.inspection.stop()
        collector.stop()
        risk_analyzer.stop()
        state.close()
        state.dataset.close()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
