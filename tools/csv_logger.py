#!/usr/bin/env python3
"""Read gateway or sniffer CSV from USB serial and add a PC timestamp.

Examples:
  python csv_logger.py --port COM7
  python csv_logger.py --port /dev/ttyACM0 --output data.csv
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import pathlib
import sys
import time

try:
    import serial
except ImportError as exc:
    raise SystemExit("Missing dependency. Run: python -m pip install pyserial") from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Heltec E290 LoRa mesh CSV logger")
    parser.add_argument("--port", required=True, help="Serial port, e.g. COM7 or /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--output", type=pathlib.Path, default=None)
    return parser.parse_args()


def default_path() -> pathlib.Path:
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return pathlib.Path(f"sensor_mesh_{stamp}.csv")


# Current 31-column schema shared by gateway and sniffer. Keeping a local copy
# lets logging start after the board's one-shot boot header has already passed.
DEFAULT_HEADER = (
    "mcu_rx_ms,node_id,node_kind,sequence,via_node,rssi_dbm,snr_db,hops,valid_mask,"
    "report_interval_ms,sample_uptime_ms,"
    "acc_x_g,acc_y_g,acc_z_g,vel_x_mm_s,vel_y_mm_s,vel_z_mm_s,"
    "disp_x_um,disp_y_um,disp_z_um,freq_x_hz,freq_y_hz,freq_z_hz,"
    "sensor_temp_c,distance_mm,roll_deg,pitch_deg,yaw_deg,"
    "ambient_temp_c,relative_humidity_pct,leak_raw"
).split(",")


def main() -> int:
    args = parse_args()
    output = args.output or default_path()
    header = list(DEFAULT_HEADER)

    with serial.Serial(args.port, args.baud, timeout=1) as port, output.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.writer(file)
        writer.writerow(["pc_time_iso"] + header)
        file.flush()
        print(f"Logging {args.port} -> {output.resolve()}")
        while True:
            try:
                raw = port.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if line.startswith("mcu_rx_ms,"):
                    device_header = next(csv.reader([line]))
                    if device_header != header:
                        print(f"[warn] device header differs from current schema: {line}",
                              file=sys.stderr)
                    continue
                row = next(csv.reader([line]))
                if len(row) != len(header):
                    if len(row) < 10:
                        print(f"[status] {line}")
                    else:
                        print(f"[skip malformed] {line}", file=sys.stderr)
                    continue
                now = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
                writer.writerow([now] + row)
                file.flush()
                print(line)
            except KeyboardInterrupt:
                print("\nStopped.")
                return 0
            except serial.SerialException as exc:
                print(f"Serial error: {exc}; retrying in 2 s", file=sys.stderr)
                time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
