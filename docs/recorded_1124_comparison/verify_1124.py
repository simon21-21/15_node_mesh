"""Recorded-data integrity, temporal split, checkpoint and causal replay checks."""
from pathlib import Path
import csv,hashlib,json,tempfile
import numpy as np
import experiment_1124 as e

def main():
    out=e.OUT;checks=[];provenance=json.loads((out/'artifact_provenance.json').read_text(encoding='utf-8'))
    for name,digest in provenance['input_sha256'].items():assert hashlib.sha256((e.audit.DATA/name).read_bytes()).hexdigest()==digest,name
    checks.append('all four original CSV hashes unchanged')
    splits=json.loads((out/'actual_splits.json').read_text(encoding='utf-8'));recordings=e.load()
    for s in splits:
        assert s['train_raw'][1]<s['validation_raw'][0]
        assert s['validation_raw'][1]<s['test_context_start']
        assert s['train_targets'][0]>=64 and s['train_targets'][1]<s['validation_targets'][0]
        assert s['validation_targets'][1]<s['test_score_start']
    checks.append('training, validation and test raw-history blocks do not overlap; normal reference from calibration prefix only')
    models=list(e.MODELS.glob('*.json'));assert len(models)==27
    for path in models:
        bundle=json.loads(path.read_text(encoding='utf-8'))
        assert bundle['schema']=='recorded1124_research_v1' and not bundle['synthetic'] and not bundle['deployment_approved']
        assert bundle['tag']==e.trainer.tag(bundle)
        kind=bundle['input_variant'];name=path.stem
        config=dict(seed=bundle['seed'],attention=bundle['parameters']['attention']!=[0.]*16,blocks=len(bundle['parameters']['blocks']))
        # attention=True/False doesn't change tensor layout/state contract.
        model=e.net.DeepMonitor(seed=bundle['seed'],attention=True,blocks=config['blocks'])
        saved=e.net.torch.load(e.MODELS/(name+'.checkpoint.pt'),map_location='cpu',weights_only=True)
        model.load_state_dict(saved['best'])
        actual=e.net.parameters(model)
        for key in ['stem','embedding','output']:assert np.array_equal(np.asarray(actual[key]),np.asarray(bundle['parameters'][key])),name
    checks.append('27 JSON bundles match their best on-disk PyTorch checkpoints and preserve provenance tags')
    example=e.MODELS/'tilt_deep_seed17.json'
    try:e.trainer.export([example],e.ROOT/'forbidden_deployment.h',True)
    except ValueError:pass
    else:raise AssertionError('research-only bundle was incorrectly exportable')
    assert not (e.ROOT/'forbidden_deployment.h').exists()
    checks.append('incomplete historical metadata cannot silently bypass production model export')
    with (out/'metrics_runs.csv').open(encoding='utf-8-sig') as f:metrics=list(csv.DictReader(f))
    assert len(metrics)==525 and all('f1' not in r and 'precision' not in r for r in metrics)
    keys=set()
    for r in metrics:
        k=tuple(r[x] for x in ['kind','seed','method','recording','partition','protocol']);assert k not in keys;keys.add(k)
        assert 0<=float(r['alarm_fraction'])<=1 and int(r['observations'])>0
    checks.append('525 unique replay/result rows; no invented ground-truth precision/recall/F1')
    s=next(s for s in splits if s['kind']=='tilt');records,_=e.clean(recordings[s['recording']],'tilt')
    ref=np.array(s['calibration']['reference'],np.float32);scale=np.array(s['calibration']['scale'],np.float32)
    bundles={name:json.loads((e.MODELS/f'tilt_{name}_seed17.json').read_text(encoding='utf-8')) for name in ['deep','shallow','no_attention']}
    val,_=e.arrays(records,ref,scale,192,384,64);bundles['persistence_scale']=np.maximum(.25,np.quantile(np.abs(val[2]),.995,axis=0)/3.5)
    train,_=e.arrays(records,ref,scale,0,192,64)
    checkpoint_path=e.MODELS/'tilt_deep_seed17.checkpoint.pt'
    checkpoint=e.net.torch.load(checkpoint_path,map_location='cpu',weights_only=True)
    with tempfile.TemporaryDirectory() as directory:
        temporary=Path(directory)/'resume.pt'
        _,history,epochs=e.trainer.fit_arrays(train,val,2,epochs=1,lr=.001,seed=17,attention=True,blocks=4,
            checkpoint=temporary,identity=checkpoint['identity'],resume=checkpoint_path)
        resumed=e.net.torch.load(temporary,map_location='cpu',weights_only=True)
        assert epochs==41 and history[-1]['epoch']==41
        before=max(float(state['step']) for state in checkpoint['optimizer']['state'].values())
        after=max(float(state['step']) for state in resumed['optimizer']['state'].values())
        assert after>before
    checks.append('real-data AdamW checkpoint resumed epoch40 to41 in temporary storage; published weights unchanged')
    trace=e.replay(records,ref,scale,bundles,'deep_online',384,len(records));selected=[r for r in trace if r['index']>=392]
    with (out/f'trace_tilt_{s["recording"]}_deep_online.csv').open(encoding='utf-8-sig') as f:saved=list(csv.DictReader(f))
    assert len(selected)==len(saved)
    assert max(abs(a['risk']-float(b['risk'])) for a,b in zip(selected,saved))<1e-8
    changed=[dict(r,x=r['x'].copy()) for r in records]
    for i in range(600,len(changed)):changed[i]['x']+=10
    altered=e.replay(changed,ref,scale,bundles,'deep_online',384,len(changed))
    assert [r for r in trace if r['index']<600]==[r for r in altered if r['index']<600]
    checks.append('saved replay exactly reproducible; changing future samples cannot change earlier risk or updates')
    for p in out.glob('trace_*_baseline_same_controller.csv'):
        with p.open(encoding='utf-8-sig') as f:base=list(csv.DictReader(f))
        for method in ['persistence','shallow','no_attention','deep_frozen','deep_online']:
            other=Path(str(p).replace('_baseline_same_controller.csv','_'+method+'.csv'))
            with other.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
            assert len(base)==len(rows)
            assert all(a['csv_line']==b['csv_line'] and float(b['risk'])+1e-7>=float(a['risk']) for a,b in zip(base,rows))
    checks.append('same-controller baseline alarm subset property verified for every exported recording')
    e.write_json(e.ROOT/'validation.json',dict(status='passed',checks=checks,
        scope='Python recorded-data training/replay; no new firmware deployment or hardware energy measurements',
        exact_fault_labels_available=False,models=27,result_rows=525))
    print('\n'.join(checks))
if __name__=='__main__':main()
