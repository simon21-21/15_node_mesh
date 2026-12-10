import csv,importlib.util,json,math,pathlib,tempfile,unittest,copy
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('train_monitor',ROOT/'tools/train_monitor.py')
trainer=importlib.util.module_from_spec(spec);spec.loader.exec_module(trainer)

def fixture(root):
    sessions=[]
    for n,split in enumerate(('train','validation','test')):
        path=root/(split+'.csv');side=root/(split+'_sampling.csv')
        with path.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=['node_id','sample_uptime_ms','valid_mask','distance_mm']);writer.writeheader()
            for t in range(240):writer.writerow(dict(node_id=1,sample_uptime_ms=t*1000,valid_mask=2,distance_mm=1000+4*math.sin((t+n*3)*.07)))
        with side.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=['node_id','node_uptime_ms','sensor_id','flags','applied_setting']);writer.writeheader()
            for t in range(0,240,15):writer.writerow(dict(node_id=1,node_uptime_ms=t*1000,sensor_id=1,flags=139,applied_setting=0))
        sessions.append(dict(id=split,split=split,normal=True,configuration_stable=True,csv=path.name,sampling_csv=side.name))
    manifest=root/'manifest.json'
    manifest.write_text(json.dumps(dict(verified=True,synthetic=True,provenance='synthetic unit fixture only',node=1,sensor=1,sessions=sessions)),encoding='utf-8')
    return manifest

class LongTermTrainingTests(unittest.TestCase):
    def test_unreviewed_manifest_is_rejected_before_opening_files(self):
        with self.assertRaisesRegex(ValueError,'verified'):
            trainer.load_sessions(ROOT/'training/manifest.example.json')
    def test_synthetic_opt_in_and_no_deployment(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root)
            with self.assertRaisesRegex(ValueError,'Synthetic'):trainer.load_sessions(manifest)
            result=trainer.train(manifest,root/'bundle.json',epochs=2,allow_synthetic=True)
            self.assertTrue(result['synthetic']);self.assertEqual(2,result['epochs'])
            self.assertGreater(result['test']['transitions'],32)
            self.assertTrue(math.isfinite(result['test']['normalized_delta_mae']))
            self.assertNotEqual(result['parameters']['stem'],trainer.net.parameters(trainer.net.DeepMonitor())['stem'])
            with self.assertRaisesRegex(ValueError,'Synthetic'):trainer.export([root/'bundle.json'],root/'Trained.h',True)
    def test_training_checkpoint_resumes_and_checks_data_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root);out=root/'bundle.json'
            trainer.train(manifest,out,epochs=1,allow_synthetic=True)
            result=trainer.train(manifest,out,epochs=1,allow_synthetic=True,resume=str(out)+'.checkpoint.pt')
            self.assertEqual(2,result['epochs'])
            (root/'test.csv').write_text((root/'test.csv').read_text().replace('1000.837','1001.837')+'\n')
            with self.assertRaises(ValueError):trainer.train(manifest,out,epochs=1,allow_synthetic=True,resume=str(out)+'.checkpoint.pt')
    def test_duplicate_recordings_cannot_leak_between_splits(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root)
            s=json.loads(manifest.read_text());s['sessions'][1]['csv']=s['sessions'][0]['csv'];manifest.write_text(json.dumps(s))
            with self.assertRaisesRegex(ValueError,'Same CSV'):trainer.load_sessions(manifest,True)
    def test_resume_preserves_adam_optimizer_numerically(self):
        import torch
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root)
            trainer.train(manifest,root/'continuous.json',epochs=2,allow_synthetic=True)
            trainer.train(manifest,root/'resumed.json',epochs=1,allow_synthetic=True)
            trainer.train(manifest,root/'resumed.json',epochs=1,allow_synthetic=True,resume=root/'resumed.json.checkpoint.pt')
            a=torch.load(root/'continuous.json.checkpoint.pt',weights_only=True)
            b=torch.load(root/'resumed.json.checkpoint.pt',weights_only=True)
            for name in a['state']:self.assertTrue(torch.equal(a['state'][name],b['state'][name]),name)
    def test_short_stable_session_is_usable_without_64_frames(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root)
            for split in ['train','validation','test']:
                path=root/(split+'.csv');path.write_text('\n'.join(path.read_text().splitlines()[:41])+'\n')
            result=trainer.train(manifest,root/'short.json',epochs=1,allow_synthetic=True)
            self.assertEqual(result['test']['transitions'],33)
            self.assertEqual(result['architecture']['history_reset_augmentation'],[8,64])
    def test_encoder_gradient_matches_finite_difference(self):
        import numpy as np
        import torch
        model=trainer.net.DeepMonitor().double()
        with torch.no_grad():
            model.output.weight.fill_(.1);model.stem.bias.fill_(.5)
        window=torch.full((1,64,15),.2,dtype=torch.float64);length=torch.tensor([64])
        model(window,length)[0,0].backward()
        actual=float(model.stem.weight.grad[0,0,0]);epsilon=1e-5
        with torch.no_grad():
            model.stem.weight[0,0,0]+=epsilon;plus=float(model(window,length)[0,0])
            model.stem.weight[0,0,0]-=2*epsilon;minus=float(model(window,length)[0,0])
        self.assertAlmostEqual(actual,(plus-minus)/(2*epsilon),places=6)
    def test_causal_features_do_not_include_target(self):
        import numpy as np
        points=[(i,[float(i)/20]) for i in range(20)]
        a=list(trainer.net.examples(points,np.array([0]),np.array([1])))
        points[-1]=(19,[9.])
        b=list(trainer.net.examples(points,np.array([0]),np.array([1])))
        self.assertTrue(np.array_equal(a[-1][0],b[-1][0]));self.assertFalse(np.array_equal(a[-1][2],b[-1][2]))
    def test_numpy_torch_parity_and_attention_mask(self):
        import numpy as np
        import torch
        model=trainer.net.DeepMonitor();p=trainer.net.as_numpy(trainer.net.parameters(model))
        rng=np.random.default_rng(10)
        for count in (1,8,32,64):
            window=rng.normal(0,.2,(64,15)).astype(np.float32);window[:-count]=0
            with torch.no_grad():h,attention=model.encode(torch.from_numpy(window[None]),torch.tensor([count]))
            expected=trainer.net.numpy_encode(p,window,count)[1:]
            self.assertLess(float(np.max(np.abs(h.numpy()[0]-expected))),2e-6)
            self.assertAlmostEqual(float(attention.sum()),1.,places=6)
            if count<64:self.assertEqual(float(attention[0,:-count].abs().sum()),0.)
    def test_network_depth_and_all_blocks_receive_gradients(self):
        import torch
        model=trainer.net.DeepMonitor()
        with torch.no_grad():model.output.weight.fill_(.1)
        y=model(torch.randn(2,64,15),torch.tensor([64,64]));y.square().mean().backward()
        self.assertEqual(trainer.net.complexity()['convolution_layers'],17)
        for block in model.blocks:self.assertGreater(float(block.depth1.weight.grad.abs().sum()),0.)
    def test_vibration_frequency_schema_and_status_alignment(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root);s=json.loads(manifest.read_text());s['sensor']=0
            for n,session in enumerate(s['sessions']):
                fields=['node_id','sample_uptime_ms','valid_mask']+[f'{prefix}_{axis}_{unit}' for prefix,unit in [('vel','mm_s'),('disp','um'),('freq','hz')] for axis in 'xyz']
                with (root/session['csv']).open('w',newline='') as stream:
                    writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
                    for t in range(240):
                        row=dict(node_id=1,sample_uptime_ms=t*1000,valid_mask=1)
                        for axis in 'xyz':
                            row['vel_'+axis+'_mm_s']=.5+.005*math.sin(t*.1+n)
                            row['disp_'+axis+'_um']=5+.1*math.sin(t*.1+n)
                            row['freq_'+axis+'_hz']=20+.2*math.sin(t*.1+n)
                        writer.writerow(row)
                with (root/session['sampling_csv']).open('w',newline='') as stream:
                    writer=csv.DictWriter(stream,fieldnames=['node_id','node_uptime_ms','sensor_id','flags','applied_setting']);writer.writeheader()
                    for t in range(0,240,15):writer.writerow(dict(node_id=1,node_uptime_ms=t*1000,sensor_id=0,flags=15,applied_setting=7))
            manifest.write_text(json.dumps(s))
            result=trainer.train(manifest,root/'vibration.json',epochs=1,allow_synthetic=True)
            self.assertEqual(7,result['dimensions']);self.assertAlmostEqual(20,result['reference'][6],delta=.3)
            self.assertGreater(result['test']['transitions'],100)
    def test_missing_configuration_review_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);manifest=fixture(root);s=json.loads(manifest.read_text())
            s['sessions'][0]['configuration_stable']=False;manifest.write_text(json.dumps(s))
            with self.assertRaisesRegex(ValueError,'configuration'):trainer.load_sessions(manifest,True)

if __name__=='__main__':unittest.main()
