#!/usr/bin/env python3
"""Quick hardware & USB-serial check for Heltec E290 UAV sniffer on Jetson NX."""
import argparse
import pathlib
import sys
import time

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from uav_lora_node import auto_detect_ports, resolve_port  # noqa: E402
from risk_core import parse_sniffer_line  # noqa: E402

try:
    import serial
except ImportError as exc:
    raise SystemExit("Missing pyserial. Run: sudo apt-get install -y python3-serial") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify E290 UAV sniffer USB link & LoRa radio")
    parser.add_argument("--port", default="auto", help="Serial port or 'auto'")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--listen-sec", type=float, default=5.0, help="Seconds to listen for packets")
    args = parser.parse_args()

    print("Detected candidate ports:", auto_detect_ports())
    port = resolve_port(args.port)
    if not port:
        print(f"[FAIL] No serial port found (requested={args.port}). Plug in E290 USB-C cable.")
        return 1

    print(f"Opening {port} @ {args.baud}...")
    got_pong = False
    got_status = False
    radio_ok = False
    data_count = 0

    with serial.Serial(port, args.baud, timeout=0.5) as ser:
        time.sleep(0.3)
        ser.reset_input_buffer()
        ser.write(b"PING\nSTATUS\n")
        ser.flush()

        deadline = time.monotonic() + max(2.0, args.listen_sec)
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace").strip()
            kind, payload = parse_sniffer_line(line)
            if kind == "pong" and payload is not None:
                got_pong = True
                if payload.get("radio") == "OK":
                    radio_ok = True
                print("[OK] PONG:", payload)
            elif kind == "status" and payload is not None:
                got_status = True
                if payload.get("radio") == "OK":
                    radio_ok = True
                print("[OK] STATUS:", payload)
            elif kind == "data" and payload is not None:
                data_count += 1
                print(
                    f"[RX] node={payload['node_id']} kind={payload['node_kind_name']} "
                    f"seq={payload['sequence']} rssi={payload['rssi_dbm']}dBm "
                    f"hops={payload['hops']}"
                )
            elif line:
                print("[RAW]", line)

    print("\n=== Hardware Check Summary ===")
    print(f"Port        : {port}")
    print(f"PING reply  : {'PASS' if got_pong else 'FAIL'}")
    print(f"STATUS reply: {'PASS' if got_status else 'FAIL'}")
    print(f"LoRa Radio  : {'OK' if radio_ok else 'ERROR/UNKNOWN'}")
    print(f"LoRa Data RX: {data_count} packets during {args.listen_sec:.1f}s listen window")

    if got_pong and got_status and radio_ok:
        print("RESULT: PASS (E290 USB serial + SX1262 LoRa radio ready)")
        return 0
    print("RESULT: FAIL (Check USB data cable, antenna, and firmware)")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
