#!/usr/bin/env python3
"""Offline virtual-serial (PTY) simulator and self-test for cave_lora_uav.

Usage on Jetson NX (no physical E290 or sensor nodes required):
  1) Quick automated standalone self-test:
     python3 simulate_serial_test.py --self-test

  2) Drive a live ROS1 node via virtual serial port:
     Terminal 1: python3 simulate_serial_test.py --interactive
                 (prints virtual port path, e.g. /dev/pts/3)
     Terminal 2: roslaunch cave_lora_uav uav_lora.launch port:=/dev/pts/3
     Terminal 3: rostopic echo /cave_lora/risk_alert_json
                 rostopic echo /cave_lora/target_point_id
"""
import argparse
import os
import pathlib
import pty
import select
import subprocess
import sys
import termios
import time
from typing import List, Optional

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent


def make_csv_row(
    mcu_rx_ms: int,
    node_id: int,
    node_kind: int,
    seq: int,
    via_node: int,
    rssi: float = -65.0,
    snr: float = 9.5,
    hops: int = 0,
    valid_mask: int = 0x03,
    report_interval_ms: int = 1000,
    sample_uptime_ms: int = 10000,
    acc: tuple = (0.01, 0.01, 0.02),
    vel: tuple = (1.2, 1.0, 0.8),
    disp: tuple = (10.0, 12.0, 8.0),
    freq: tuple = (12.0, 10.0, 9.0),
    sensor_temp: float = 24.5,
    distance_mm: float = 1550.0,
    roll_deg: float = 0.0,
    pitch_deg: float = 0.0,
    yaw_deg: float = 0.0,
    ambient_temp: Optional[float] = None,
    humidity: Optional[float] = None,
    leak_raw: Optional[int] = None,
) -> str:
    env_t = "" if ambient_temp is None else f"{ambient_temp:.2f}"
    env_h = "" if humidity is None else f"{humidity:.2f}"
    leak = "" if leak_raw is None else f"{int(leak_raw)}"
    return (
        f"{mcu_rx_ms},{node_id},{node_kind},{seq},{via_node},{rssi:.1f},{snr:.1f},"
        f"{hops},{valid_mask},{report_interval_ms},{sample_uptime_ms},"
        f"{acc[0]:.6f},{acc[1]:.6f},{acc[2]:.6f},"
        f"{vel[0]:.3f},{vel[1]:.3f},{vel[2]:.3f},"
        f"{disp[0]:.3f},{disp[1]:.3f},{disp[2]:.3f},"
        f"{freq[0]:.3f},{freq[1]:.3f},{freq[2]:.3f},"
        f"{sensor_temp:.2f},{distance_mm:.3f},{roll_deg:.3f},{pitch_deg:.3f},{yaw_deg:.3f},"
        f"{env_t},{env_h},{leak}\n"
    )


def build_test_scenario() -> List[str]:
    """Generate realistic multi-node cave scenario with duplicates & anomalies."""
    lines: List[str] = [
        "E290 HF mesh role start; node=17 freq=923.000 radio=OK (OK) protocol=V4 vibration=v2026\n",
        "mcu_rx_ms,node_id,node_kind,sequence,via_node,rssi_dbm,snr_db,hops,valid_mask,report_interval_ms,sample_uptime_ms,"
        "acc_x_g,acc_y_g,acc_z_g,vel_x_mm_s,vel_y_mm_s,vel_z_mm_s,"
        "disp_x_um,disp_y_um,disp_z_um,freq_x_hz,freq_y_hz,freq_z_hz,"
        "sensor_temp_c,distance_mm,roll_deg,pitch_deg,yaw_deg,"
        "ambient_temp_c,relative_humidity_pct,leak_raw\n",
    ]
    t = 1000
    # 1. Normal baseline for Node 3 (distance), Node 4 (inclinometer x5 baseline), Node 7 (env + water leak)
    for seq in range(1, 6):
        lines.append(make_csv_row(t, 3, 1, seq, 3, valid_mask=0x03, sample_uptime_ms=t, distance_mm=1550.0))
        # Inject a relayed duplicate of Node 3 (same seq & uptime, via_node=2, hops=1) to verify deduplication!
        lines.append(make_csv_row(t + 15, 3, 1, seq, 2, hops=1, valid_mask=0x03, sample_uptime_ms=t, distance_mm=1550.0))
        lines.append(make_csv_row(t + 30, 4, 2, seq, 4, valid_mask=0x05, sample_uptime_ms=t, roll_deg=1.0, pitch_deg=-0.5, yaw_deg=10.0))
        lines.append(
            make_csv_row(
                t + 60, 7, 4, seq, 7, valid_mask=0x39, sample_uptime_ms=t,
                roll_deg=22.0, pitch_deg=50.0, yaw_deg=0.0,
                ambient_temp=22.0, humidity=50.0, leak_raw=0,
            )
        )
        t += 1000

    # 2. High-risk distance anomaly on Point 3 (1760mm -> +160mm outside 1500..1600mm -> score=100)
    lines.append(make_csv_row(t, 3, 1, 6, 3, valid_mask=0x03, sample_uptime_ms=t, distance_mm=1760.0))
    t += 1000

    # 3. High-risk water leak anomaly on Point 7 (leak_raw changes 0 -> 1 -> score=100)
    lines.append(
        make_csv_row(
            t, 7, 4, 6, 7, valid_mask=0x39, sample_uptime_ms=t,
            roll_deg=22.1, pitch_deg=51.0, yaw_deg=1.0,
            ambient_temp=22.1, humidity=51.0, leak_raw=1,
        )
    )
    t += 1000

    # 4. High-risk inclination shift on Point 4 (roll changes from 1.0 -> 3.8 deg -> score=100)
    lines.append(make_csv_row(t, 4, 2, 6, 4, valid_mask=0x05, sample_uptime_ms=t, roll_deg=3.8, pitch_deg=-0.5, yaw_deg=10.0))
    t += 1000

    # 5. Gateway RISKGEAR_RX high-risk escalation on Point 12
    lines.append(f"RISKGEAR_RX,{t},12,500,42,240,-72.0,8.0,1\n")
    t += 1000

    # 6. High-risk vibration velocity on Point 1 (vel_x = 80 mm/s)
    lines.append(make_csv_row(t, 1, 1, 1, 1, valid_mask=0x03, sample_uptime_ms=t, vel=(80.0, 2.0, 1.0), distance_mm=1550.0))

    return lines


def _configure_raw_pty(fd: int) -> None:
    attrs = termios.tcgetattr(fd)
    attrs[3] &= ~(termios.ECHO | termios.ICANON)
    termios.tcsetattr(fd, termios.TCSANOW, attrs)


def _handle_incoming_cmds(master_fd: int) -> None:
    while True:
        r, _, _ = select.select([master_fd], [], [], 0.0)
        if not r:
            break
        data = os.read(master_fd, 256).decode("utf-8", errors="replace")
        for cmd in data.splitlines():
            cmd = cmd.strip()
            if cmd == "PING":
                os.write(master_fd, b"PONG,node=17,radio=OK,freq=923.000,pkts=0,heard=0\n")
            elif cmd == "STATUS":
                os.write(
                    master_fd,
                    b"STATUS,node=17,role=uav_sniffer,radio=OK,err=OK,freq=923.000,bw=500,sf=7,protocol=V4,pkts=0,gear_pkts=0,heard=0,last_node=0,last_seq=0,uptime_ms=1000\n",
                )


def run_self_test() -> int:
    master_fd, slave_fd = pty.openpty()
    _configure_raw_pty(slave_fd)
    slave_name = os.ttyname(slave_fd)
    print(f"[SELF-TEST] Created virtual serial port: {slave_name}")

    proc = subprocess.Popen(
        [
            sys.executable,
            str(SCRIPT_DIR / "uav_lora_node.py"),
            "--standalone",
            "--no-log",
            "--port",
            slave_name,
            "--alert-repeat-sec",
            "0.5",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        time.sleep(0.8)
        _handle_incoming_cmds(master_fd)
        for line in build_test_scenario():
            _handle_incoming_cmds(master_fd)
            os.write(master_fd, line.encode("utf-8"))
            time.sleep(0.08)
        time.sleep(0.8)
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=5)
        os.close(master_fd)
        os.close(slave_fd)

    print(out)
    expected_markers = [
        "point=P03(node=3)",
        "point=P07(node=7)",
        "point=P04(node=4)",
        "point=P12(node=12)",
        "point=P01(node=1)",
        "距离偏离基准区间",
        "水浸状态偏离启动基准",
        "倾角偏离安装基准",
        "振动速度偏高",
    ]
    missing = [m for m in expected_markers if m not in out]
    if missing:
        print(f"[SELF-TEST] FAIL - missing expected alerts: {missing}")
        return 1
    print("[SELF-TEST] PASS - all 5 simulated risk points and anomaly types verified!")
    return 0


def run_interactive(interval: float, loop_forever: bool) -> int:
    master_fd, slave_fd = pty.openpty()
    _configure_raw_pty(slave_fd)
    slave_name = os.ttyname(slave_fd)
    print("============================================================")
    print(f"Virtual E290 serial port ready: {slave_name}")
    print("Start ROS1 node in another terminal:")
    print(f"  roslaunch cave_lora_uav uav_lora.launch port:={slave_name}")
    print("Or standalone:")
    print(f"  python3 {SCRIPT_DIR / 'uav_lora_node.py'} --standalone --port {slave_name}")
    print("============================================================", flush=True)
    time.sleep(3.0)
    try:
        while True:
            for line in build_test_scenario():
                _handle_incoming_cmds(master_fd)
                os.write(master_fd, line.encode("utf-8"))
                time.sleep(interval)
            if not loop_forever:
                print("[SIM] Scenario finished. Press Ctrl+C to exit.", flush=True)
                while True:
                    _handle_incoming_cmds(master_fd)
                    time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        os.close(master_fd)
        os.close(slave_fd)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtual PTY simulator for cave_lora_uav")
    parser.add_argument("--self-test", action="store_true", help="Run automated standalone verification")
    parser.add_argument("--interactive", action="store_true", help="Expose virtual serial port for ROS1/manual testing")
    parser.add_argument("--interval", type=float, default=0.5, help="Delay between simulated lines (s)")
    parser.add_argument("--loop", action="store_true", help="Repeat scenario continuously in interactive mode")
    args = parser.parse_args()

    if args.interactive:
        return run_interactive(args.interval, args.loop)
    return run_self_test()


if __name__ == "__main__":
    raise SystemExit(main())
