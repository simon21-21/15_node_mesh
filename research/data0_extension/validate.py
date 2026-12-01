"""Executable integrity, leakage, causality and numerical checks for the extension."""
from common import *
import hashlib,sys,platform,time
from replay import run
import replay
from threadpoolctl import threadpool_limits

def main():
 checks=[]
 def check(name,condition,detail=None):
  if not condition:raise AssertionError(name+': '+str(detail))
  checks.append(dict(check=name,passed=True,detail=detail))
 original=read(OUT/'audit/protected_sources.json');changed=[]
 for file,sha in original.items():
  p=ROOT/file
  if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:changed.append(file)
 check('protected source files unchanged',not changed,len(original))
 check('independent generation seeds',len(set(r['seed'] for r in MANIFEST['scenes']))==46)
 for file,sha in read(RESULTS/'confirmatory_protocol.json')['hashes'].items():check('frozen final holdout '+file,hashlib.sha256((ROOT/file).read_bytes()).hexdigest()==sha)
 check('split counts',[len(scenes(s)) for s in ['train','validation','test','confirmatory_test']]==[20,6,10,10])
 events=read(DATA/'events.json');ids=[r['event_id'] for r in events];check('event IDs are unique',len(ids)==len(set(ids)),len(ids))
 validtotal=0;stats=[]
 for row in MANIFEST['scenes']:
  a=load_scene(row);check(f"scene {row['scene_id']} checksum",hashlib.sha256((DATA/row['file']).read_bytes()).hexdigest()==row['file_sha256'])
  check(f"scene {row['scene_id']} mask and finiteness",np.isfinite(a['observed']).all(axis=None)==False and np.isfinite(a['observed'][a['mask']]).all() and not np.isfinite(a['observed'][~a['mask']]).any())
  check(f"scene {row['scene_id']} capability",not (a['mask']&~CAP[None]).any())
  check(f"scene {row['scene_id']} latent physical fields",np.isfinite(a['latent']).all() and (a['latent'][:,:,0]>.0).all())
  p=row['parameters'];rho=1-p['damping_proxy']-1.5*p['diffusion'];check(f"scene {row['scene_id']} stable response transition",0<rho<1,float(rho))
  validtotal+=int(a['mask'].sum());stats.append(dict(scene_id=row['scene_id'],split=row['split'],domain=row['domain'],temperature_min=float(a['latent'][:,:,3].min()),temperature_max=float(a['latent'][:,:,3].max()),distance_min=float(a['latent'][:,:,1].min()),distance_max=float(a['latent'][:,:,1].max()),rotation_min=float(a['latent'][:,:,2].min()),rotation_max=float(a['latent'][:,:,2].max()),valid_scalar_values=int(a['mask'].sum()),fault_scalar_values=int(((a['fault_kind']>0)&a['mask']).sum()),missing_fraction=float(1-a['mask'][:,CAP].mean())))
 check('valid scalar count',validtotal==MANIFEST['additional_valid_scalar_values'],validtotal)
 check('vibration registry',all(n['model']=='WTVB02' for n in SCHEMA['nodes']) and all(c['sensor_model']=='WTVB02' for c in CHANNELS if c['modality']=='velocity'))
 for file,n in [('replay_results.json',480),('refined_results.json',270),('validation_grid.json',54),('confirmatory_results.json',420)]:
  d=read(RESULTS/file);rr=d['results'];keys=[(r['scene_id'],r['seed'],r['k'],r['policy'],r['ablation'],json.dumps(r['config'],sort_keys=True)) for r in rr]
  check(file+' job count and unique keys',len(rr)==n and len(set(keys))==n,len(rr))
  if file=='confirmatory_results.json':check('final holdout event sidecars',all(r['event_total']==26 and r['first_observation_delay_s'] is not None for r in rr))
  for r in rr:check('node budget '+str(keys[rr.index(r)][:5]),r['selected_node_minutes']==r['k']*(5760-24))
 check('complete codec serialized round trip',read(RESULTS/'codec_results.json')['roundtrip']=='passed')
 a=np.load(RESULTS/'codec_example.npz');eps=np.array([.002,.04,.006,.04,.1])[MOD]
 check('codec physical error bound',np.all(abs(a['reconstructed']-a['reference'])[a['mask']]<=np.broadcast_to(eps,a['reference'].shape)[a['mask']]/2+1e-5))
 a.close();k=read(RESULTS/'knowledge_results.json');check('adaptive grain reconstruction bound',k['grains']['max_bound_ratio']<=1+1e-7)
 # Whole replay negative controls: perturb the future, then one unselected current value.
 row=next(r for r in scenes('test') if r['scene_id']==26);scene=load_scene(row);original_loader=replay.load_scene
 with threadpool_limits(1):
  base=run(26,11,6,'Full','none',True,dict(trace_prefix='qc_base'))
  path=RESULTS/'qc_base_26_11_6_Full_none.npz'
  with np.load(path) as a:pred=a['prediction'].copy();selected=a['selected'].copy()
  with np.load(RESULTS/'trace_26_11_6_Full_none.npz') as a:check('v1 numerical replay preserved after readout extension',np.allclose(pred,a['prediction'],atol=1e-12))
  changed={k:v.copy() for k,v in scene.items()};changed['observed'][1000:]*=100;replay.load_scene=lambda _:changed
  run(26,11,6,'Full','none',True,dict(trace_prefix='qc_future'))
  with np.load(RESULTS/'qc_future_26_11_6_Full_none.npz') as a:check('future observations cannot affect earlier actions or estimates',np.array_equal(selected[:976],a['selected'][:976]) and np.allclose(pred[:976],a['prediction'][:976],atol=1e-12))
  changed={k:v.copy() for k,v in scene.items()};unchosen=np.flatnonzero(~selected[100-24]);nodes=np.array(FIXED)[unchosen]-1;changed['observed'][100,nodes]*=100;replay.load_scene=lambda _:changed
  run(26,11,6,'Full','none',True,dict(trace_prefix='qc_hidden'))
  with np.load(RESULTS/'qc_hidden_26_11_6_Full_none.npz') as a:check('unselected current observation cannot affect any replay output',np.array_equal(selected,a['selected']) and np.allclose(pred,a['prediction'],atol=1e-12))
 replay.load_scene=original_loader
 # Only task-owned QC traces are removed; the check outcomes remain recorded.
 for prefix in ['qc_base','qc_future','qc_hidden']:(RESULTS/f'{prefix}_26_11_6_Full_none.npz').unlink()
 write(OUT/'audit/data_statistics.json',dict(scenes=stats,total_valid_scalars=validtotal,real_added_observations=0,actual_geometry='unavailable; simulation topology only'))
 write(OUT/'audit/validation.json',dict(passed=True,checks=checks,count=len(checks),scope='source integrity, independent splits, byte bounds, replay equivalence and causal negative controls; not engineering field validation'))
 print('VALIDATION PASSED',len(checks),flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
