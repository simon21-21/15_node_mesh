"""Causal fault rejection and equal-budget active admission on Dataset0."""
from pathlib import Path
import sys,json,time,collections,math
import numpy as np
import torch
from scipy.ndimage import median_filter
from sklearn.metrics import precision_recall_fscore_support,average_precision_score,roc_auc_score
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT));import run_models as modelcode
P=modelcode.P;a=np.load(OUT/'study_data.npz');Z=a['z'].astype(np.float32);X=a['observed'];scale=a['scale'];center=a['center'];channels=P['channels'];ids=P['nodes'];H=24;C=Z.shape[1];E=OUT/'experiments'
torch.set_num_threads(2);sys.stdout.reconfigure(encoding='utf-8')
def dump(name,o):(E/name).write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def corrupt(z,lo,hi,seed):
 rng=np.random.default_rng(seed);y=z.copy();fault=np.zeros(z.shape,bool);kind=np.zeros(z.shape,np.uint8)
 # 0.7% plausible spikes, plus 16 independent 12–35 minute stuck bursts.
 n=int((hi-lo)*C*.007)
 tt=rng.integers(lo,hi,n);cc=rng.integers(0,C,n);amp=rng.choice([-1,1],n)*rng.uniform(6,16,n)
 y[tt,cc]+=amp;fault[tt,cc]=True;kind[tt,cc]=1
 for _ in range(16):
  c=int(rng.integers(C));t=int(rng.integers(lo+1,hi-36));length=int(rng.integers(12,36));y[t:t+length,c]=y[t-1,c];fault[t:t+length,c]=True;kind[t:t+length,c]=2
 return y,fault,kind
def robustscore(z):
 # strictly trailing 31 samples, excludes the current sample
 hist=np.lib.stride_tricks.sliding_window_view(np.pad(z,((31,0),(0,0)),mode='edge'),31,axis=0)[:-1]
 med=np.median(hist,axis=-1);mad=np.median(abs(hist-med[:,:,None]),axis=-1)
 floor=np.maximum(np.median(abs(np.diff(Z[:1440],axis=0)),axis=0)*1.4826,.005)
 score=abs(z-med)/np.maximum(1.4826*mad,floor)
 delta=z-med
 stuck=np.zeros_like(z,dtype=bool)
 run=np.zeros(C,int)
 for t in range(1,len(z)):
  run=np.where(abs(z[t]-z[t-1])<1e-7,run+1,0);stuck[t]=run>=11
 return score,med,stuck,delta
def corroboration(delta,score):
 out=np.zeros_like(delta,dtype=bool)
 for c,meta in enumerate(channels):
  group=[j for j,m in enumerate(channels) if j!=c and m['modality']==meta['modality']]
  if group:
   agree=(np.sign(delta[:,group])==np.sign(delta[:,c,None]))&(score[:,group]>2.5)
   out[:,c]=agree.sum(axis=1)>=1
 return out
def clean_by_flag(y,flag):
 clean=y.copy()
 for t in range(1,len(y)):
  prior=np.median(clean[max(0,t-7):t],axis=0)
  clean[t]=np.where(flag[t],prior,y[t])
 return clean
def metric(name,seed,y,flag,label,score,lo,hi,kind):
 pred=flag[lo:hi];truth=label[lo:hi];s=score[lo:hi];p,r,f,_=precision_recall_fscore_support(truth.ravel(),pred.ravel(),average='binary',zero_division=0)
 clean=clean_by_flag(y,flag);states=a['states'][lo:hi];statecols=np.stack([states[:,ids.index(c['node_id'])]>0 for c in channels],1)
 genuine=statecols&~truth
 row=dict(model=name,seed=seed,precision=float(p),recall=float(r),f1=float(f),average_precision=float(average_precision_score(truth.ravel(),np.nan_to_num(s).ravel())),true_physical_retention=float((~pred[genuine]).mean()),cleaned_normalized_mae=float(abs(clean[lo:hi]-Z[lo:hi]).mean()),corrupted_normalized_mae=float(abs(y[lo:hi]-Z[lo:hi]).mean()),fault_cells=int(truth.sum()))
 for g in sorted(set(c['modality'] for c in channels)):
  idx=[c['index'] for c in channels if c['modality']==g]
  row[g+'_mae']=float((abs(clean[lo:hi,idx]-Z[lo:hi,idx])*scale[idx]).mean())
  tg=truth[:,idx];pg=pred[:,idx];row[g+'_recall']=float((pg&tg).sum()/max(1,tg.sum()))
 for k,lab in [(1,'spike'),(2,'stuck')]:
  pick=kind[lo:hi]==k;row[lab+'_recall']=float(pred[pick].mean()) if pick.any() else 0.
 return row,clean
def fault_study():
 results=[];curves=[];start=time.perf_counter()
 for seed in [11,23,37]:
  model=modelcode.CATCHModel(modelcode.catchconfig());model.load_state_dict(torch.load(E/f'catch_{seed}/best.pt',weights_only=True))
  clean_scores=np.load(E/f'catch_{seed}/clean_scores.npz')['scores'];den=np.maximum(np.nanquantile(clean_scores[24:1152],.995,axis=0),1e-6)
  val,vf,vkind=corrupt(Z,2880,4315,seed+100);test,tf,tkind=corrupt(Z,4320,5760,20261027+seed)
  vs=modelcode.catch_scores(model,val)/den;ts=modelcode.catch_scores(model,test)/den
  vr,vm,vst,vd=robustscore(val);tr,tm,tst,td=robustscore(test)
  vc=corroboration(vd,vr);tc=corroboration(td,tr)
  specs=[
   ('Hampel',[4,6,8,10],lambda b,t:vst|(vr>b),lambda b,t:tst|(tr>b),tr),
   ('CATCH',[.25,.5,1,2,4,8],lambda b,t:vs>b,lambda b,t:ts>b,ts),
   ('NaiveProduct',[4,6,8,10,12],lambda b,t:vst|((vr*np.sqrt(1+np.nan_to_num(vs))>b)&~vc),lambda b,t:tst|((tr*np.sqrt(1+np.nan_to_num(ts))>b)&~tc),tr*np.sqrt(1+np.nan_to_num(ts))),
   ('QualityFusion',[4,6,8,10,12],lambda b,t:vst|((vr>b)&((vs>.5)|(vr>2*b))&~vc),lambda b,t:tst|((tr>b)&((ts>.5)|(tr>2*b))&~tc),np.where(tc,0,tr))]
  configs={}
  for name,grid,vfun,tfun,score in specs:
   choices=[]
   for th in grid:
    f=vfun(th,None);pp,rr,ff,_=precision_recall_fscore_support(vf[2904:4315].ravel(),f[2904:4315].ravel(),average='binary',zero_division=0);choices.append((ff,th))
   _,th=max(choices,key=lambda q:(q[0],q[1]));flag=tfun(th,None)
   row,clean=metric(name,seed,test,flag,tf,score,4344,5760,tkind);row['validation_selected_threshold']=th;results.append(row);configs[name]=th
   if seed==11:
    np.savez_compressed(E/f'fault_{name}.npz',corrupted=test,cleaned=clean,flags=flag,labels=tf,kind=tkind,score=np.nan_to_num(score))
  dump(f'fault_thresholds_{seed}.json',configs);print('FAULT',seed,[(r['model'],round(r['f1'],4)) for r in results if r['seed']==seed],round(time.perf_counter()-start,1),'s',flush=True)
 dump('fault_metrics.json',dict(results=results,model_input_modalities=sorted(set(c['modality'] for c in channels)),faults='separate copy: 0.7% spikes ±6–16 train scales + 16 stuck bursts; seeds fixed; source raw unchanged',threshold_selection='validation injected faults only; test unseen; no point adjustment',physical_preservation='non-injected channels at simulator state>0; not a damage classification metric',same_source_recovery_target='uncorrupted observed means, not latent simulator state'))
def active_study(policy_names=None):
 nodes=json.loads((ROOT/'cave_monitor/data/Dataset0/nodes.json').read_text(encoding='utf-8'));byid={n['id']:n for n in nodes}
 xy=np.array([[byid[i]['x'],byid[i]['y']] for i in ids]);W=np.exp(-np.linalg.norm(xy[:,None]-xy[None,:],axis=-1)**2/(2*2.6**2));np.fill_diagonal(W,0);W/=W.sum(1,keepdims=True)
 vc=np.array([next(c['index'] for c in channels if c['node_id']==n and c['modality']=='velocity') for n in ids]);owner=np.array([ids.index(c['node_id']) for c in channels])
 evalstart=4344;truth=Z[evalstart:];results=[];start=time.perf_counter()
 # Main six-node budget has three seeds; other budgets are controlled sensitivity.
 for seed,k in [(s,6) for s in [11,23,37]]+[(11,3),(11,9)]:
  for policy in (policy_names or ['RoundRobin','Random','Variance','CooperativeUCB']):
   rng=np.random.default_rng(seed);torch.manual_seed(seed)
   cal=next(c for c in json.loads((E/'forecast_calibration.json').read_text(encoding='utf-8'))['calibrations'] if c['seed']==seed)
   alpha=np.array(cal['alpha']);trend=np.array(cal['use_trend']);bound=np.array(cal['step_bound'])
   model=modelcode.TimeFilter(modelcode.tfconfig());model.load_state_dict(torch.load(E/f'timefilter_{seed}/best.pt',weights_only=True));model.eval()
   knowledge=np.load(E/'knowledge_evolution.npz')
   prototypes=list(knowledge['prototypes'][:8].copy())
   radius=json.loads((E/'knowledge_metrics.json').read_text(encoding='utf-8'))['novelty_radius']
   ranges=np.array([dict(velocity=.67,distance=12,inclination=.95,temperature=10,humidity=30)[c['modality']] for c in channels])
   mass=np.array([1/math.sqrt(sum(x['modality']==c['modality'] for x in channels)) for c in channels])
   trainmean=knowledge['physical_features'][:1440].mean(0)
   correction=knowledge['physical_features']-X
   ownfeatures=[];novelty=np.zeros(12);novelrun=0;birthlog=[];novellog=[]
   history=Z[evalstart-H:evalstart].copy();last=history[-1].copy();age=np.zeros(12);var=np.ones(12)*.02;risk=np.zeros(12);selected=[];est=[];rlog=[]
   with torch.no_grad():
    for t in range(evalstart,5760):
     rawpred=model(torch.tensor(history[None],dtype=torch.float32),modelcode.MASK,False)[0][0,0].numpy()
     base=np.where(trend,history[-1]+(history[-1]-history[-4])/3,history[-1]);pred=base+alpha*(rawpred-base)
     pred=history[-1]+np.clip(pred-history[-1],-bound,bound)
     if policy=='RoundRobin':take=(np.arange(k)+(t-evalstart)*k)%12
     elif policy=='Random':take=rng.choice(12,k,replace=False)
     else:
      value=var*(age+1)
      if policy in ['CooperativeUCB','KnowledgeUCB']:value*=1+2*risk+W@risk;value+=.025*age
      if policy=='KnowledgeUCB':value*=1+novelty
      # Prevent starvation; the exploration floor is causal age.
      value+=np.where(age>=8,1e3+age,0);take=np.argsort(value)[-k:]
     mask=np.isin(owner,take);now=pred.copy();now[mask]=Z[t,mask]
     residual=(Z[t,vc[take]]-pred[vc[take]])**2
     var[take]=.9*var[take]+.1*residual;var+=.0004;age+=1;age[take]=0
     physical=now*scale+center
     for j,n in enumerate(ids):
      cs=[c for c in channels if c['node_id']==n];scores=[]
      for c in cs:
       v=physical[c['index']]
       if c['modality']=='velocity':scores.append(np.clip((v-.18)/.67,0,1))
       elif c['modality']=='inclination':scores.append(np.clip((abs(v)-.15)/.95,0,1))
       elif c['modality']=='distance':scores.append(np.clip((abs(v)-2)/12,0,1))
      risk[j]=max(scores,default=0)
     if policy=='KnowledgeUCB':
      # Only own estimated/queried history and previously available feedback correction.
      kphysical=physical+correction[t-1]
      ownfeatures.append((kphysical-trainmean)/ranges*mass)
      summary=np.mean(ownfeatures[-5:],axis=0)
      ds=np.linalg.norm(np.array(prototypes)-summary,axis=1);nearest=int(ds.argmin())
      residual=(summary-prototypes[nearest])**2
      novelty=np.array([np.sqrt(residual[owner==j].sum())/radius for j in range(12)])
      novelrun=novelrun+1 if ds[nearest]>radius else 0
      if novelrun>=3:
       prototypes.append(summary.copy());birthlog.append(dict(minute=t+1,token=len(prototypes)-1));novelrun=0
      novellog.append(novelty.copy())
     history=np.vstack([history[1:],now]).astype(np.float32);sel=np.zeros(12,bool);sel[take]=True;selected.append(sel);est.append(now);rlog.append(risk.copy())
   sel=np.array(selected);pred=np.array(est);err=pred-truth;latent_v=a['latent'][evalstart:,vc];pv=pred[:,vc]*scale[vc]+center[vc]
   active=a['states'][evalstart:]>0
   metric=dict(policy=policy,seed=seed,budget_nodes=k,query_fraction=k/12,normalized_mae=float(abs(err).mean()),velocity_latent_rmse=float(np.sqrt(((pv-latent_v)**2).mean())),state_window_observation_ratio=float(sel[active].mean()),selected_node_minutes=int(sel.sum()),eligible_node_minutes=int(sel.size))
   events=json.loads((ROOT/'cave_monitor/data/Dataset0/events.json').read_text(encoding='utf-8'));latencies=[];hits=0;total=0
   for ev in events:
    lo=max(evalstart,int(math.floor(ev['start_s']/60)));hi=min(5760,int(math.ceil(ev['end_s']/60)))
    if lo>=hi:continue
    close=np.linalg.norm(xy-np.array([ev['x'],ev['y']]),axis=1)<=2.
    if not close.any():continue
    total+=1;seen=np.flatnonzero(sel[lo-evalstart:hi-evalstart,close].any(1))
    if len(seen):hits+=1;latencies.append(max(0,(lo+seen[0]+1)*60-ev['start_s']))
   metric.update(event_observed=hits,event_total=total,event_observation_fraction=hits/max(1,total),first_observation_latency_s=float(np.mean(latencies)) if latencies else None)
   if policy=='KnowledgeUCB':metric.update(online_new_prototypes=len(birthlog),feedback='previously available causal auxiliary offset; own partial history only')
   results.append(metric);print('ACTIVE',seed,k,policy,'mae',round(metric['normalized_mae'],4),'sec',round(time.perf_counter()-start,1),flush=True)
   if seed==11 and k==6:
    np.savez_compressed(E/f'active_{policy}.npz',selected=sel,estimate=pred,risk=np.array(rlog),novelty=np.array(novellog))
    if policy=='KnowledgeUCB':dump('knowledge_feedback_births.json',birthlog)
 if policy_names:
  prior=json.loads((E/'active_metrics.json').read_text(encoding='utf-8'))['results']
  results=[r for r in prior if r['policy'] not in policy_names]+results
 dump('active_metrics.json',dict(results=results,protocol='same validation-calibrated official TimeFilter/persistence/trend estimator for all policies; own partial history; equal K-node per-minute query budget; no ground truth in policy; common initial 24-min warm-up excluded',online_source='select current node-minute before reading selected original aggregates',event_metric='event opportunity observation, not automatic defect detection',sampling_scale='60-second admission experiment; not claimed as new 0.5/1/3s hardware scheduling performance',mean_intervals='node queried gaps exported; actual device microcycle unchanged'))
if __name__=='__main__':fault_study();active_study()
