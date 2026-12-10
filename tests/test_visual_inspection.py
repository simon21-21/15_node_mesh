import copy,json,pathlib,tempfile,unittest
from tools.visual_inspection import InspectionCoordinator,private_http_url
from tools.gateway_dashboard import parse_inspection_status,DashboardState,SerialCollector

class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        p=pathlib.Path(self.temp.name)/'nodes.json';p.write_text(json.dumps({'nodes':[{'id':1,'x':0,'y':0},{'id':4,'x':10,'y':0}]}))
        self.now=100.;self.sent=[];self.connected=True
        self.c=InspectionCoordinator(lambda *args:self.sent.append(args),lambda:self.connected,node_map=p,
           clock=lambda:self.now,wall_clock=lambda:1000+self.now)
    def frame(self,number=1,x=9):
        return {'connected':True,'pose':{'valid':True,'x':x,'y':0,'age_sec':.1},
                'segmentation':{'online':True,'frame':number,'timestamp':1000+self.now,
                 'defect_detected':True,'crack_ratio':.01,'peeling_ratio':0,'confidence':.9,'defect_cn':'裂缝'}}
    def confirm(self,x=9,start=1):
        for n in range(start,start+3):
            self.c.consume(self.frame(n,x));self.now+=.5
    def ack(self,remaining=60,kind='ack',status=0):
        st=self.c.nodes_state[4]
        return {'kind':kind,'node_id':4,'request_id':st['request_id'],'status':status,'remaining_seconds':remaining,'sensor_mask':7,'demand_percent':100}
    def test_nearest_confirmation_and_ack_are_distinct(self):
        self.confirm();self.assertEqual(1,len(self.sent));self.assertEqual(4,self.sent[0][0])
        self.assertEqual('waiting_ack',self.c.snapshot()['nodes'][0]['status'])
        self.c.acknowledge(self.ack());self.assertEqual('applied',self.c.snapshot()['nodes'][0]['status'])
    def test_repeated_and_out_of_order_frames_do_not_confirm(self):
        a=self.frame();self.c.consume(a)
        for _ in range(10):self.c.consume(a)
        self.assertEqual(1,self.c.count);self.assertFalse(self.sent)
        self.now+=.5;self.c.consume(self.frame(1));self.assertEqual(1,self.c.count)
        a=self.frame(2);a['segmentation']['timestamp']-=2;self.c.consume(a)
        self.assertEqual(0,self.c.count);self.assertFalse(self.sent)
    def test_invalid_or_simulated_evidence_never_sends(self):
        for path,value in [('simulated',True),('pose.valid',False),('pose.stale',True),('pose.age_sec',9),
           ('pose.x',float('nan')),('segmentation.timestamp',0),('segmentation.confidence',.3),
           ('segmentation.online',False),('segmentation.crack_ratio',0),('segmentation.simulated',True),
           ('segmentation.frame',None),('pose',[1]),('segmentation',[1])]:
            with self.subTest(path=path):
                for n in range(3):
                    a=self.frame(n);keys=path.split('.');obj=a
                    for k in keys[:-1]:obj=obj[k]
                    obj[keys[-1]]=value;self.c.consume(a);self.now+=.5
                self.assertFalse(self.sent)
    def test_renew_and_local_expiry(self):
        self.confirm();self.c.acknowledge(self.ack());request=self.sent[-1][1]
        self.now+=20;self.confirm(start=10);self.assertEqual(1,len(self.sent))
        self.now+=12;self.confirm(start=20);self.assertEqual(2,len(self.sent));self.assertNotEqual(request,self.sent[-1][1])
        self.c.acknowledge(self.ack());self.now+=61;self.c.maintain()
        self.assertEqual('expired',self.c.snapshot()['nodes'][0]['status'])
    def test_retry_same_id_timeout_and_stale_ack(self):
        self.confirm();first=self.sent[0]
        for _ in range(4):self.now+=2;self.c.maintain()
        self.assertEqual(3,len(self.sent));self.assertTrue(all(x[1]==first[1] for x in self.sent))
        self.assertEqual('timeout',self.c.snapshot()['nodes'][0]['status'])
        a=self.ack();a['request_id']+=1;self.c.acknowledge(a)
        self.assertEqual('timeout',self.c.snapshot()['nodes'][0]['status'])
    def test_disable_releases_and_unconfirmed_expires(self):
        self.confirm();self.c.acknowledge(self.ack());self.now+=13;self.c.maintain()
        self.assertEqual('unconfirmed',self.c.snapshot()['nodes'][0]['status'])
        self.c.configure(enabled=False);self.assertEqual(0,self.sent[-1][4]);self.assertFalse(self.c.enabled)
        self.assertEqual('waiting_ack',self.c.nodes_state[4]['status'])
    def test_no_gateway_or_wrong_ack_policy_cannot_claim_applied(self):
        self.connected=False;self.confirm();self.assertFalse(self.sent)
        self.connected=True;self.confirm(start=10);a=self.ack();a['sensor_mask']=1;self.c.acknowledge(a)
        self.assertEqual('waiting_ack',self.c.nodes_state[4]['status'])
    def test_parser_and_private_url_validation(self):
        a=parse_inspection_status('IACK,4,123,0,60,7,100');self.assertEqual(60,a['remaining_seconds'])
        self.assertEqual('status',parse_inspection_status('ISTATE,4,12000,123,0,7,100')['kind'])
        for line in ['IACK,4,123,0,999,7,100','IACK,0,1,0,60,7,100','IACK,4,1,0,60,8,100','ISTATE,4,-1,1,60,7,100']:
            self.assertIsNone(parse_inspection_status(line))
        for url in ['http://8.8.8.8:8090','https://127.0.0.1','http://127.0.0.1/x','http://user@127.0.0.1']:
            with self.assertRaises(ValueError):private_http_url(url)
    def test_queued_command_has_expiry_and_connection_generation(self):
        state=DashboardState(pathlib.Path(self.temp.name));collector=SerialCollector(state,None,115200)
        collector.send_inspection(4,99,7,100,60,106)
        command,deadline,generation=collector._commands.get_nowait()
        self.assertEqual('INSPECT,4,60,7,100,99\n',command);self.assertEqual(106,deadline)
        collector.disconnect();self.assertNotEqual(generation,collector._configuration()[2])

if __name__=='__main__':unittest.main()
