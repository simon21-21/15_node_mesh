"""Integration checks for transport, gateway contract, and evidence uploads."""
import sys,unittest,threading,json,urllib.request,urllib.error,tempfile,time,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
class Upstream(server.SimpleHTTPRequestHandler):
 def do_GET(self):
  data=json.dumps({'status':{'connected':True},'risks':[{'node_id':6,'score':88.5,'updated_at':time.time()}]}).encode()
  self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
 def log_message(self,*args):pass
class Integration(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  task_root=Path(__file__).resolve().parents[1]/'runtime';task_root.mkdir(exist_ok=True)
  cls.temp=tempfile.TemporaryDirectory(dir=task_root);assert Path(cls.temp.name).resolve().is_relative_to(task_root.resolve());server.ROOT=Path(cls.temp.name);(server.ROOT/'dist').mkdir()
  (server.ROOT/'dist/index.html').write_text('CAVE')
  cls.up=server.ThreadingHTTPServer(('127.0.0.1',0),Upstream);threading.Thread(target=cls.up.serve_forever,daemon=True).start()
  cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);cls.http.gateway='http://127.0.0.1:'+str(cls.up.server_port);threading.Thread(target=cls.http.serve_forever,daemon=True).start()
  cls.base='http://127.0.0.1:'+str(cls.http.server_port)
 @classmethod
 def tearDownClass(cls):
  cls.http.shutdown();cls.http.server_close();cls.up.shutdown();cls.up.server_close();cls.temp.cleanup()
 def call(self,path,body=None,ctype='application/json'):
  req=urllib.request.Request(self.base+path,data=body,headers={'Content-Type':ctype})
  try:
   with urllib.request.urlopen(req,timeout=4) as r:return r.status,json.loads(r.read())
  except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
 def test_dataset0_download(self):
  folder=server.ROOT/'data/Dataset0';folder.mkdir(parents=True,exist_ok=True)
  (folder/'features_60s.csv.gz').write_bytes(b'dataset-fixture')
  with urllib.request.urlopen(self.base+'/api/dataset0/download?file=features_60s.csv.gz',timeout=4) as response:
   self.assertEqual(response.read(),b'dataset-fixture');self.assertEqual(response.headers['Content-Type'],'application/gzip')
  status,p=self.call('/api/dataset0/download?file=../server.py');self.assertEqual(status,400)
 def test_gateway_contract(self):
  status,p=self.call('/api/live');self.assertEqual(status,200);self.assertEqual(p['risks'][0]['score'],88.5)
 def test_public_gateway_rejected(self):
  status,p=self.call('/api/live?gateway=http://8.8.8.8');self.assertEqual(status,503)
 def test_bad_evidence_rejected(self):
  status,p=self.call('/api/evidence',json.dumps({'nodeId':999,'url':'x'}).encode());self.assertEqual(status,400)
 def test_evidence_and_recording(self):
  fixture=Path(__file__).resolve().parents[1]/'dist/assets/inspection-1.jpg'
  status,p=self.call('/api/evidence',json.dumps({'nodeId':6,'image_base64':base64.b64encode(fixture.read_bytes()).decode(),'simulated':True}).encode());self.assertEqual(status,201);self.assertTrue(p['simulated']);self.assertTrue(p['url'].startswith('/evidence-files/'))
  status,p=self.call('/api/evidence');self.assertEqual(len(p['events']),1)
  status,p=self.call('/api/recording?name=cave-inspection-demo.webm',b'transport-fixture','video/webm');self.assertEqual(status,200);self.assertEqual((server.ROOT/'recordings/cave-inspection-demo.webm').read_bytes(),b'transport-fixture')
 def test_uav_push_and_cgnat_validation(self):
  self.assertEqual(server._validate_private_http('http://100.78.101.166:8090','UAV'),'http://100.78.101.166:8090')
  with self.assertRaises(ValueError):
   server._validate_private_http('http://8.8.8.8:8090','UAV')
  fixture=Path(__file__).resolve().parents[1]/'dist/assets/inspection-1.jpg'
  payload={'pose':{'valid':True,'x':1.5,'y':-0.8,'z':1.2,'yaw':0.3},'segmentation':{'online':True,'defect_detected':True,'defect_cn':'裂缝','crack_ratio':0.04,'peeling_ratio':0.01},'image_base64':base64.b64encode(fixture.read_bytes()).decode()}
  status,p=self.call('/api/uav/telemetry',json.dumps(payload).encode());self.assertEqual(status,200);self.assertTrue(p['ok'])
  status,p=self.call('/api/uav/telemetry');self.assertEqual(status,200);self.assertTrue(p['connected']);self.assertAlmostEqual(p['pose']['x'],1.5);self.assertEqual(len(p['trajectory']),1)
  status,p=self.call('/api/uav/reset_trajectory',b'{}');self.assertEqual(status,200)
if __name__=='__main__':unittest.main()
