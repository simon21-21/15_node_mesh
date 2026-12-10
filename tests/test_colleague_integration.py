"""The colleague's dataset feature must coexist with autonomous node sampling."""
import pathlib,tempfile,unittest
from tools.gateway_dashboard import DashboardState,SerialCollector,GATEWAY_FIELDS,parse_sampling_status
from tools.risk_analyzer import RiskAnalyzer
from tools.dataset_session import DatasetSession

ROOT=pathlib.Path(__file__).resolve().parents[1]
class ColleagueIntegrationTests(unittest.TestCase):
    def test_rule_labels_do_not_replace_sampling_or_send_remote_gears(self):
        with tempfile.TemporaryDirectory() as directory:
            state=DashboardState(pathlib.Path(directory));collector=SerialCollector(state,None,115200)
            analyzer=RiskAnalyzer(ROOT/'tools/risk_config.json',state.update_risk,
                record_callback=lambda record,label:state.dataset.add(record,label))
            state.dataset=DatasetSession(analyzer.config,GATEWAY_FIELDS)
            try:
                telemetry=parse_sampling_status('SCTRL,7,12000,0,2000000,2000,500,25,64,10,15,2')
                state.add_sampling_status(telemetry)
                for i in range(1,9):
                    record={field:0 for field in GATEWAY_FIELDS}
                    record.update(node_id=7,node_kind=4,valid_mask=57,sequence=i,sample_uptime_ms=i*1000,report_interval_ms=1000,
                        pc_time_iso='2026-12-10T12:00:%02d+08:00'%i,ambient_temp_c=23.,relative_humidity_pct=50.,leak_raw=0)
                    self.assertTrue(state.add_reading(record));analyzer._process_record(record)
                snapshot=state.snapshot(10)
                self.assertEqual(8,state.dataset.snapshot()['summary']['records'])
                self.assertEqual(2000,snapshot['sampling'][0]['applied_hz'])
                self.assertEqual('fixed',snapshot['configs'][6]['mode'])
                self.assertEqual('monitor_only',snapshot['risks'][6]['command_status'])
                self.assertIsNone(analyzer.gear_sender)
                self.assertTrue(collector._commands.empty())
                self.assertEqual({},analyzer.pending)
            finally:state.close();state.dataset.close()
if __name__=='__main__':unittest.main()
