"""Check frozen test protocol, accounting, source provenance and causal replay."""
import csv,hashlib,json
import numpy as np
import run_comparison as b

def main():
    summary=json.loads((b.OUT/'summary.json').read_text(encoding='utf-8'))
    protocol=json.loads((b.OUT/'protocol.json').read_text(encoding='utf-8'));checks=[]
    assert protocol['generator_sha256']==hashlib.sha256((b.ROOT/'run_comparison.py').read_bytes()).hexdigest()
    for path,digest in summary['source_sha256'].items():assert hashlib.sha256((b.PROJECT/path).read_bytes()).hexdigest()==digest,path
    checks.append('generator and runtime/trainer source fingerprints unchanged')
    with (b.OUT/'metrics_runs.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    assert len(rows)==420
    identities=set()
    for r in rows:
        key=tuple(r[k] for k in ['sensor','schedule','suite','method','seed']);assert key not in identities;identities.add(key)
        tp,fp,fn,tn=[int(r[k]) for k in ['tp','fp','fn','tn']];assert tp+fp+fn+tn==12000
        p=tp/(tp+fp) if tp+fp else 0;recall=tp/(tp+fn) if tp+fn else 0
        f1=2*p*recall/(p+recall) if p+recall else 0
        assert abs(float(r['f1'])-f1)<1e-12
        if r['schedule']=='common':assert int(r['reads'])==[1200,600,600][int(r['sensor'])]
    checks.append('420 unique runs; confusion counts, F1 and common observation counts correct')
    sensor=1;bundles={name:json.loads((b.OUT/f'synthetic_s{sensor}_{name}.json').read_text(encoding='utf-8')) for name in ['deep','shallow','no_attention']}
    for v in bundles.values():assert v['synthetic'] and not v['deployment_approved']
    ref=np.array(bundles['deep']['reference']);scale=np.array(bundles['deep']['scale'])
    validation=b.net.pack([b.normal_points(sensor,21,suite) for suite in b.SUITES],ref,scale)
    bundles['persistence_scale']=np.maximum(.25,np.quantile(np.abs(validation[2]),.995,axis=0)/3.5)
    configs=json.loads((b.OUT/'selected_configs.json').read_text(encoding='utf-8'))
    config=configs['1:common:deep_online']['config'];data=b.signal(1,101,'temporal')
    trace=b.replay(1,data,bundles,'deep_online',config,'common');metrics=b.metrics(data,trace)
    saved=next(r for r in rows if (r['sensor'],r['schedule'],r['suite'],r['method'],r['seed'])==('1','common','temporal','deep_online','101'))
    for k in ['tp','fp','fn','tn','reads','online_updates']:assert metrics[k]==int(saved[k])
    changed=(data[0],data[1].copy(),data[2],data[3]);changed[1][data[0]>=300]+=100
    trace2=b.replay(1,changed,bundles,'deep_online',config,'common')
    assert [r for r in trace if r['t']<300]==[r for r in trace2 if r['t']<300]
    checks.append('representative replay exactly reproduced, future perturbation cannot affect earlier actions')
    write=dict(status='passed',checks=checks,limits='Result-level simulation verification, not real hardware measurements')
    b.write_json(b.OUT/'verification.json',write);print('\n'.join(checks))
if __name__=='__main__':main()
