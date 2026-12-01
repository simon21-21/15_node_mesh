
"""Validate raw integrity, stored predictions, quality decisions and query budgets."""
from pathlib import Path
import json,hashlib,csv,ast
import numpy as np
O=Path(__file__).resolve().parent;ROOT=O.parents[1];E=O/'experiments'
def rd(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
checks={};old=rd(ROOT/'reports/data_report_20261027/audit_summary.json');P=rd(O/'study_protocol.json')
hashes={}
for rel,h in old['integrity']['hashes'].items():
 if rel.startswith('data\\') or rel.startswith('cave_monitor\\data\\Dataset0\\'):
  p=ROOT/rel
  hashes[rel]=dict(expected=h,actual=hashlib.sha256(p.read_bytes()).hexdigest())
for name,h in P['source_hashes'].items():
 p=ROOT/'cave_monitor/data/Dataset0'/name;hashes[str(p.relative_to(ROOT))]=dict(expected=h,actual=hashlib.sha256(p.read_bytes()).hexdigest())
assert all(v['expected']==v['actual'] for v in hashes.values())
checks['raw_integrity']=dict(files=len(hashes),passed=True,hashes=hashes)
nm=list(csv.DictReader((ROOT/'NODE_MAP.csv').open(encoding='utf-8-sig')))
assert all('WTVB02' in r['rs485_devices'] and 'WTVB01' not in r['rs485_devices'] for r in nm if 1<=int(r['node_id'])<=15)
s=(ROOT/'src/main.cpp').read_text(encoding='utf-8');assert s.count('gSensors.readWtvb02(')==5 and 'gSensors.readWtvb01(' not in s
assert "legacy_model:n.model,model:'WTVB02'" in (ROOT/'cave_monitor/dist/dataset0.js').read_text(encoding='utf-8')
checks['hardware_mapping']=dict(nodes=15,current_branches=5,all_wtvb02=True,native_cpp_test='skipped: host clang++/g++ unavailable; no hardware flashing')
a=np.load(O/'study_data.npz');Z=a['z'];assert Z.shape==(5760,29) and np.isfinite(Z).all()
assert set(c['modality'] for c in P['channels'])=={'velocity','distance','inclination','temperature','humidity'}
assert np.allclose(a['center'],np.nanmedian(a['observed'][:2875],axis=0))
base=np.load(E/'baselines.npz');assert np.array_equal(base['test_ends'],np.arange(4344,5760))
for seed in [11,23,37]:
 for model in ['timefilter','catch']:assert (E/f'{model}_{seed}/best.pt').exists()
 pred=np.load(E/f'timefilter_{seed}/predictions.npz');assert pred['test'].shape==(1416,29) and np.isfinite(pred['test']).all()
checks['time_split']=dict(passed=True,train=[0,2875],validation=[2880,4315],test=[4320,5760],history=24,test_predictions=1416,scaling='train only',random_seeds=[11,23,37])
act=rd(E/'active_metrics.json')['results'];audit=[]
for policy in ['RoundRobin','Random','Variance','CooperativeUCB','KnowledgeUCB']:
 d=np.load(E/f'active_{policy}.npz');sel=d['selected'];assert sel.shape==(1416,12) and (sel.sum(1)==6).all()
 row=next(r for r in act if r['policy']==policy and r['seed']==11 and r['budget_nodes']==6)
 mae=float(abs(d['estimate']-Z[4344:]).mean());assert abs(mae-row['normalized_mae'])<1e-6
 for c in P['channels']:
  owner=P['nodes'].index(c['node_id']);pick=sel[:,owner]
  assert np.allclose(d['estimate'][pick,c['index']],Z[4344:][pick,c['index']])
 audit.append(dict(policy=policy,selected=int(sel.sum()),recomputed_mae=mae))
checks['active_budget']=dict(passed=True,rows=audit,eligibility=16992,selected=8496,warmup_excluded=24)
fault=rd(E/'fault_metrics.json')['results'];audit=[]
for model in ['Hampel','CATCH','NaiveProduct','QualityFusion']:
 d=np.load(E/f'fault_{model}.npz');f=d['flags'][4344:];y=d['labels'][4344:];tp=(f&y).sum();fp=(f&~y).sum();fn=(~f&y).sum();f1=float(2*tp/(2*tp+fp+fn))
 row=next(r for r in fault if r['model']==model and r['seed']==11);assert abs(f1-row['f1'])<1e-8
 assert np.array_equal(d['corrupted'][:4320],Z[:4320].astype(np.float32))
 audit.append(dict(model=model,tp=int(tp),fp=int(fp),fn=int(fn),f1=f1))
checks['fault_metrics']=dict(passed=True,rows=audit,point_adjustment=False,source='separate injected copy')
pipeline=rd(E/'fusion_pipeline_metrics.json');assert pipeline['payload_roundtrip']=='passed'
assert (E/'quality_fused_grains.bin').stat().st_size==19352
checks['fusion_transport']=dict(passed=True,bytes=19352,windows=59,bytes_per_window=328,decoded=True)
n=0
for line in (O/'information_grains.jsonl').open(encoding='utf-8'):
 r=json.loads(line);assert len(r['mean'])==29 and len(r['variance'])==29 and len(r['valid_fraction'])==29
 assert not any(k in r for k in ['state','label','ground_truth','simulator_state']);n+=1
assert n==1152
checks['information_grains']=dict(passed=True,count=n,labels_excluded=True)
up=[]
for r in rd(O/'references/vendor_provenance.json'):
 if 'sha' not in r:continue
 p=O/'vendor'/r['file'];b=p.read_bytes();git=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
 up.append(dict(file=r['file'],upstream_blob=r['sha'],local_blob=git,exact=git==r['sha'],local_sha256=hashlib.sha256(b).hexdigest()))
checks['upstream_code']=up
assert all(x['exact'] for x in up)
for path in O.glob('*.py'):ast.parse(path.read_text(encoding='utf-8-sig'))
checks['python_sources']='syntax passed'
C=rd(O/'report_content.json');requested=[3,4,5,6,9,11,12,13,15,16,17,18,19,21]
assert C['retained_sections']==requested
sec4=next(s for s in C['data'] if s['title'].startswith('04 '));assert all('证据与限制' not in b.get('headers',[]) for b in sec4['blocks'])
sec5=next(s for s in C['data'] if s['title'].startswith('05 '));assert any('传感器名称' in b.get('headers',[]) for b in sec5['blocks'])
checks['requested_revisions']=dict(passed=True,retained_sections=requested)
checks['review']=dict(kaggle=len(rd(O/'references/review_sources.json')['kaggle']),recent_papers=len(rd(O/'references/review_sources.json')['literature']))
(O/'validation_report.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS',len(hashes),'raw source hashes, five modalities, all models, equal budgets, exact upstream blobs and payload roundtrip')
