import json
import pathlib
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "tools" / "uav_lora_ws" / "src" / "cave_lora_uav" / "scripts"
CONFIG_DIR = REPO_ROOT / "tools" / "uav_lora_ws" / "src" / "cave_lora_uav" / "config"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from risk_core import PacketDeduplicator, UavRiskEngine, parse_sniffer_line  # noqa: E402


def _make_row(
    node_id=3,
    node_kind=1,
    seq=1,
    via_node=3,
    hops=0,
    valid_mask=0x03,
    uptime=5000,
    vel_x=1.0,
    distance_mm=1550.0,
    roll=0.0,
    pitch=0.0,
    yaw=0.0,
    ambient_t="",
    humidity="",
    leak="",
):
    return (
        f"1000,{node_id},{node_kind},{seq},{via_node},-65.0,9.5,{hops},{valid_mask},1000,{uptime},"
        f"0.01,0.01,0.01,{vel_x},1.0,1.0,10.0,10.0,10.0,10.0,10.0,10.0,"
        f"25.0,{distance_mm},{roll},{pitch},{yaw},{ambient_t},{humidity},{leak}"
    )


class UavLoraReceiverTests(unittest.TestCase):
    def setUp(self):
        self.engine = UavRiskEngine.from_files(
            CONFIG_DIR / "risk_config.json",
            CONFIG_DIR / "point_map.json",
            alert_repeat_sec=2.0,
        )

    def test_parse_sniffer_control_and_data_lines(self):
        kind, payload = parse_sniffer_line("PONG,node=17,radio=OK,freq=923.000,pkts=5,heard=2")
        self.assertEqual(kind, "pong")
        self.assertEqual(payload["radio"], "OK")
        self.assertEqual(payload["node"], "17")

        kind, payload = parse_sniffer_line("RISKGEAR_RX,1234,12,500,99,240,-70.0,8.5,1")
        self.assertEqual(kind, "risk_gear")
        self.assertEqual(payload["node_id"], 12)
        self.assertEqual(payload["interval_ms"], 500)

        kind, payload = parse_sniffer_line(_make_row(node_id=3, seq=7, distance_mm=1750.0))
        self.assertEqual(kind, "data")
        self.assertEqual(payload["node_id"], 3)
        self.assertAlmostEqual(payload["distance_mm"], 1750.0)

    def test_deduplicator_filters_multihop_and_handles_reboot(self):
        dedup = PacketDeduplicator()
        _, rec1 = parse_sniffer_line(_make_row(node_id=3, seq=10, via_node=3, hops=0, uptime=10000))
        _, rec1_relay = parse_sniffer_line(_make_row(node_id=3, seq=10, via_node=2, hops=1, uptime=10000))
        _, rec_reboot = parse_sniffer_line(_make_row(node_id=3, seq=10, via_node=3, hops=0, uptime=1000))
        self.assertFalse(dedup.is_duplicate(rec1))
        self.assertTrue(dedup.is_duplicate(rec1_relay))
        self.assertFalse(dedup.is_duplicate(rec_reboot))

    def test_distance_and_water_leak_alerts_and_priority(self):
        _, normal_rec = parse_sniffer_line(_make_row(node_id=3, seq=1, distance_mm=1550.0))
        summary, alert = self.engine.process_record(normal_rec, now_monotonic=10.0)
        self.assertEqual(summary["risk_level"], "normal")
        self.assertIsNone(alert)
        self.assertEqual(self.engine.target_point_id(10.0), 0)

        # High-risk distance deviation on point 3
        _, high_dist = parse_sniffer_line(_make_row(node_id=3, seq=2, distance_mm=1760.0))
        summary, alert = self.engine.process_record(high_dist, now_monotonic=11.0)
        self.assertEqual(summary["risk_level"], "high")
        self.assertIsNotNone(alert)
        self.assertEqual(alert["node_id"], 3)
        self.assertEqual(alert["point_name"], "P03")
        self.assertEqual(self.engine.target_point_id(11.0), 3)

        # Water leak baseline then alarm on point 7
        _, leak_base = parse_sniffer_line(
            _make_row(node_id=7, node_kind=4, seq=1, valid_mask=0x39, roll=22.0, pitch=50.0, yaw=0.0, ambient_t="22.0", humidity="50.0", leak="0")
        )
        _, leak_alert = parse_sniffer_line(
            _make_row(node_id=7, node_kind=4, seq=2, valid_mask=0x39, roll=22.0, pitch=50.0, yaw=1.0, ambient_t="22.0", humidity="50.0", leak="1")
        )
        self.engine.process_record(leak_base, now_monotonic=12.0)
        _, alert7 = self.engine.process_record(leak_alert, now_monotonic=13.0)
        self.assertIsNotNone(alert7)
        self.assertEqual(alert7["node_id"], 7)
        self.assertEqual(alert7["risk_level"], "high")
        self.assertEqual(self.engine.active_risk_points(13.0), [3, 7])

    def test_gateway_risk_gear_escalation(self):
        _, gear = parse_sniffer_line("RISKGEAR_RX,5000,12,500,42,240,-72.0,8.0,1")
        alert = self.engine.process_gateway_gear(gear, now_monotonic=20.0)
        self.assertIsNotNone(alert)
        self.assertEqual(alert["node_id"], 12)
        self.assertEqual(alert["point_name"], "P12")
        self.assertEqual(alert["risk_level"], "high")
        self.assertEqual(alert["source"], "gateway_gear")
        self.assertIn(12, self.engine.active_risk_points(20.0))


if __name__ == "__main__":
    unittest.main()
