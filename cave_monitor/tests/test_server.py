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
  cls.temp=tempfile.TemporaryDirectory();server.ROOT=Path(cls.temp.name);(server.ROOT/'dist').mkdir()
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
if __name__=='__main__':unittest.main()
