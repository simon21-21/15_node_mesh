"""Full streaming integrity audit and independent spatial/physical-unit checks."""
from pathlib import Path
import csv,gzip,json,math,sys,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from dataset0_model import Monitor,gp_weights
root=Path(__file__).resolve().parents[1];data=root/'data/Dataset0';web=root/'dist/assets/Dataset0'
m=json.loads((web/'manifest.json').read_text(encoding='utf-8'));registry=json.loads((web/'nodes.json').read_text(encoding='utf-8'));nodes={n['id']:n for n in registry}
frames=sum([json.loads((web/f'day-{d}.json').read_text(encoding='utf-8')) for d in range(1,5)],[])
assert m['duration_s']==345600 and len(frames)==1152
assert all(a['time_s']<b['time_s'] for a,b in zip(frames,frames[1:]))
assert not(set(m['fixed_ids'])&set(m['validation_ids']))
last={};count=0;missing=0;metrics={4:dict(unit='deg',n=0,raw=0.,corrected=0.),13:dict(unit='mm',n=0,raw=0.,corrected=0.)};validation={};ref_samples={}
with gzip.open(data/'observations.csv.gz','rt',encoding='utf-8') as ra,gzip.open(data/'ground_truth.csv.gz','rt',encoding='utf-8') as ga,gzip.open(data/'estimates.csv.gz','rt',encoding='utf-8') as ea:
    raw=csv.DictReader(ra);truth=csv.DictReader(ga);est=iter(csv.DictReader(ea));e=next(est,None)
    for r,g in zip(raw,truth,strict=True):
        count+=1;i=int(r['node_id']);t=float(r['time_s']);sid=int(r['sample_id'])
        assert sid==count==int(g['sample_id'])
        assert 0<=t<345600 and (i not in last or t>last[i]);last[i]=t
        assert float(r['sample_interval_s']) in ((30.,) if i in m['validation_ids'] else (.5,1.,3.))
        assert r['boot_id']=='D0-BOOT-01' and r['placement_id']==f'D0-P-{i:02}'
        missing+=r['valid']=='0'
        if i in m['validation_ids'] and t%300==0 and r['valid']=='1':ref_samples[(t,i)]=float(r['velocity_x_mm_s'])
        if r['valid']=='1' and i in m['fixed_ids']:
            assert e and int(e['sample_id'])==sid and int(e['node_id'])==i
            if i in metrics:
                v=metrics[i];v['n']+=1;ob=float(r['roll_deg'] if i==4 else r['relative_distance_mm']);target=float(g['true_relative_aux']);v['raw']+=abs(ob-target);v['corrected']+=abs(ob-float(e['bias_estimate'])-target)
            assert 0<=float(e['risk_score'])<=1
            e=next(est,None)
    assert e is None
assert count==m['rows'] and missing==m['invalid_rows']
for v in metrics.values():v['raw_mae']=v.pop('raw')/v['n'];v['corrected_mae']=v.pop('corrected')/v['n'];assert v['corrected_mae']<v['raw_mae']
sp=json.loads((web/'spatial.json').read_text(encoding='utf-8'));fixed=[nodes[i] for i in sp['fixed_ids']];refs=[nodes[i] for i in m['validation_ids']];weights=gp_weights(fixed,refs,sp['length_m'])
errs=[];coverage=0
for f in frames:
    obs={n['node_id']:n for n in f['nodes']}
    if not all(obs[i]['known'] for i in sp['fixed_ids']):continue
    for n,w in zip(refs,weights):
        target=ref_samples.get((f['time_s'],n['id']))
        if target is None:continue
        pred=.08+sum(a*(obs[i]['velocity']-.08) for a,i in zip(w['weights'],sp['fixed_ids']));error=pred-target;errs.append(error);coverage+=abs(error)<=1.96*w['sd']
# Known state changes must not be absorbed into the sensor offset.
monitor=Monitor();out=monitor.calibrate(100,1.7,1.,.0004,'inclination',.96,0,True)
assert out['accepted'] and abs((1.7-monitor.bias)-1)<.02
bias=monitor.bias
assert not monitor.calibrate(110,1.7,1,.0004,'inclination',.5,0,True)['accepted'] and monitor.bias==bias
assert not monitor.calibrate(110,1.7,1,.0004,'inclination',.96,10,True)['accepted']
assert not monitor.calibrate(110,1.7,1,.0004,'vibration',.96,0,True)['accepted']
report=dict(rows=count,missing=missing,full_stream_integrity='passed',unit_specific_drift=metrics,spatial_holdout=dict(n=len(errs),mae_mm_s=sum(abs(e) for e in errs)/len(errs),rmse_mm_s=math.sqrt(sum(e*e for e in errs)/len(errs)),nominal_95_coverage=coverage/len(errs),reference='independent withheld S06/S09/S15 observed values; no truth used as input'),calibration_gates='passed: low confidence/stale/wrong modality rejected; real state change preserved',limitations='Synthetic model interval coverage is diagnostic, not certified. Four days are insufficient for seasonal/general field conclusions.')
(data/'validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8');(web/'validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
for dest in [data/'summary.json',web/'manifest.json']:
    x=json.loads(dest.read_text(encoding='utf-8'));x.pop('drift_error_mae_raw',None);x.pop('drift_error_mae_corrected',None);x['unit_specific_drift']=metrics;x['spatial_validation']=report['spatial_holdout'];dest.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
print(json.dumps(report,indent=2));print('PASS: full records, masks, timestamps, held-out spatial references, unit-specific drift and calibration safeguards')
