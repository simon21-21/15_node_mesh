"""Offline policy and attribution regressions. No serial access."""
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import MagicMock, patch
from uav_flight_stack.src.cave_lora_uav.scripts.hover_seg_uploader import PersistentUploadQueue
import unittest

from tools.sensor_fusion import fuse_modalities
from tools.visual_inspection import InspectionCoordinator, VisualSamplingPolicy, poll_bounds_ms


class Methods(unittest.TestCase):
    def test_discrete_robust_optimum_and_sensors(self):
        policy = VisualSamplingPolicy()
        for node, names in [(1, ['vibration','distance']), (5, ['vibration','inclination']),
                            (12, ['vibration']), (14, ['vibration','distance'])]:
            for positive in (False, True):
                r = policy.evaluate(node_id=node, defect_detected=positive, confidence=.85,
                                    crack_ratio=.02 if positive else 0, peeling_ratio=0)
                self.assertEqual(list(r['poll_bounds_ms']), names)
                lo, hi = r['risk_bounds']
                self.assertLessEqual(lo, r['posterior_risk'])
                self.assertGreaterEqual(hi, r['posterior_risk'])
                costs = {d:sum(60/ms+.0008*hi*ms for ms in poll_bounds_ms(d,names).values())
                         for d in (range(55,101) if positive else range(20,61))}
                self.assertAlmostEqual(costs[r['demand_percent']],min(costs.values()),places=6)
        self.assertEqual(poll_bounds_ms(75,['vibration','distance']),{'vibration':296,'distance':281})

    def test_proxy_and_invalid_frames(self):
        args = dict(defect_detected=True, crack_ratio=.01, peeling_ratio=0, confidence_source="area_proxy")
        p = VisualSamplingPolicy()
        self.assertEqual(p.evaluate(**args, confidence=.8), p.evaluate(**args, confidence=.97))
        for v in (float('nan'), -1, 1.01):
            with self.assertRaises(ValueError):
                p.evaluate(**args, confidence=v)
        with self.assertRaises(ValueError):
            p.evaluate(defect_detected=False, crack_ratio=.01, peeling_ratio=0, confidence=.9)

    def test_clear_cannot_cancel_boost_or_use_missing_evidence(self):
        sent=[]
        prior=[.5]
        c=InspectionCoordinator(lambda *cmd:sent.append(cmd),lambda:True,clock=lambda:1,
                                wall_clock=lambda:100,risk_provider=lambda _:prior[0])
        def frame(i,positive=False):
            return dict(connected=True,target_node_id=14,hover_confirmed=True,
                        pose=dict(valid=True,x=3,y=-1.1,age_sec=.1),
                        segmentation=dict(online=True,frame=i,timestamp=96+i*.25,
                                          defect_detected=positive,crack_ratio=.01 if positive else 0,
                                          peeling_ratio=0,confidence=.9))
        for i,key in enumerate(['confidence','peeling_ratio','crack_ratio']):
            msg=frame(i)
            del msg['segmentation'][key]
            c.consume(msg)
        prior[0]=None
        c.consume(frame(4))
        prior[0]=.94
        c.consume(frame(5))
        prior[0]=.5
        c.consume(dict(frame(6),target_node_id=11))
        self.assertFalse(sent)
        c.consume(frame(7,True))
        c.consume(frame(8))
        self.assertEqual(len(sent),1)
        self.assertEqual(sent[0][2],7)

    def test_shapley_and_cross_runtime_parity(self):
        cases=[{},dict(vision=.8),dict(fault=.85,vibration=.05),
               dict(inclination=.8,vision=.85,vibration=.05),
               dict(inclination=1,vision=.35),dict(water=.7,environment=.6,vibration=.4)]
        root=Path(__file__).resolve().parents[1]
        js="""import {fuseModalitiesDST as f} from './cave_monitor/dist/spatial-synergy.js';
        console.log(JSON.stringify(JSON.parse(process.argv[1]).map(c=>
        f(Object.entries(c).map(([modality,risk])=>({modality,risk}))))));"""
        actual=json.loads(subprocess.check_output(['node','--input-type=module','-e',js,json.dumps(cases)],cwd=root))
        for c,j in zip(cases,actual):
            f=fuse_modalities(c)
            self.assertAlmostEqual(sum(f['shapley'].values()),f['dst_belief'],places=5)
            self.assertEqual(j['synergyState'], f['synergy_state'])
            self.assertAlmostEqual(j['dstBelief'],f['dst_belief'])
            for k,v in f['shapley'].items():
                self.assertAlmostEqual(j['shapley'][k], v,places=5)
        self.assertEqual(actual[1]['synergyState'],'single_modal')
        self.assertLess(actual[3]['shapley']['vibration'],0)
        self.assertEqual(actual[4]['synergyState'],'discordant')


    def test_delayed_queue_does_not_retimestamp_captures(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)
            image = path / "capture.jpg"
            image.write_bytes(b"sample")
            queue = PersistentUploadQueue(path / "queue.json", "http://localhost")
            capture = dict(id="a", frame=9, nodeId=14, pose_valid=True, timestamp=100,
                           position={"x":3,"y":-1}, simulated=False, confidence=.9,
                           crack_ratio=.01, peeling_ratio=0)
            for data in (capture, dict(capture,id="b",simulated=True,pose_valid=False)):
                queue.enqueue(data,image)
            response = MagicMock()
            response.__enter__.return_value.status = 200
            with patch("urllib.request.urlopen",return_value=response) as http:
                self.assertEqual(queue.flush_once(),2)
                packets = [json.loads(call.args[0].data) for call in http.call_args_list]
                self.assertEqual(len(packets),3)
                self.assertEqual(packets[1]["segmentation"]["timestamp"],100)
                self.assertGreater(packets[1]["pose"]["age_sec"],5)
                self.assertTrue(packets[-1]["simulated"])
