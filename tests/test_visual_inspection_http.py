"""Real local HTTP pipeline; UART/radio acknowledgements are explicit fixtures."""
import importlib.util,json,pathlib,tempfile,threading,time,unittest,urllib.request,urllib.error
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from tools.gateway_dashboard import DashboardState,DashboardServer,SerialCollector,parse_inspection_status
from tools.visual_inspection import InspectionCoordinator

ROOT=pathlib.Path(__file__).resolve().parents[1]

class VisualHttpTests(unittest.TestCase):
    def test_background_poll_to_nearest_command_confirmation_and_cave_proxy(self):
        with tempfile.TemporaryDirectory() as directory:
            node_map=pathlib.Path(directory)/'nodes.json'
            node_map.write_text(json.dumps({'nodes':[{'id':1,'x':0,'y':0},{'id':4,'x':10,'y':0}]}))
            class UAV(BaseHTTPRequestHandler):
                frame=0
                def log_message(self,*args):pass
                def do_GET(self):
                    type(self).frame+=1
                    payload={'connected':True,'pose':{'valid':True,'x':9,'y':0,'age_sec':.01},'segmentation':{
                        'online':True,'frame':type(self).frame,'timestamp':time.time(),'defect_detected':True,
                        'crack_ratio':.01,'peeling_ratio':0,'confidence':.95,'defect_cn':'Crack'}}
                    body=json.dumps(payload).encode();self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            uav=ThreadingHTTPServer(('127.0.0.1',0),UAV);threading.Thread(target=uav.serve_forever,daemon=True).start()
            state=DashboardState(pathlib.Path(directory));state.set_connection('fixture',connected=True,port='FIXTURE')
            collector=SerialCollector(state,None,115200);commands=[]
            def sender(node,request,mask,demand,seconds,deadline):
                collector.send_inspection(node,request,mask,demand,seconds,deadline)
                command=collector._commands.get_nowait()[0];commands.append(command)
                # The physical node/radio is not connected in this test.
                state.inspection.acknowledge(parse_inspection_status(f'IACK,{node},{request},0,{seconds},{mask},{demand}'))
            state.inspection=InspectionCoordinator(sender,lambda:state.connected,node_map=node_map,
                uav_url=f'http://127.0.0.1:{uav.server_port}',enabled=False)
            dashboard=DashboardServer(('127.0.0.1',0),state,collector,ROOT/'tools/gateway_dashboard')
            threading.Thread(target=dashboard.serve_forever,daemon=True).start()
            spec=importlib.util.spec_from_file_location('vision_cave_server',ROOT/'cave_monitor/server.py')
            cave_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(cave_module)
            cave=ThreadingHTTPServer(('127.0.0.1',0),cave_module.Handler);cave.gateway=f'http://127.0.0.1:{dashboard.server_port}'
            threading.Thread(target=cave.serve_forever,daemon=True).start()
            base=f'http://127.0.0.1:{cave.server_port}'
            def call(path,body=None):
                request=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,
                    headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(request,timeout=3) as response:return json.load(response)
            try:
                self.assertFalse(call('/api/inspection')['enabled'])
                call('/api/inspection/source',{'enabled':True,'uav_url':f'http://127.0.0.1:{uav.server_port}'})
                state.inspection.start() # no browser request is needed after configuration
                for _ in range(40):
                    result=state.inspection.snapshot()
                    if result['nodes']:break
                    time.sleep(.1)
                self.assertEqual(4,result['nodes'][0]['node_id']);self.assertEqual('applied',result['nodes'][0]['status'])
                self.assertTrue(commands[0].startswith('INSPECT,4,60,7,100,'))
                self.assertEqual('applied',call('/api/inspection')['nodes'][0]['status'])
                self.assertEqual('fixed',state.snapshot(1)['configs'][3]['mode'])
                call('/api/inspection/source',{'enabled':False})
                self.assertTrue(commands[-1].startswith('INSPECT,4,0,7,100,'))
                self.assertEqual('expired',call('/api/inspection')['nodes'][0]['status'])
                # Push-only mode also operates without browser polling / pull connectivity.
                call('/api/inspection/source',{'enabled':True})
                old_count=len(commands)
                for index in range(3):
                    call('/api/uav/telemetry',{'connected':True,'pose':{'valid':True,'x':9,'y':0,'z':1,'age_sec':.01},
                        'segmentation':{'online':True,'frame':1000+index,'timestamp':time.time(),
                        'defect_detected':True,'crack_ratio':.01,'peeling_ratio':0,'confidence':.95}})
                self.assertEqual(old_count+1,len(commands))
                self.assertTrue(commands[-1].startswith('INSPECT,4,60,7,100,'))
                self.assertEqual('applied',call('/api/inspection')['nodes'][0]['status'])
                for endpoint in ['/','/app.js','/styles.css']:
                    with urllib.request.urlopen(f'http://127.0.0.1:{dashboard.server_port}'+endpoint) as r:self.assertTrue(r.read())
            finally:
                state.inspection.stop();cave.shutdown();cave.server_close();dashboard.shutdown();dashboard.server_close();uav.shutdown();uav.server_close();state.close()

if __name__=='__main__':unittest.main()
