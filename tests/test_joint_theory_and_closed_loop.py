"""Verification suite for the 3 academic modules + dual UAV/UGV LoRa closed-loop."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "uav_lora_ws" / "src" / "cave_lora_uav" / "scripts"))
sys.path.insert(0, str(ROOT / "ugv_inspection_stack" / "scripts"))

from tools.gateway_dashboard import (
    DashboardServer,
    DashboardState,
    SerialCollector,
    parse_inspection_status,
)
from tools.sensor_fusion import build_bpa, fuse_modalities, jousselme_distance
from tools.visual_inspection import (
    INSPECTION_MODE_RELAX,
    InspectionCoordinator,
    VisualSamplingPolicy,
)
from risk_core import UavRiskEngine, parse_sniffer_line
from ugv_inspection_mission import build_ugv_plan, parse_lora_risk_snapshot, resolve_ugv_targets


class VisualPolicyTests(unittest.TestCase):
    def test_vdsi_bayesian_convex_period_monotonicity(self):
        policy = VisualSamplingPolicy()
        mild = policy.evaluate(defect_detected=True, crack_ratio=0.004, peeling_ratio=0.0, confidence=0.85, prior_risk=0.50)
        severe = policy.evaluate(defect_detected=True, crack_ratio=0.030, peeling_ratio=0.015, confidence=0.96, prior_risk=0.50)
        clear = policy.evaluate(defect_detected=False, crack_ratio=0.0, peeling_ratio=0.0, confidence=0.90, prior_risk=0.50)

        self.assertEqual("boost", mild["mode"])
        self.assertEqual("boost", severe["mode"])
        self.assertEqual("relax", clear["mode"])
        self.assertGreater(severe["visual_severity"], mild["visual_severity"])
        self.assertGreater(severe["posterior_risk"], mild["posterior_risk"])
        self.assertGreater(mild["posterior_risk"], 0.50)
        self.assertLess(clear["posterior_risk"], 0.50)
        # Convex square-root law: higher posterior risk -> shorter optimal period -> higher demand
        self.assertLessEqual(severe["optimal_period_ms"], mild["optimal_period_ms"])
        self.assertLess(mild["optimal_period_ms"], clear["optimal_period_ms"])
        self.assertGreaterEqual(severe["demand_percent"], mild["demand_percent"])
        self.assertGreater(mild["demand_percent"], clear["demand_percent"])
        self.assertGreater(severe["hold_seconds"], mild["hold_seconds"])
        self.assertEqual(INSPECTION_MODE_RELAX | 7, clear["sensor_mask"])

    def test_peeling_only_targets_vibration_and_distance(self):
        policy = VisualSamplingPolicy()
        peel = policy.evaluate(defect_detected=True, crack_ratio=0.0, peeling_ratio=0.012, confidence=0.92, prior_risk=0.55)
        self.assertEqual("boost", peel["mode"])
        self.assertEqual(3, peel["sensor_mask"])  # vibration (1) + distance (2)

    def test_dual_vehicle_boost_and_relax_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            node_map = pathlib.Path(tmp) / "nodes.json"
            node_map.write_text(json.dumps({"nodes": [{"id": 14, "x": 3.0, "y": -1.1}, {"id": 6, "x": 6.0, "y": 3.6}]}))
            sent = []
            now = [200.0]
            coord = InspectionCoordinator(
                lambda *args: sent.append(args),
                lambda: True,
                node_map=node_map,
                clock=lambda: now[0],
                wall_clock=lambda: 1000.0 + now[0],
                risk_provider=lambda nid: 0.65,
                adaptive_policy=True,
            )
            # UAV confirms crack at N14 -> Boost
            coord.ingest({
                "connected": True,
                "vehicle_id": "UAV-01",
                "hover_confirmed": True,
                "target_node_id": 14,
                "pose": {"valid": True, "x": 3.1, "y": -1.0, "age_sec": 0.1},
                "segmentation": {
                    "online": True, "frame": 1, "timestamp": 1000.0 + now[0],
                    "defect_detected": True, "crack_ratio": 0.025, "peeling_ratio": 0.0,
                    "confidence": 0.94, "defect_cn": "裂缝 Crack",
                },
            })
            now[0] += 1.0
            # UGV confirms NO defect at N6 -> Relax (mask = 0x80 | 7 = 135)
            coord.ingest({
                "connected": True,
                "vehicle_id": "UGV-01",
                "hover_confirmed": True,
                "target_node_id": 6,
                "pose": {"valid": True, "x": 6.1, "y": 3.4, "age_sec": 0.1},
                "segmentation": {
                    "online": True, "frame": 1, "timestamp": 1000.0 + now[0],
                    "defect_detected": False, "crack_ratio": 0.0, "peeling_ratio": 0.0,
                    "confidence": 0.90, "defect_cn": "未见明显缺陷",
                },
            })
            self.assertEqual(2, len(sent))
            uav_cmd, ugv_cmd = sent[0], sent[1]
            self.assertEqual(14, uav_cmd[0])
            self.assertEqual(7, uav_cmd[2])  # Boost mask
            self.assertGreaterEqual(uav_cmd[3], 70)
            self.assertEqual(6, ugv_cmd[0])
            self.assertEqual(135, ugv_cmd[2])  # Relax mask (0x80 | 7)
            self.assertLessEqual(ugv_cmd[3], 60)

    def test_parse_relax_and_reject_invalid_masks(self):
        ok_relax = parse_inspection_status("IACK,6,42,0,55,135,38")
        self.assertIsNotNone(ok_relax)
        self.assertEqual("relax", ok_relax["action_mode"])
        self.assertEqual(135, ok_relax["sensor_mask"])
        self.assertIsNone(parse_inspection_status("IACK,6,42,0,55,128,38"))  # zero sensor bits
        self.assertIsNone(parse_inspection_status("IACK,6,42,0,55,8,38"))    # invalid bit 3


class DSTSensorSynergyTests(unittest.TestCase):
    def test_jousselme_metric_and_corroboration_vs_single_modal(self):
        b1 = build_bpa("vibration", 0.80)
        b2 = build_bpa("distance", 0.80)
        self.assertAlmostEqual(0.0, jousselme_distance(b1, b1), places=6)
        self.assertGreaterEqual(jousselme_distance(b1, b2), 0.0)
        self.assertLessEqual(jousselme_distance(b1, b2), 1.0)

        single = fuse_modalities({"inclination": 0.80, "vibration": 0.05})
        corrob = fuse_modalities({"inclination": 0.80, "vibration": 0.75})
        visual = fuse_modalities({"inclination": 0.80, "vibration": 0.05, "vision": 0.85})

        self.assertEqual("single_modal", single["synergy_state"])
        self.assertEqual("corroborated", corrob["synergy_state"])
        self.assertEqual("visual_confirmed", visual["synergy_state"])
        # Corroborated multi-sensor belief exceeds single-modal and collapses uncertainty!
        self.assertGreater(corrob["dst_belief"], single["dst_belief"])
        self.assertGreater(corrob["synergy_gain"], 0.0)
        self.assertLess(corrob["dst_uncertainty"], single["dst_uncertainty"])
        self.assertLess(corrob["dst_conflict"], single["dst_conflict"])
        self.assertGreater(visual["dst_belief"], single["dst_belief"])

    def test_lora_platform_partitioning_uav_vs_ugv(self):
        risk_cfg = json.loads((ROOT / "tools" / "risk_config.json").read_text(encoding="utf-8"))
        uav_eng = UavRiskEngine(risk_cfg, platform="uav", assigned_nodes=[11, 12, 14])
        ugv_eng = UavRiskEngine(risk_cfg, platform="ugv", assigned_nodes=[6, 7, 8, 9])

        # Disturb N14 (UAV side: distance anomaly) and N7 (UGV side: water leak alarm)
        rec_n14 = {
            "node_id": 14, "node_kind": 6, "sequence": 1, "via_node": 14,
            "rssi_dbm": -65.0, "snr_db": 9.0, "hops": 0, "valid_mask": 0x23,
            "report_interval_ms": 1000, "sample_uptime_ms": 10000,
            "vel_x_mm_s": 1.0, "vel_y_mm_s": 0.5, "vel_z_mm_s": 0.5,
            "acc_x_g": 0.05, "acc_y_g": 0.05, "acc_z_g": 0.05,
            "disp_x_um": 20.0, "disp_y_um": 10.0, "disp_z_um": 10.0,
            "distance_mm": 1820.0, "leak_raw": 0,
        }
        rec_n7_base = {
            "node_id": 7, "node_kind": 4, "sequence": 1, "via_node": 7,
            "rssi_dbm": -70.0, "snr_db": 8.0, "hops": 0, "valid_mask": 0x39,
            "report_interval_ms": 1000, "sample_uptime_ms": 10000,
            "vel_x_mm_s": 1.0, "vel_y_mm_s": 0.5, "vel_z_mm_s": 0.5,
            "acc_x_g": 0.05, "acc_y_g": 0.05, "acc_z_g": 0.05,
            "disp_x_um": 20.0, "disp_y_um": 10.0, "disp_z_um": 10.0,
            "ambient_temp_c": 22.0, "relative_humidity_pct": 55.0, "leak_raw": 0,
        }
        rec_n7_leak = dict(rec_n7_base, sequence=2, sample_uptime_ms=11000, leak_raw=1)

        for eng in (uav_eng, ugv_eng):
            eng.process_record(rec_n14, now_monotonic=10.0)
            eng.process_record(rec_n7_base, now_monotonic=10.0)
            eng.process_record(rec_n7_leak, now_monotonic=11.0)

        self.assertEqual([14], uav_eng.active_risk_points(12.0))
        self.assertEqual([7], ugv_eng.active_risk_points(12.0))
        # Both platforms still see the full tunnel risk_map for situational awareness
        self.assertIn(7, uav_eng.risk_map(12.0))
        self.assertIn(14, ugv_eng.risk_map(12.0))

        kind, ev = parse_sniffer_line("INSPECT_RX,12345,14,60,135,38,99,-68.5,8.0,1")
        self.assertEqual("inspection_rx", kind)
        self.assertEqual("relax", ev["action_mode"])


class UgvMissionAndHttpClosedLoopTests(unittest.TestCase):
    def test_ugv_lora_target_resolution_and_return_home(self):
        cfg = json.loads((ROOT / "ugv_inspection_stack" / "config" / "ugv_targets_template.json").read_text(encoding="utf-8"))
        risks = parse_lora_risk_snapshot(json.dumps({"risk_map": {"14": 0.95, "8": 0.72, "6": 0.88}}))
        selected = resolve_ugv_targets(cfg, lora_risks=risks)
        # Should ignore N14 (UAV arm) and order N6 -> N8 along corridor, then return home
        self.assertEqual([6, 8], [t["node_id"] for t in selected])
        plan = build_ugv_plan(cfg, selected)
        self.assertEqual(["INSPECT", "INSPECT", "RETURN_HOME"], [s["kind"] for s in plan])

    def test_ugv_clear_http_push_triggers_relax_over_gateway(self):
        with tempfile.TemporaryDirectory() as tmp:
            node_map = pathlib.Path(tmp) / "nodes.json"
            node_map.write_text(json.dumps({"nodes": [{"id": 6, "x": 6.05, "y": 3.63}, {"id": 14, "x": 2.97, "y": -1.10}]}))
            state = DashboardState(pathlib.Path(tmp))
            state.set_connection("fixture", connected=True, port="FIXTURE")
            collector = SerialCollector(state, None, 115200)
            commands = []

            def sender(node, request, mask, demand, seconds, deadline):
                collector.send_inspection(node, request, mask, demand, seconds, deadline)
                cmd = collector._commands.get_nowait()[0]
                commands.append(cmd)
                state.inspection.acknowledge(parse_inspection_status(f"IACK,{node},{request},0,{seconds},{mask},{demand}"))

            state.inspection = InspectionCoordinator(
                sender,
                lambda: state.connected,
                node_map=node_map,
                enabled=True,
                risk_provider=lambda nid: 0.60,
                adaptive_policy=True,
            )
            dashboard = DashboardServer(("127.0.0.1", 0), state, collector, ROOT / "tools" / "gateway_dashboard")
            threading.Thread(target=dashboard.serve_forever, daemon=True).start()
            spec = importlib.util.spec_from_file_location("joint_cave_server", ROOT / "cave_monitor" / "server.py")
            cave_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cave_mod)
            cave = ThreadingHTTPServer(("127.0.0.1", 0), cave_mod.Handler)
            cave.gateway = f"http://127.0.0.1:{dashboard.server_port}"
            threading.Thread(target=cave.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{cave.server_port}"
            try:
                body = {
                    "connected": True,
                    "vehicle_id": "UGV-01",
                    "hover_confirmed": True,
                    "target_node_id": 6,
                    "pose": {"valid": True, "x": 6.05, "y": 3.50, "z": 0.35, "age_sec": 0.1},
                    "segmentation": {
                        "online": True, "frame": 10, "timestamp": time.time(),
                        "defect_detected": False, "crack_ratio": 0.0, "peeling_ratio": 0.0,
                        "confidence": 0.91, "defect_cn": "未见明显缺陷",
                    },
                }
                req = urllib.request.Request(
                    base + "/api/ugv/telemetry",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    self.assertEqual(200, resp.status)
                self.assertEqual(1, len(commands))
                # Command format: INSPECT,6,<hold>,135,<demand>,<req_id>\n
                parts = commands[0].strip().split(",")
                self.assertEqual("INSPECT", parts[0])
                self.assertEqual("6", parts[1])
                self.assertEqual("135", parts[3])  # Relax bit 0x80 | 7
                with urllib.request.urlopen(base + "/api/ugv/telemetry", timeout=3) as resp:
                    ugv_state = json.load(resp)
                    self.assertTrue(ugv_state["connected"])
                    self.assertEqual("UGV-01", ugv_state["vehicle_id"])
            finally:
                cave.shutdown()
                cave.server_close()
                dashboard.shutdown()
                dashboard.server_close()
                state.close()

    def test_joint_standby_on_3_anomalies_and_launch_unlock_http(self):
        sys.path.insert(0, str(ROOT / "cave_monitor"))
        from joint_dispatch import JointDispatchCoordinator
        from ugv_inspection_mission import UgvCommandGate

        uav_gate = UgvCommandGate(vehicle_id="UAV-01", bind="127.0.0.1", port=0)
        ugv_gate = UgvCommandGate(vehicle_id="UGV-01", bind="127.0.0.1", port=0)
        uav_gate.start_http()
        ugv_gate.start_http()
        uav_port = uav_gate.server.server_port
        ugv_port = ugv_gate.server.server_port
        try:
            coord = JointDispatchCoordinator(
                gateway_url="http://127.0.0.1:1",
                uav_cmd_url=f"http://127.0.0.1:{uav_port}",
                ugv_cmd_url=f"http://127.0.0.1:{ugv_port}",
                trigger_min_nodes=3,
            )
            # Only 2 anomalies -> stays MONITORING; launch without force is blocked
            s2 = coord.simulate_anomalies([{"node_id": 14, "score": 88}, {"node_id": 6, "score": 82}])
            self.assertEqual("MONITORING", s2["phase"])
            self.assertFalse(s2["trigger_ready"])
            with self.assertRaises(ValueError):
                coord.launch()

            # 3rd & 4th anomalies -> automatically enters STANDBY_READY and notifies both gates
            s4 = coord.simulate_anomalies([
                {"node_id": 14, "score": 88},
                {"node_id": 12, "score": 81},
                {"node_id": 6, "score": 85},
                {"node_id": 7, "score": 78},
            ])
            self.assertEqual("STANDBY_READY", s4["phase"])
            self.assertEqual([14, 12], s4["uav"]["assigned_targets"])
            self.assertEqual([6, 7], s4["ugv"]["assigned_targets"])
            # Wait briefly for async standby POSTs
            time.sleep(0.3)
            self.assertEqual("STANDBY_READY", uav_gate.snapshot()["phase"])
            self.assertEqual("STANDBY_READY", ugv_gate.snapshot()["phase"])

            # Explicit launch unlock command -> both gates receive /start!
            launched = coord.launch(platforms=["uav", "ugv"], auto_arm=False)
            self.assertEqual("DISPATCHED", launched["phase"])
            self.assertTrue(uav_gate.start_event.is_set())
            self.assertTrue(ugv_gate.start_event.is_set())
            self.assertEqual([14, 12], uav_gate.node_ids)
            self.assertEqual([6, 7], ugv_gate.node_ids)

            # Simulate both returning home & completing
            uav_gate.set_state("COMPLETED", "landed_at_home")
            ugv_gate.set_state("COMPLETED", "done")
            done = coord.snapshot(refresh=True, poll_vehicles=True)
            self.assertEqual("COMPLETED", done["phase"])

            # Abort & reset
            aborted = coord.abort()
            self.assertEqual("ABORTED", aborted["phase"])
            self.assertTrue(uav_gate.abort_event.is_set())
            reset = coord.reset()
            self.assertEqual("MONITORING", reset["phase"])
        finally:
            uav_gate.stop_http()
            ugv_gate.stop_http()


if __name__ == "__main__":
    unittest.main()
