#!/usr/bin/env python3
"""UAV onboard LoRa receiver & cave risk-point alert bridge.

Connects to the Heltec Vision Master E290-HF passive UAV sniffer (Node ID 17)
over USB serial, parses V4 31-column sensor CSV frames and gateway RISKGEAR_RX
events, deduplicates multi-hop copies, runs onboard risk analysis, and publishes:

ROS1 Noetic topics (default when ROS is available):
  - /esp_nodes/data              (esp_nodes/SensorNodeData)
  - /cave_lora/risk_alert        (cave_lora_uav/RiskAlert)
  - /cave_lora/risk_alert_json   (std_msgs/String)
  - /cave_lora/target_point_id   (std_msgs/UInt8)         # 1..15, or 0 if normal
  - /cave_lora/active_risk_points(std_msgs/UInt8MultiArray)
  - /cave_lora/node_status_json  (std_msgs/String)

Can also run without ROS (--standalone) for direct console + JSONL/CSV logging.
"""
import argparse
import csv
import glob
import json
import os
import pathlib
import signal
import sys
import time
from typing import Any, Dict, List, Optional

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
PKG_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from risk_core import (  # noqa: E402
    GATEWAY_FIELDS,
    PacketDeduplicator,
    UavRiskEngine,
    local_time_iso,
    parse_sniffer_line,
)

try:
    import serial
except ImportError as exc:
    raise SystemExit(
        "Missing pyserial. Install with: sudo apt-get install -y python3-serial"
    ) from exc


def auto_detect_ports() -> List[str]:
    """Return candidate USB serial ports in priority order."""
    candidates: List[str] = []
    for fixed in ("/dev/lora_uav",):
        if os.path.exists(fixed):
            candidates.append(fixed)
    for pattern in ("/dev/ttyACM*", "/dev/ttyUSB*"):
        for path in sorted(glob.glob(pattern)):
            if path not in candidates:
                candidates.append(path)
    return candidates


def resolve_port(requested: str) -> Optional[str]:
    if requested and requested != "auto":
        return requested if os.path.exists(requested) else None
    ports = auto_detect_ports()
    return ports[0] if ports else None


class SessionLogger:
    """Append deduplicated telemetry CSV and JSONL risk alerts to disk."""

    def __init__(self, log_dir: pathlib.Path, enabled: bool = True) -> None:
        self.enabled = enabled
        self.log_dir = log_dir
        self._csv_file = None
        self._csv_writer = None
        self._alert_file = None
        self.csv_path: Optional[pathlib.Path] = None
        self.alert_path: Optional[pathlib.Path] = None
        if enabled:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            self.csv_path = self.log_dir / f"uav_lora_telemetry_{stamp}.csv"
            self.alert_path = self.log_dir / f"uav_lora_alerts_{stamp}.jsonl"
            self._csv_file = self.csv_path.open("w", newline="", encoding="utf-8")
            self._csv_writer = csv.writer(self._csv_file)
            self._csv_writer.writerow(["rx_time_iso"] + list(GATEWAY_FIELDS))
            self._csv_file.flush()
            self._alert_file = self.alert_path.open("w", encoding="utf-8")

    def write_record(self, record: Dict[str, Any]) -> None:
        if not self.enabled or self._csv_writer is None or self._csv_file is None:
            return
        self._csv_writer.writerow(
            [record.get("rx_time_iso")] + [record.get(f) for f in GATEWAY_FIELDS]
        )
        self._csv_file.flush()

    def write_alert(self, alert: Dict[str, Any]) -> None:
        if not self.enabled or self._alert_file is None:
            return
        self._alert_file.write(json.dumps(alert, ensure_ascii=False) + "\n")
        self._alert_file.flush()

    def close(self) -> None:
        if self._csv_file is not None:
            self._csv_file.close()
            self._csv_file = None
        if self._alert_file is not None:
            self._alert_file.close()
            self._alert_file = None


class RosBridge:
    """Optional ROS1 Noetic publisher layer."""

    def __init__(self) -> None:
        import rospy
        from std_msgs.msg import String, UInt8, UInt8MultiArray
        from esp_nodes.msg import SensorNodeData
        from cave_lora_uav.msg import RiskAlert

        self.rospy = rospy
        self.String = String
        self.UInt8 = UInt8
        self.UInt8MultiArray = UInt8MultiArray
        self.SensorNodeData = SensorNodeData
        self.RiskAlert = RiskAlert

        self.pub_data = rospy.Publisher("/esp_nodes/data", SensorNodeData, queue_size=50)
        self.pub_alert = rospy.Publisher("/cave_lora/risk_alert", RiskAlert, queue_size=30)
        self.pub_alert_json = rospy.Publisher("/cave_lora/risk_alert_json", String, queue_size=30)
        self.pub_target = rospy.Publisher("/cave_lora/target_point_id", UInt8, queue_size=10, latch=True)
        self.pub_active = rospy.Publisher("/cave_lora/active_risk_points", UInt8MultiArray, queue_size=10, latch=True)
        self.pub_status = rospy.Publisher("/cave_lora/node_status_json", String, queue_size=10, latch=True)
        self.pub_risk_map = rospy.Publisher("/cave_lora/risk_map_json", String, queue_size=10, latch=True)

    def is_shutdown(self) -> bool:
        return bool(self.rospy.is_shutdown())

    def loginfo(self, msg: str) -> None:
        self.rospy.loginfo(msg)

    def logwarn(self, msg: str) -> None:
        self.rospy.logwarn(msg)

    def publish_sensor_data(self, rec: Dict[str, Any]) -> None:
        msg = self.SensorNodeData()
        msg.header.stamp = self.rospy.Time.now()
        msg.header.frame_id = f"node_{int(rec['node_id'])}"
        msg.node_id = int(rec["node_id"])
        msg.node_kind = int(rec["node_kind"])
        msg.sequence = int(rec["sequence"])
        msg.via_node = int(rec["via_node"])
        msg.rssi_dbm = float(rec.get("rssi_dbm") or 0.0)
        msg.snr_db = float(rec.get("snr_db") or 0.0)
        msg.hops = int(rec["hops"])
        msg.valid_mask = int(rec["valid_mask"])
        msg.report_interval_ms = int(rec["report_interval_ms"])
        msg.sample_uptime_ms = int(rec["sample_uptime_ms"])
        msg.acceleration_g = [float(rec.get(f"acc_{a}_g") or 0.0) for a in "xyz"]
        msg.velocity_mm_s = [float(rec.get(f"vel_{a}_mm_s") or 0.0) for a in "xyz"]
        msg.displacement_um = [float(rec.get(f"disp_{a}_um") or 0.0) for a in "xyz"]
        msg.frequency_hz = [float(rec.get(f"freq_{a}_hz") or 0.0) for a in "xyz"]
        msg.sensor_temp_c = float(rec.get("sensor_temp_c") or 0.0)
        msg.distance_mm = float(rec.get("distance_mm") or 0.0)
        msg.roll_deg = float(rec.get("roll_deg") or 0.0)
        msg.pitch_deg = float(rec.get("pitch_deg") or 0.0)
        msg.yaw_deg = float(rec.get("yaw_deg") or 0.0)
        msg.ambient_temp_c = float(rec.get("ambient_temp_c") or 0.0)
        msg.relative_humidity_pct = float(rec.get("relative_humidity_pct") or 0.0)
        msg.leak_raw = float(rec.get("leak_raw") or 0.0)
        self.pub_data.publish(msg)

    def publish_alert(self, alert: Dict[str, Any]) -> None:
        msg = self.RiskAlert()
        msg.header.stamp = self.rospy.Time.now()
        msg.header.frame_id = str(alert["point_name"])
        msg.node_id = int(alert["node_id"])
        msg.point_name = str(alert["point_name"])
        msg.node_kind = int(alert["node_kind"])
        msg.node_kind_name = str(alert["node_kind_name"])
        msg.risk_level = str(alert["risk_level"])
        msg.risk_level_code = int(alert["risk_level_code"])
        msg.risk_score = float(alert["risk_score"])
        msg.reasons = [str(r) for r in alert["reasons"]]
        msg.sequence = int(alert["sequence"])
        msg.hops = int(alert["hops"])
        msg.rssi_dbm = float(alert["rssi_dbm"])
        msg.snr_db = float(alert["snr_db"])
        msg.source = str(alert["source"])
        msg.detail_json = json.dumps(alert, ensure_ascii=False)
        self.pub_alert.publish(msg)
        self.pub_alert_json.publish(self.String(data=msg.detail_json))

    def publish_targets(self, active_points: List[int]) -> None:
        target_id = active_points[0] if active_points else 0
        self.pub_target.publish(self.UInt8(data=target_id))
        arr = self.UInt8MultiArray()
        arr.data = [int(p) for p in active_points]
        self.pub_active.publish(arr)

    def publish_status(self, snapshot: Dict[str, Any]) -> None:
        self.pub_status.publish(
            self.String(data=json.dumps(snapshot, ensure_ascii=False))
        )
        self.pub_risk_map.publish(
            self.String(data=json.dumps(snapshot.get("risk_map", {}), ensure_ascii=False))
        )


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="UAV onboard LoRa risk/point receiver for 15-node cave mesh"
    )
    parser.add_argument(
        "--port", default="auto",
        help="Serial port (default: auto -> /dev/lora_uav, /dev/ttyACM*, /dev/ttyUSB*)"
    )
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument(
        "--risk-config",
        type=pathlib.Path,
        default=PKG_DIR / "config" / "risk_config.json",
    )
    parser.add_argument(
        "--point-map",
        type=pathlib.Path,
        default=PKG_DIR / "config" / "point_map.json",
    )
    parser.add_argument(
        "--log-dir",
        type=pathlib.Path,
        default=pathlib.Path.home() / "cave_lora_logs",
    )
    parser.add_argument("--no-log", action="store_true", help="Disable file logging")
    parser.add_argument("--alert-repeat-sec", type=float, default=2.0)
    parser.add_argument("--node-timeout-sec", type=float, default=30.0)
    parser.add_argument(
        "--platform",
        choices=("uav", "ugv"),
        default="uav",
        help="Vehicle role (uav=E290 N17, ugv=E290 N16)",
    )
    parser.add_argument(
        "--assigned-nodes",
        default="",
        help="Optional comma-separated node IDs assigned to this platform (e.g. '11,12,14' for UAV or '6,7,8,9' for UGV)",
    )
    parser.add_argument(
        "--standalone",
        action="store_true",
        help="Run without ROS1 (console + log files only)",
    )
    args, _unknown = parser.parse_known_args(argv)
    return args


def run() -> int:
    args = parse_args(sys.argv[1:])

    ros: Optional[RosBridge] = None
    if not args.standalone:
        try:
            import rospy

            rospy.init_node("cave_lora_uav_node", anonymous=False)
            args.port = str(rospy.get_param("~port", args.port))
            args.baud = int(rospy.get_param("~baud", args.baud))
            args.risk_config = pathlib.Path(
                str(rospy.get_param("~risk_config", str(args.risk_config)))
            )
            args.point_map = pathlib.Path(
                str(rospy.get_param("~point_map", str(args.point_map)))
            )
            args.log_dir = pathlib.Path(
                str(rospy.get_param("~log_dir", str(args.log_dir)))
            )
            args.alert_repeat_sec = float(
                rospy.get_param("~alert_repeat_sec", args.alert_repeat_sec)
            )
            args.node_timeout_sec = float(
                rospy.get_param("~node_timeout_sec", args.node_timeout_sec)
            )
            args.platform = str(rospy.get_param("~platform", args.platform))
            args.assigned_nodes = str(rospy.get_param("~assigned_nodes", args.assigned_nodes))
            enable_log = bool(rospy.get_param("~enable_log", not args.no_log))
            args.no_log = not enable_log
            ros = RosBridge()
        except Exception as exc:
            print(
                f"[WARN] ROS1 unavailable ({exc}); falling back to standalone mode.",
                file=sys.stderr,
                flush=True,
            )
            ros = None

    stop_flag = {"stop": False}

    def _handle_sig(_signum: int, _frame: Any) -> None:
        stop_flag["stop"] = True

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    def should_stop() -> bool:
        return stop_flag["stop"] or (ros is not None and ros.is_shutdown())

    def log_info(text: str) -> None:
        if ros is not None:
            ros.loginfo(text)
        else:
            print(f"[{local_time_iso()}] [INFO] {text}", flush=True)

    def log_warn(text: str) -> None:
        if ros is not None:
            ros.logwarn(text)
        else:
            print(f"[{local_time_iso()}] [WARN] {text}", flush=True)

    assigned_list = [int(x.strip()) for x in str(args.assigned_nodes).split(",") if x.strip()] if args.assigned_nodes else None
    engine = UavRiskEngine.from_files(
        args.risk_config,
        args.point_map,
        alert_repeat_sec=args.alert_repeat_sec,
        node_timeout_sec=args.node_timeout_sec,
        platform=args.platform,
        assigned_nodes=assigned_list,
    )
    dedup = PacketDeduplicator()
    logger = SessionLogger(args.log_dir, enabled=not args.no_log)

    serial_state: Dict[str, Any] = {
        "connected": False,
        "port": None,
        "radio": "UNKNOWN",
        "rx_packets": 0,
        "dup_packets": 0,
        "malformed": 0,
        "last_error": None,
    }
    last_status_pub = 0.0
    last_targets: Optional[List[int]] = None

    def maybe_publish_status(force: bool = False) -> None:
        nonlocal last_status_pub, last_targets
        now = time.monotonic()
        active_pts = engine.active_risk_points(now)
        if ros is not None and (force or active_pts != last_targets):
            ros.publish_targets(active_pts)
            last_targets = list(active_pts)
        if force or (now - last_status_pub >= 1.0):
            last_status_pub = now
            snap = engine.full_status_snapshot(serial_state, now)
            if ros is not None:
                ros.publish_status(snap)

    log_info(
        f"UAV LoRa receiver starting (mode={'ROS1' if ros else 'standalone'}, "
        f"port={args.port}, baud={args.baud}, risk_config={args.risk_config})"
    )
    if logger.enabled:
        log_info(f"Logging telemetry -> {logger.csv_path}, alerts -> {logger.alert_path}")

    maybe_publish_status(force=True)

    try:
        while not should_stop():
            port_path = resolve_port(args.port)
            if port_path is None:
                if serial_state["connected"] or serial_state["last_error"] != "waiting_port":
                    serial_state["connected"] = False
                    serial_state["port"] = None
                    serial_state["last_error"] = "waiting_port"
                    log_warn(
                        f"Serial port '{args.port}' not found; waiting for E290 USB connection..."
                    )
                maybe_publish_status()
                time.sleep(1.5)
                continue

            try:
                with serial.Serial(port_path, args.baud, timeout=0.5) as ser:
                    serial_state["connected"] = True
                    serial_state["port"] = port_path
                    serial_state["last_error"] = None
                    log_info(f"Connected to E290 serial port: {port_path} @ {args.baud}")
                    try:
                        ser.write(b"STATUS\n")
                        ser.flush()
                    except Exception:
                        pass

                    while not should_stop():
                        raw = ser.readline()
                        if raw:
                            line = raw.decode("utf-8", errors="replace").strip()
                            kind, payload = parse_sniffer_line(line)

                            if kind == "data" and payload is not None:
                                if dedup.is_duplicate(payload):
                                    serial_state["dup_packets"] += 1
                                else:
                                    serial_state["rx_packets"] += 1
                                    logger.write_record(payload)
                                    if ros is not None:
                                        ros.publish_sensor_data(payload)
                                    _summary, alert = engine.process_record(payload)
                                    if alert is not None:
                                        logger.write_alert(alert)
                                        if ros is not None:
                                            ros.publish_alert(alert)
                                        reasons_str = "; ".join(alert["reasons"]) or "恢复正常"
                                        log_warn(
                                            f"[RISK {alert['risk_level'].upper()}] "
                                            f"point={alert['point_name']}(node={alert['node_id']}) "
                                            f"score={alert['risk_score']:.1f} "
                                            f"reasons=[{reasons_str}] "
                                            f"rssi={alert['rssi_dbm']:.1f}dBm hops={alert['hops']}"
                                        )
                                        maybe_publish_status(force=True)

                            elif kind == "risk_gear" and payload is not None:
                                alert = engine.process_gateway_gear(payload)
                                if alert is not None:
                                    logger.write_alert(alert)
                                    if ros is not None:
                                        ros.publish_alert(alert)
                                    log_warn(
                                        f"[GATEWAY RISK {alert['risk_level'].upper()}] "
                                        f"point={alert['point_name']}(node={alert['node_id']}) "
                                        f"reasons={alert['reasons']}"
                                    )
                                    maybe_publish_status(force=True)

                            elif kind in ("status", "pong") and payload is not None:
                                radio_st = payload.get("radio", "UNKNOWN")
                                serial_state["radio"] = radio_st
                                serial_state["board_status"] = payload
                                log_info(f"E290 {kind.upper()}: {payload}")
                                if radio_st != "OK":
                                    log_warn(
                                        f"E290 radio reported error ({payload})! Check antenna and LoRa chip."
                                    )

                            elif kind == "info" and payload is not None:
                                text = payload.get("text", "")
                                if "radio=OK" in text:
                                    serial_state["radio"] = "OK"
                                elif "radio=ERROR" in text:
                                    serial_state["radio"] = "ERROR"
                                log_info(f"E290: {text}")

                            elif kind == "malformed":
                                serial_state["malformed"] += 1

                        maybe_publish_status()

            except serial.SerialException as exc:
                serial_state["connected"] = False
                serial_state["last_error"] = str(exc)
                log_warn(f"Serial error on {port_path}: {exc}; retrying in 2s...")
                maybe_publish_status(force=True)
                time.sleep(2.0)
    finally:
        logger.close()
        log_info("UAV LoRa receiver stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
