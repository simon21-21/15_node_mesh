#!/usr/bin/env python3
"""Unit tests for the pure-LiDAR inspection mission framework & Wi-Fi blackout queue."""
import base64
import json
import pathlib
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

_HERE = pathlib.Path(__file__).resolve()
if (_HERE.parents[1] / "config" / "inspection_targets.yaml").is_file():
    # Running inside /home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/tests/
    ROOT = _HERE.parents[3]
else:
    # Running inside local uav_flight_stack/tests/
    ROOT = _HERE.parents[1]
sys.path.insert(0, str(ROOT / "src" / "riskmap_uav_experiment" / "scripts"))
sys.path.insert(0, str(ROOT / "src" / "cave_lora_uav" / "scripts"))

import hover_seg_uploader as hsu
import lidar_inspection_mission as lim
import localize_start_against_prior as lsap
import handheld_target_calibrator as htc
import numpy as np


class InspectionFrameworkTests(unittest.TestCase):
    def setUp(self):
        cfg_path = ROOT / "src" / "riskmap_uav_experiment" / "config" / "inspection_targets.yaml"
        self.cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    def test_calibrated_safety_interlock(self):
        uncal = dict(self.cfg)
        uncal["calibrated"] = False
        selected = lim.resolve_targets(uncal, cli_targets=[1])
        steps = lim.build_mission_plan(uncal, selected)
        errs = lim.validate_mission_plan(uncal, steps, require_calibrated=True)
        self.assertTrue(any("calibrated=false" in e for e in errs))
        errs_dry = lim.validate_mission_plan(uncal, steps, require_calibrated=False)
        self.assertEqual(errs_dry, [])
        # Calibrated config itself must pass full flight validation & use legacy_position_step!
        self.assertEqual(self.cfg["execution"].get("takeoff_profile"), "legacy_position_step")
        self.assertTrue(self.cfg["execution"].get("auto_shutdown_after_land"))
        self.assertTrue(self.cfg["execution"].get("home_land_ignore_yaw"))
        selected_all = lim.resolve_targets(self.cfg, cli_targets=[1, 2, 3])
        steps_all = lim.build_mission_plan(self.cfg, selected_all)
        self.assertEqual(lim.validate_mission_plan(self.cfg, steps_all, require_calibrated=True), [])

    def test_configurable_1_to_3_targets_and_return_home(self):
        for subset in ([1], [2], [1, 3], [1, 2, 3]):
            selected = lim.resolve_targets(self.cfg, cli_targets=subset)
            self.assertEqual([t["id"] for t in selected], subset)
            steps = lim.build_mission_plan(self.cfg, selected)
            inspect_ids = [s["target"]["id"] for s in steps if s["kind"] == "INSPECT"]
            self.assertEqual(inspect_ids, subset)
            # Must return to home_pose at the end
            self.assertEqual(steps[-1]["kind"], "RETURN_HOME")
            self.assertEqual(steps[-1]["label"], "home_hover")
            self.assertEqual(steps[-1]["pose"], self.cfg["home_pose"])

    def test_future_lora_risk_target_selection(self):
        cfg = dict(self.cfg)
        cfg["target_source"] = "lora_risk"
        # Nodes 14 (T1)=0.20 (low), 12 (T2)=0.88 (high), 11 (T3)=0.76 (high)
        selected = lim.resolve_targets(cfg, lora_risks={14: 0.20, 12: 0.88, 11: 0.76})
        # Should pick T2 and T3 in corridor order [2, 3]
        self.assertEqual([t["id"] for t in selected], [2, 3])

    def test_wifi_blackout_store_and_forward_queue(self):
        received = []

        class MockFrontend(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                received.append((self.path, body))
                resp = json.dumps({"ok": True}).encode("utf-8")
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        with tempfile.TemporaryDirectory() as td:
            mdir = pathlib.Path(td)
            # 1. Start with unreachable frontend (simulates Wi-Fi blackout inside tunnel)
            svc = hsu.HoverSegService(
                mission_dir=mdir,
                seg_dir=mdir,
                frontend_url="http://127.0.0.1:1",
                mock_mode=True,
            )
            svc.load_model()
            for tid, nid in [(1, 14), (2, 12), (3, 11)]:
                res = svc.trigger_hover_segment(target_id=tid, node_id=nid, label=f"板{tid}")
                self.assertTrue(res["ok"])
            # Flush fails cleanly without raising while Wi-Fi is out
            sent_offline = svc.queue.flush_once(timeout_s=0.3)
            self.assertEqual(sent_offline, 0)
            self.assertEqual(svc.queue.stats(), {"total": 3, "uploaded": 0, "pending": 3})

            # 2. Reload queue from disk (verifies persistence across restarts) & bring frontend online
            srv = ThreadingHTTPServer(("127.0.0.1", 0), MockFrontend)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                reloaded = hsu.PersistentUploadQueue(
                    mdir / "upload_queue" / "queue.json",
                    frontend_url=f"http://127.0.0.1:{srv.server_port}",
                )
                self.assertEqual(reloaded.stats(), {"total": 3, "uploaded": 0, "pending": 3})
                sent_online = reloaded.flush_once(timeout_s=2.0)
                self.assertEqual(sent_online, 3)
                self.assertEqual(reloaded.stats(), {"total": 3, "uploaded": 3, "pending": 0})
                ev_received = [(p, b) for p, b in received if p == "/api/evidence"]
                self.assertEqual(len(ev_received), 3)
                self.assertEqual([b["nodeId"] for _p, b in ev_received], [14, 12, 11])
                for _p, b in ev_received:
                    jpg = base64.b64decode(b["image_base64"])
                    self.assertTrue(jpg.startswith(b"\xff\xd8\xff"))
            finally:
                srv.shutdown()
                srv.server_close()

    def test_handheld_calibrator_transform_scoring_and_apply(self):
        # 1. Exact round-trip between ref -> new -> ref
        dx, dy, dyaw = -2.225, 1.561, 0.0951
        ref_pose = [11.556, -1.954, 1.62, -1.5768]
        new_pose = lsap.transform_pose_ref_to_new(ref_pose, dx, dy, dyaw)
        back = htc.transform_pose_new_to_ref(new_pose, dx, dy, dyaw, z_ground=0.0)
        for a, b in zip(ref_pose, back):
            self.assertAlmostEqual(a, b, places=2)

        # 2. Centered level steady mask beats edge-clipped tilted mask
        good_mask = np.zeros((360, 640), dtype=np.uint8)
        good_mask[140:220, 270:370] = 2  # centered peeling (~3.5%)
        edge_mask = np.zeros((360, 640), dtype=np.uint8)
        edge_mask[0:60, 270:370] = 2  # clipped at very top edge
        ev_good = htc.evaluate_segmentation_frame(good_mask, 280.0, 0.05, 0.05, 1.0, -1.2, True, False)
        ev_edge = htc.evaluate_segmentation_frame(edge_mask, 280.0, 0.05, 0.05, 1.0, -10.5, True, False)
        self.assertGreater(ev_good["quality_score"], ev_edge["quality_score"] + 15.0)

        # 3. Conflict check ignores Board 1 facing same yaw, but allows opposite wall near Board 2
        c1, tid1 = htc.is_near_other_target([3.55, -0.92, 1.58, -1.68], self.cfg, target_id=3)
        self.assertTrue(c1)
        self.assertEqual(tid1, 1)
        c2, _ = htc.is_near_other_target([10.45, -1.75, 1.60, -1.57], self.cfg, target_id=3)
        self.assertFalse(c2)

        # 4. Apply updates Target 3 cleanly & passes mission plan validation
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            cfg_copy = td_p / "inspection_targets.yaml"
            cfg_copy.write_text(
                (ROOT / "src" / "riskmap_uav_experiment" / "config" / "inspection_targets.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            new_t3 = [12.35, -2.10, 1.56, -1.48]
            plan = htc.compute_corridor_and_geofence_plan(new_t3, self.cfg, [[11.55, -1.85, 1.15, 0.0], [12.35, -2.10, 1.56, -1.48]], target_id=3)
            res_obj = {
                "ok": True,
                "target_id": 3,
                "corridor_plan": plan,
                "top_candidates": [
                    {
                        "quality_score": 88.5,
                        "pose_ref": new_t3,
                        "z_level_suggested": 1.58,
                        "defect_ratio": 0.019,
                        "crack_ratio": 0.0,
                        "peeling_ratio": 0.019,
                        "pitch_deg": -1.2,
                    }
                ],
            }
            (td_p / "calibration_result.json").write_text(json.dumps(res_obj), encoding="utf-8")
            upd = htc.apply_calibration_to_config(td_p, cfg_copy, rank=1)
            self.assertEqual(upd["target_id"], 3)
            reloaded = yaml.safe_load(cfg_copy.read_text(encoding="utf-8"))
            self.assertEqual(reloaded["targets"][3]["pose"], new_t3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
