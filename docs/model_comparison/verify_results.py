"""Check source provenance, metric accounting, time causality and reproducibility."""
import csv,hashlib,json,math
import numpy as np
import compare_monitor as b

def main():
    checks=[]
    summary=json.loads((b.OUT/'summary.json').read_text(encoding='utf-8'))
    for path,digest in summary['source_sha256'].items():
        assert hashlib.sha256((b.PROJECT/path).read_bytes()).hexdigest()==digest,path
    checks.append('source model/trainer hashes unchanged')
    assert summary['training_encoder_parity_max_abs_error']<1e-5
    checks.append('one-step encoder features agree with actual Python trainer; NOT full C++ parity')
    for filename,expected in [('metrics_runs.csv',60),('matched_budget_runs.csv',45)]:
        with (b.OUT/filename).open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        assert len(rows)==expected
        for row in rows:
            tp,fp,fn,tn=[int(row[k]) for k in ['tp','fp','fn','tn']]
            assert tp+fp+fn+tn==int(b.DURATION/b.DT)
            p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
            f1=2*p*r/(p+r) if p+r else 0
            for k,v in [('precision',p),('recall',r),('f1',f1)]:assert abs(float(row[k])-v)<1e-12
            assert float(row['reads'])>0 and all(math.isfinite(float(row[k])) for k in ['f1','reads','accuracy','mac_proxy'])
        checks.append(f'{filename}: {expected} rows, confusion counts and scores consistent')
    bundle=json.loads((b.OUT/'synthetic_model_sensor0.json').read_text(encoding='utf-8'))
    assert bundle['synthetic'] and not bundle['deployment_approved']
    chosen=json.loads((b.OUT/'selected_validation_configs.json').read_text(encoding='utf-8'))
    data=b.signal(0,101);again=b.signal(0,101)
    assert np.array_equal(data[1],again[1])
    trace,pred=b.replay(0,data,bundle,'dual_timescale',chosen['0:dual_timescale'])
    for a,c in zip(trace,trace[1:]):
        gap=c['t']-a['t']
        assert gap+1e-8>=a['interval_s'] and gap<a['interval_s']+b.DT+1e-7
        assert data[0][a['index']]==a['t']
    # Changing the future must not change any earlier acquisition/action.
    altered=(data[0],data[1].copy(),data[2],data[3]);altered[1][data[0]>=300]+=99
    other,_=b.replay(0,altered,bundle,'dual_timescale',chosen['0:dual_timescale'])
    assert [r for r in trace if r['t']<300]==[r for r in other if r['t']<300]
    checks.append('seed reproducibility, acquisition schedule due times, future perturbation causality')
    observed=b.metrics(data,trace,pred)
    reference=next(r for r in json.loads((b.OUT/'event_results.json').read_text(encoding='utf-8')) if r['sensor']==0 and r['method']=='dual_timescale' and r['seed']==101)
    for k in ['tp','fp','fn','tn','reads','mac_proxy']:assert observed[k]==reference[k]
    checks.append('representative full replay exactly reproduces saved counts')
    # Hand check eventless all-normal and all-positive state accounting.
    class Dummy:macs=0
    t=np.arange(4)*b.DT;x=np.zeros((4,1));truth=np.array([0,1,1,0],bool)
    base=dict(t=0.,index=0,interval_s=1.,setting_hz=0)
    # metrics needs at least one labelled event, so keep the event explicit.
    events=[dict(start=b.DT,end=3*b.DT,kind='unit')]
    yes=b.metrics((t,x,truth,events),[dict(base,alarm=True)],Dummy())
    no=b.metrics((t,x,truth,events),[dict(base,alarm=False)],Dummy())
    assert yes['tp']==2 and yes['fp']==2 and yes['precision']==.5 and yes['recall']==1
    assert no['fn']==2 and no['tn']==2 and no['f1']==0 and no['event_recall']==0
    checks.append('hand-computed confusion metrics and missed-event case')
    b.write_json(b.OUT/'verification.json',dict(status='passed',checks=checks,
        limits='Python simulation checks only; not ESP32/C++ or hardware verification'))
    print('\n'.join(checks))
if __name__=='__main__':main()
