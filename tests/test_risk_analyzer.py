import pathlib
import unittest

from tools.risk_analyzer import RiskAnalyzer


ROOT = pathlib.Path(__file__).resolve().parents[1]


def distance_record(distance_mm: float, *, node_id: int = 1) -> dict[str, object]:
    return {
        "node_id": node_id,
        "node_kind": 1,
        "valid_mask": 0x03,
        "report_interval_ms": 1000,
        "distance_mm": distance_mm,
        "acc_x_g": 0.0,
        "acc_y_g": 0.0,
        "acc_z_g": 0.0,
        "vel_x_mm_s": 0.0,
        "vel_y_mm_s": 0.0,
        "vel_z_mm_s": 0.0,
        "disp_x_um": 0.0,
        "disp_y_um": 0.0,
        "disp_z_um": 0.0,
    }


class RiskAnalyzerTests(unittest.TestCase):
    def make_analyzer(self):
        states = []
        commands = []
        analyzer = RiskAnalyzer(
            ROOT / "tools" / "risk_config.json",
            lambda node_id, state: states.append((node_id, state)),
            lambda node_id, interval, request: commands.append(
                (node_id, interval, request)
            ),
        )
        return analyzer, states, commands

    def test_known_normal_distance_selects_normal_gear(self):
        analyzer, states, commands = self.make_analyzer()
        for _ in range(5):
            analyzer._process_record(distance_record(1550.0))
        self.assertEqual("normal", states[-1][1]["level"])
        self.assertEqual(3000, states[-1][1]["desired_interval_ms"])
        self.assertEqual(3000, commands[-1][1])

    def test_distance_far_outside_baseline_immediately_selects_high_gear(self):
        analyzer, states, commands = self.make_analyzer()
        analyzer._process_record(distance_record(1750.0))
        self.assertEqual("high", states[-1][1]["level"])
        self.assertEqual(500, states[-1][1]["desired_interval_ms"])
        self.assertIn("距离偏离1.5–1.6 m基准", states[-1][1]["reasons"])
        self.assertEqual(500, commands[-1][1])

    def test_missing_sensor_data_is_high_risk(self):
        analyzer, states, _ = self.make_analyzer()
        record = distance_record(1550.0)
        record["valid_mask"] = 0x01
        analyzer._process_record(record)
        self.assertEqual("high", states[-1][1]["level"])
        self.assertIn("传感器读取不完整", states[-1][1]["reasons"])

    def test_matching_ack_updates_applied_interval(self):
        analyzer, states, commands = self.make_analyzer()
        analyzer._process_record(distance_record(1750.0))
        request_id = commands[-1][2]
        analyzer._process_ack({
            "node_id": 1,
            "request_id": request_id,
            "interval_ms": 500,
            "status": 0,
        })
        self.assertEqual(500, states[-1][1]["applied_interval_ms"])
        self.assertEqual("applied", states[-1][1]["command_status"])

    def test_risk_uses_physical_velocity_without_rescaling(self):
        analyzer, _, _ = self.make_analyzer()
        # Isolate this rule from user-edited thresholds in risk_config.json.
        analyzer.config["vibration"]["velocity_normal_mm_s"] = 2.8
        analyzer.config["vibration"]["velocity_danger_mm_s"] = 7.1
        record = distance_record(1550)
        record["vel_x_mm_s"] = 0.79
        score, reasons = analyzer._calculate_score(1, analyzer.nodes[1], record)
        self.assertEqual(0.0, score)
        self.assertNotIn("振动速度偏高", reasons)
        record["vel_x_mm_s"] = 7.1
        score, reasons = analyzer._calculate_score(1, analyzer.nodes[1], record)
        self.assertAlmostEqual(1.0, score)
        self.assertIn("振动速度偏高", reasons)


if __name__ == "__main__":
    unittest.main()
