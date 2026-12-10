"""Check known injection labels and recompute demo metrics independently."""
from pathlib import Path
import csv,hashlib,json,math
import numpy as np
import run_demo as demo
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results_v2'
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def close(a,b):assert math.isclose(float(a),float(b),rel_tol=1e-8,abs_tol=1e-8),(a,b)
def main():
    protocol=json.loads((OUT/'protocol.json').read_text(encoding='utf-8'))
    for name,digest in protocol['source_sha256'].items():assert demo.sha(demo.PROJECT/name)==digest
    manifest=json.loads((OUT/'frozen_labels_manifest.json').read_text(encoding='utf-8'))
    for r in manifest:assert demo.sha(OUT/r['file'])==r['sha256']
    events=json.loads((OUT/'injected_events.json').read_text(encoding='utf-8'))
    metrics=read(OUT/'metrics_runs.csv');summary=read(OUT/'summary.csv')
    assert len(metrics)==40 and len(summary)==8 and len(list(OUT.glob('trace_*.csv')))==40 and len(manifest)==10
    total=0
    for suite in ['level','temporal']:
        for seed in demo.SEEDS:
            data=read(OUT/f'condition_{suite}_s{seed}.csv');ev=[e for e in events if e['scenario']==suite and e['seed']==seed]
            assert len(data)==12000 and len(ev)==6
            truth=[]
            for row in data:
                t=float(row['t_s']);known=any(e['start']<=t<e['end'] for e in ev)
                assert int(row['injected_anomaly'])==known
                assert row['synthetic_teaching_only']=='1' and row['label_source']=='scripted_injection'
                assert math.isfinite(float(row['distance_mm']))
                truth.append(known)
            for schedule in ['common','adaptive']:
                for method in demo.METHODS:
                    trace=read(OUT/f'trace_{suite}_{schedule}_s{seed}_{method}.csv')
                    pred=[False]*len(truth)
                    for i,r in enumerate(trace):
                        index=int(r['index']);end=int(trace[i+1]['index']) if i+1<len(trace) else len(truth)
                        close(r['t'],index*.05);assert 0<=index<end<=len(truth)
                        if schedule=='common':close(r['interval_s'],1)
                        if i:
                            due=float(trace[i-1]['t'])+float(trace[i-1]['interval_s'])
                            assert due-1e-8<=float(r['t'])<due+.05+1e-8
                        pred[index:end]=[r['alarm']=='True']*(end-index)
                    tp=sum(a and b for a,b in zip(truth,pred));fp=sum(not a and b for a,b in zip(truth,pred))
                    fn=sum(a and not b for a,b in zip(truth,pred));tn=len(truth)-tp-fp-fn
                    p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
                    result=next(m for m in metrics if (m['scenario'],m['schedule'],int(m['seed']),m['method'])==(suite,schedule,seed,method))
                    for k,v in dict(tp=tp,fp=fp,fn=fn,tn=tn,precision=p,recall=r,f1=2*p*r/(p+r) if p+r else 0,reads=len(trace)).items():close(result[k],v)
                    total+=len(trace)
    for row in summary:
        group=[r for r in metrics if all(r[k]==row[k] for k in ['scenario','schedule','method'])]
        assert len(group)==5
        for key in ['precision','recall','f1','reads']:
            close(row[key],sum(float(r[key]) for r in group)/5)
    # Replace every test label with zero and replay representative inputs.
    # Detector traces must stay identical: ground truth never enters inference/control.
    bundle=json.loads((demo.PROJECT/'docs/deep_model_comparison/results/synthetic_s1_deep.json').read_text(encoding='utf-8'))
    ref=np.array(bundle['reference']);scale=np.array(bundle['scale'])
    bundles={'deep':bundle,'persistence_scale':[1.]}
    mapping={'fixed_threshold':'fixed_hysteresis','deep':'deep_frozen'}
    for suite in ['level','temporal']:
        t,x,y,e=demo.bench.signal(1,201,suite)
        for schedule in ['common','adaptive']:
            for method in demo.METHODS:
                replay=demo.bench.replay(1,(t,x,np.zeros_like(y),[]),bundles,mapping[method],protocol['configs'][schedule][method],schedule)
                original=read(OUT/f'trace_{suite}_{schedule}_s201_{method}.csv')
                assert len(replay)==len(original)
                for a,b in zip(replay,original):
                    for key in a:
                        if isinstance(a[key],bool):assert str(a[key])==b[key]
                        else:close(a[key],b[key])
    for p in ROOT.glob('*.py'):compile(p.read_text(encoding='utf-8'),str(p),'exec')
    registry=json.loads((ROOT/'file_anomaly_manifest.json').read_text(encoding='utf-8'))['files']
    inventory=json.loads((ROOT/'recording_inventory.json').read_text(encoding='utf-8'))['records']
    expected={'sensor_mesh_20261113_162647.csv':[2],'sensor_mesh_20261123_152738.csv':[4,11,13],'sensor_mesh_20261124_154616.csv':[4],'sensor_mesh_20261124_160655.csv':[4]}
    assert len(registry)==4
    for r in registry:
        assert demo.sha(demo.PROJECT/'data/1124'/r['file'])==r['sha256']
        assert r['observed_nodes']==expected[r['file']]
        assert r['user_constraint_single_type'] and (r['proposed_type'] is None or isinstance(r['proposed_type'],str))
        assert r['confirmed_type'] is None and not r['scoring_approved'] and not r['confirmed_intervals_pc']
    n11=next(r for r in inventory if r['node']==11)
    assert 'inclination' not in n11['sensors'] and {'temperature','humidity'}.issubset(n11['sensors'])
    n2=next(r for r in inventory if r['node']==2)
    assert n2['sensors']['distance']['fields']['distance_mm']['invalid_values']==705
    result=dict(status='passed',synthetic_teaching_only=True,runs=40,conditions=10,metric_rows=40,summary_rows=8,verified_reads=total,
        checks=['model/generator/runtime SHA256 unchanged','all frozen data/label hashes unchanged','labels equal predefined injection intervals at every grid point',
            '40 traces respect causal grid and schedules','confusion matrices and P/R/F1 independently recomputed','five-seed means recomputed',
            '8 representative traces identical after replacing all labels with zeros','Python sources compile',
            'all four real CSV hashes and observed node lists verified','one proposed type at most per real file; no guessed fault truth used for scoring',
            'node11 temperature/humidity not interpreted as angles; 705 invalid distances excluded from node2 range'],
        limits='Python result-level synthetic simulation, not C++ firmware test, real fault labels, hardware measurement or general superiority proof')
    (ROOT/'validation_v2.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('PASS:',total,'read events, all injection labels and metrics; replacing labels leaves detector outputs unchanged')
if __name__=='__main__':main()
