"""Verify exported labels, long-session totals, filters and the HTTP contract."""
import csv
import datetime as dt
import json
import pathlib
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
import sqlite3

from tools.dataset_session import DatasetSession
from tools.gateway_dashboard import DashboardServer, DashboardState, GATEWAY_FIELDS
from tools.risk_analyzer import RiskAnalyzer


ROOT = pathlib.Path(__file__).resolve().parents[1]


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.state = DashboardState(pathlib.Path(self.directory.name), history_size=3)
        self.analyzer = RiskAnalyzer(ROOT / "tools/risk_config.json", self.state.update_risk,
            record_callback=lambda record, label: self.session.add(record, label))
        self.session = DatasetSession(self.analyzer.config, GATEWAY_FIELDS)
        self.state.dataset = self.session

    def tearDown(self):
        self.state.close()
        self.session.close()
        self.directory.cleanup()

    def record(self, sequence=1, node=1, distance=1550, timestamp=None, **updates):
        record = dict.fromkeys(GATEWAY_FIELDS, 0)
        record.update(pc_time_iso=timestamp or dt.datetime.now().astimezone().isoformat(),
            node_id=node, node_kind=1, valid_mask=3, sequence=sequence,
            sample_uptime_ms=sequence*1000, report_interval_ms=1000, distance_mm=distance)
        record.update(updates)
        return record

    def feed(self, **kwargs):
        record = self.record(**kwargs)
        self.state.add_reading(record)
        self.analyzer._process_record(record)
        return record

    def exported(self):
        with self.session.paths["labeled"].open(encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    def test_empty_session_has_no_phantom_nodes(self):
        snap = self.session.snapshot()
        self.assertEqual([], snap["nodes"])
        self.assertEqual(0, snap["summary"]["records"])
        self.assertEqual({}, snap["files"])

    def test_labels_belong_to_each_record_not_latest_node_state(self):
        self.feed(sequence=1, distance=1750)
        self.feed(sequence=2, distance=1550)
        rows = self.exported()
        self.assertEqual(["1", "2"], [r["record_id"] for r in rows])
        self.assertEqual([100, 0], [float(r["risk_score"]) for r in rows])
        self.assertEqual(["high", "normal"], [r["score_band"] for r in rows])
        self.assertEqual("high", rows[1]["risk_level"])  # hysteresis is distinct
        self.assertIn("distance", json.loads(rows[0]["risk_types"]))
        self.assertEqual([], json.loads(rows[1]["risk_types"]))

    def test_exports_all_risk_causes_beyond_card_top_three(self):
        self.feed(distance=1750, vel_x_mm_s=100, acc_y_g=5, disp_z_um=3000)
        types = json.loads(self.exported()[0]["risk_types"])
        self.assertEqual({"distance", "vibration_velocity", "vibration_acceleration", "vibration_displacement"}, set(types))

    def test_dataset_creation_failure_preserves_raw_capture(self):
        with mock.patch("tools.dataset_session.sqlite3.connect", side_effect=sqlite3.OperationalError("test disk failure")):
            self.feed()
        self.assertEqual(1, self.state.received)
        self.assertTrue(self.state.output_path.is_file())
        self.assertIn("test disk failure", self.session.snapshot()["error"])

    def test_duplicate_samples_and_training_quality_are_separate(self):
        for sequence in range(1, 7):
            self.feed(sequence=sequence)
        self.feed(sequence=7, sample_uptime_ms=6000)
        self.feed(sequence=8, valid_mask=1)
        snap = self.session.snapshot()
        self.assertEqual(8, snap["summary"]["records"])
        self.assertEqual(7, snap["summary"]["unique_samples"])
        self.assertEqual(2, snap["summary"]["eligible"])
        self.assertEqual(1, snap["summary"]["invalid"])
        self.assertEqual(4, snap["summary"]["warming_up"])
        self.assertEqual(7, snap["histogram"]["count"])
        self.assertEqual(2, self.session.snapshot(population="eligible")["histogram"]["count"])
        rows = self.exported()
        self.assertEqual("0", rows[6]["is_unique_sample"])
        self.assertEqual("invalid", rows[7]["sample_quality"])
        self.assertIn("sensor_fault", json.loads(rows[7]["risk_types"]))

    def test_finite_validation_excludes_missing_readings(self):
        for sequence in range(1, 6):
            self.feed(sequence=sequence)
        self.feed(sequence=6, vel_x_mm_s=None)
        self.assertEqual("invalid", self.exported()[-1]["sample_quality"])
        self.assertEqual(1, self.session.snapshot()["summary"]["invalid"])
        self.assertEqual(5, self.session.snapshot(metric="velocity")["histogram"]["count"])

    def test_dynamic_nodes_time_filter_and_offline_retention(self):
        old = dt.datetime.fromtimestamp(time.time()-400).astimezone().isoformat()
        self.feed(sequence=1, node=1, timestamp=old)
        self.feed(sequence=2, node=12)
        snap = self.session.snapshot(window=300)
        self.assertEqual([1, 12], [n["node"] for n in snap["nodes"]])
        self.assertFalse(snap["nodes"][0]["online"])
        self.assertEqual(1, snap["summary"]["records"])
        self.assertEqual(1, self.session.snapshot(node=1)["summary"]["records"])
        self.assertEqual(0, self.session.snapshot(node=8)["summary"]["records"])

    def test_histogram_boundaries_and_custom_thresholds(self):
        self.analyzer.config["risk_levels"]["warning_score"] = .43
        self.session.config["risk_levels"]["warning_score"] = .43
        # Distance deviation maps directly to 0..100 score.
        for i, score in enumerate([0, 42, 43, 79, 80, 100], 1):
            self.feed(sequence=i, distance=1600+score)
        snap = self.session.snapshot(population="records")
        self.assertEqual({"normal": 2, "warning": 2, "high": 2}, snap["bands"])
        self.assertEqual(6, sum(b["count"] for b in snap["histogram"]["bins"]))
        self.assertIn(43, [b["low"] for b in snap["histogram"]["bins"]])
        self.assertEqual(1, snap["histogram"]["bins"][-1]["count"])

    def test_totals_survive_display_history_eviction(self):
        for sequence in range(1, 1006):
            self.feed(sequence=sequence)
        self.assertEqual(3, len(self.state.readings))
        self.assertEqual(1005, self.session.snapshot()["summary"]["records"])
        self.assertEqual(1005, len(self.exported()))

    def test_reboot_and_sequence_wrap_deduplication(self):
        self.feed(sequence=65535, sample_uptime_ms=20000)
        self.feed(sequence=0, sample_uptime_ms=20000)
        self.feed(sequence=10, sample_uptime_ms=30000)
        self.feed(sequence=1, sample_uptime_ms=1000)
        self.feed(sequence=2, sample_uptime_ms=1000)
        rows = self.exported()
        self.assertEqual(["1", "0", "1", "1", "0"], [r["is_unique_sample"] for r in rows])
        self.assertEqual(["0", "0", "0", "1", "1"], [r["source_epoch"] for r in rows])

    def test_all_metrics_and_config_baselines_export(self):
        for sequence in range(1, 7):
            self.feed(sequence=sequence, node_kind=2, valid_mask=5,
                roll_deg=1.0, pitch_deg=2.0, yaw_deg=3.0)
        for metric in ("risk_score", "velocity", "acceleration", "displacement", "distance", "inclination", "temperature", "humidity", "water"):
            snap = self.session.snapshot(metric=metric)
            self.assertEqual(snap["histogram"]["count"], sum(b["count"] for b in snap["histogram"]["bins"]))
        metadata = json.loads(self.session.paths["metadata"].read_text(encoding="utf-8"))
        self.assertEqual([1, 2, 3], metadata["node_baselines"]["1"]["angle_baseline"])
        self.assertEqual(self.analyzer.config, metadata["risk_config"])
        self.assertEqual([1, 2, 3], json.loads(self.exported()[-1]["angle_baseline"]))

    def test_analyzer_shutdown_drains_accepted_records(self):
        self.analyzer.start()
        for sequence in range(1, 31):
            record = self.record(sequence=sequence)
            self.state.add_reading(record)
            self.analyzer.submit(record)
        self.analyzer.stop()
        self.assertEqual(30, self.session.snapshot()["processed_records"])

    def test_dataset_http_and_download(self):
        self.feed(sequence=1)
        collector = type("Collector", (), {"available_ports": lambda _: []})()
        server = DashboardServer(("127.0.0.1", 0), self.state, collector, self.analyzer,
                                  ROOT / "tools/gateway_dashboard")
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urllib.request.urlopen(base+"/api/dataset") as response:
                data = json.load(response)
            self.assertEqual(1, data["captured_records"])
            self.assertEqual(1, data["processed_records"])
            for path in ("/", "/dataset.js", "/dataset.css", "/api/dataset/download?file=labeled", "/api/dataset/download?file=metadata"):
                with urllib.request.urlopen(base+path) as response:
                    self.assertEqual(200, response.status)
                    self.assertTrue(response.read())
            with self.assertRaises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(base+"/api/dataset?metric=invalid")
            self.assertEqual(400, exc.exception.code)
            with self.assertRaises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(base+"/api/dataset/download?file=index")
            self.assertEqual(404, exc.exception.code)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == "__main__":
    unittest.main()
