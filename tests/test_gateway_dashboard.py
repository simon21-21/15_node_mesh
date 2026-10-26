import csv
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from tools.gateway_dashboard import (
    DashboardState,
    SerialCollector,
    GATEWAY_FIELDS,
    parse_config_ack,
    parse_gear_ack,
    parse_gateway_line,
)
from tools.csv_logger import DEFAULT_HEADER


def sample_line(node_id: int = 7) -> str:
    values = [
        1000, node_id, 4, 42, 6, -71.5, 8.0, 2, 57, 1000, 900,
        0.1, 0.2, 0.3, 1.1, 1.2, 1.3, 2.1, 2.2, 2.3,
        10.1, 10.2, 10.3, 24.5, 0, 21.5, 60.2, 1, 21.5, 60.2, 1,
    ]
    return ",".join(str(value) for value in values)


class GatewayDashboardTests(unittest.TestCase):
    def test_logger_schema_matches_dashboard(self):
        self.assertEqual(list(GATEWAY_FIELDS), DEFAULT_HEADER)

        source = (pathlib.Path(__file__).resolve().parents[1] / "src/main.cpp").read_text(
            encoding="utf-8"
        )
        for function_name in ("printCsvHeader", "printSnifferCsvHeader"):
            function = re.search(
                rf"static void {function_name}\(\).*?Serial\.println\((.*?)\);",
                source,
                re.DOTALL,
            )
            self.assertIsNotNone(function)
            firmware_header = "".join(re.findall(r'"([^"]*)"', function.group(1)))
            self.assertEqual(DEFAULT_HEADER, firmware_header.split(","))

    def test_sniffer_role_is_receive_only(self):
        source = (pathlib.Path(__file__).resolve().parents[1] / "src/main.cpp").read_text(
            encoding="utf-8"
        )
        block = re.search(
            r"#if defined\(APP_SNIFFER\)(.*?)#endif",
            source,
            re.DOTALL,
        )
        self.assertIsNotNone(block)
        self.assertIn("gMesh.poll", block.group(1))
        self.assertNotIn("gMesh.send", block.group(1))
        self.assertNotIn("gMesh.relay", block.group(1))

    def test_recognizes_exact_header(self):
        kind, record = parse_gateway_line(",".join(GATEWAY_FIELDS))
        self.assertEqual("header", kind)
        self.assertIsNone(record)

    def test_parses_environment_record(self):
        kind, record = parse_gateway_line(sample_line())
        self.assertEqual("data", kind)
        self.assertEqual(7, record["node_id"])
        self.assertEqual("环境", record["node_kind_name"])
        self.assertEqual(60.2, record["relative_humidity_pct"])

    def test_preserves_corrected_vibration_precision(self):
        values = sample_line().split(",")
        values[14:17] = ["0.790", "0.010", "600.000"]
        values[17:20] = ["0.010", "60000.000", "600.000"]
        values[20:23] = ["44.100", "0.100", "2000.000"]
        kind, record = parse_gateway_line(",".join(values))
        self.assertEqual("data", kind)
        self.assertEqual([0.79, 0.01, 600.0],
                         [record[f"vel_{axis}_mm_s"] for axis in "xyz"])
        self.assertEqual(44.1, record["freq_x_hz"])
        self.assertEqual(0.01, record["disp_x_um"])

    def test_rejects_wrong_field_count_and_bad_numbers(self):
        self.assertEqual("status", parse_gateway_line("gateway starting")[0])
        self.assertEqual("malformed", parse_gateway_line(sample_line().replace("-71.5", "bad"))[0])

    def test_rejects_abnormal_node_and_metadata_without_stopping_capture(self):
        self.assertEqual(("malformed", None), parse_gateway_line(sample_line(143)))
        for index, value in ((0, "inf"), (1, "7.5"), (2, "99"), (3, "65536"),
                             (4, "240"), (7, "255"), (8, "255"), (9, "25"), (10, "")):
            with self.subTest(index=index, value=value):
                values = sample_line().split(",")
                values[index] = value
                self.assertEqual(("malformed", None), parse_gateway_line(",".join(values)))
        self.assertEqual("data", parse_gateway_line(sample_line())[0])

    def test_unknown_node_is_rejected_before_writing_and_next_record_survives(self):
        with tempfile.TemporaryDirectory() as directory:
            state = DashboardState(pathlib.Path(directory))
            try:
                self.assertFalse(state.add_reading({"node_id": 143}))
                self.assertEqual(0, state.received)
                self.assertIsNone(state.output_path)
                _, record = parse_gateway_line(sample_line())
                self.assertTrue(state.add_reading(record))
                self.assertEqual(1, state.received)
                self.assertEqual(1, state.malformed)
            finally:
                state.close()

    def test_collector_retries_after_unexpected_processing_error(self):
        with tempfile.TemporaryDirectory() as directory:
            state = DashboardState(pathlib.Path(directory))
            collector = SerialCollector(state, "COM4", 115200)
            calls = []

            def read_port(*_args):
                calls.append(1)
                if len(calls) == 1:
                    raise KeyError(143)
                collector._stop.set()
                return False

            with mock.patch.object(collector, "available_ports", return_value=[{"device": "COM4"}]), \
                 mock.patch.object(collector, "_read_port", side_effect=read_port), \
                 mock.patch.object(collector, "_wait"), \
                 self.assertLogs("tools.gateway_dashboard", level="ERROR"):
                collector._run()
            self.assertEqual(2, len(calls))
            self.assertIn("KeyError", state.last_error)

    def test_parses_config_ack(self):
        self.assertEqual(
            {"node_id": 7, "request_id": 42, "mode": 1,
             "interval_ms": 3000, "status": 0},
            parse_config_ack("CFGACK,7,42,1,3000,0"),
        )
        self.assertIsNone(parse_config_ack("CFGACK,bad"))

    def test_parses_gear_ack(self):
        self.assertEqual(
            {"node_id": 7, "request_id": 42, "interval_ms": 500, "status": 0},
            parse_gear_ack("GEARACK,7,42,500,0"),
        )
        self.assertIsNone(parse_gear_ack("GEARACK,7,42,700,0"))

    def test_state_saves_utf8_csv_and_updates_latest(self):
        with tempfile.TemporaryDirectory() as directory:
            state = DashboardState(pathlib.Path(directory))
            _, record = parse_gateway_line(sample_line())
            state.add_reading(record)
            snapshot = state.snapshot(10)
            output_path = pathlib.Path(snapshot["status"]["output_file"])
            state.close()
            self.assertTrue(output_path.is_file())
            self.assertEqual(1, snapshot["status"]["received"])
            self.assertEqual(7, snapshot["nodes"][0]["node_id"])
            self.assertEqual(1000, snapshot["nodes"][0]["report_interval_ms"])
            self.assertEqual(900, snapshot["nodes"][0]["sample_uptime_ms"])
            self.assertEqual("risk", snapshot["configs"][6]["mode"])
            self.assertEqual("normal", snapshot["risks"][6]["level"])
            self.assertGreater(snapshot["channel"]["estimated_occupancy_pct"], 0)
            with output_path.open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.reader(file))
            self.assertEqual(["pc_time_iso", *GATEWAY_FIELDS], rows[0])
            self.assertEqual("7", rows[1][2])


if __name__ == "__main__":
    unittest.main()
