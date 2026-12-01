
"""Causal information-value selection, reliability fusion and online granular feedback."""
from common import *
import numpy as np,time,collections
from threadpoolctl import threadpool_limits
def conditional_estimate(y,mask,prior,P,model,quality=True,age=None,stuck=None,tau=3.):
 H=model['H'];R=model['R'];ix=np.flatnonzero(mask)
 if not len(ix):return prior,P,np.zeros(C,bool),np.zeros(C),np.zeros(C)
 hi=H[ix];ri=R[ix].copy()
 if age is not None:ri*=1+np.maximum(0,age[ix])**2
 # The robust conditional fit uses only channels revealed in this action.
 pinv=np.linalg.inv(P+np.eye(len(prior))*1e-7)
 precision=pinv+hi.T@(hi/ri[:,None]);natural=pinv@prior+hi.T@(y[ix]/ri)
 post=np.linalg.solve(precision,natural)
 residual=y[ix]-hi@post
 variance=ri+np.sum((hi@np.linalg.inv(precision))*hi,axis=1)
 score=abs(residual)/np.sqrt(np.maximum(variance,.0001))
 badclock=np.zeros(len(ix),bool) if age is None else (age[ix]<-.5)|(age[ix]>5)
 badstuck=np.zeros(len(ix),bool) if stuck is None else stuck[ix]>=12
 # Reliability is bounded away from zero except identifiable timestamp faults.
 weights=np.minimum(1,(tau/np.maximum(score,.001))**2) if quality else np.ones(len(ix))
 if quality:weights=np.where(badstuck,.03,weights);weights=np.where(badclock,0,weights)
 flag=(score>tau)|badstuck|badclock if quality else np.zeros(len(ix),bool)
 rr=ri/np.maximum(weights,.01);rr[weights==0]=1e12
 precision=pinv+hi.T@(hi/rr[:,None]);cov=np.linalg.inv(precision)
 post=cov@(pinv@prior+hi.T@(y[ix]/rr))
 ff=np.zeros(C,bool);ss=np.zeros(C);ww=np.zeros(C);ff[ix]=flag;ss[ix]=score;ww[ix]=weights
 return post,cov,ff,ss,ww
def select_nodes(policy,k,P,var,age,risk,novelty,model,rng,t):
 if k>=12:return np.arange(12)
 if policy=='RoundRobin':return (np.arange(k)+t*k)%12
 if policy=='Random':return rng.choice(12,k,replace=False)
 H=model['H'];R=model['R'];W=np.array(SCHEMA['graph'])[np.ix_(np.array(FIXED)-1,np.array(FIXED)-1)]
 if policy in ['Variance','CooperativeV2']:
  value=var*(age+1)
  if policy=='CooperativeV2':value=value*(1+2*risk+W@risk)+.025*age
  value+=np.where(age>=8,1e3+age,0)
  return np.argsort(value)[-k:]
 # Conditional greedy approximation: after choosing a node, reduce the hypothetical covariance.
 pc=P.copy();taken=[]
 for _ in range(k):
  pv=np.einsum('ij,jk,ik->i',H,pc,H)
  task_cross=(H@pc@model['B'])/TARGET_SCALE[None,:]
  expected_reduction=np.sum(task_cross**2,axis=1)/(R+np.maximum(pv,0))
  g=.5*np.log1p(expected_reduction)
  gain=np.bincount(OWNER,weights=g,minlength=12)
  bonus=1+.35*risk
  if policy=='Full':bonus+=float(model.get('knowledge_weight',.3))*novelty
  value=gain*bonus+.002*age;value+=np.where(age>=8,1e3+age,0);value[taken]=-np.inf
  n=int(np.argmax(value));taken.append(n)
  for j in np.flatnonzero(OWNER==n):
   ph=pc@H[j];pc-=np.outer(ph,ph)/(R[j]+H[j]@ph)
 return np.array(taken)
def run(scene_id,seed=11,k=6,policy='Full',ablation='none',save_trace=False,overrides=None):
 row=next(r for r in MANIFEST['scenes'] if r['scene_id']==scene_id);a=load_scene(row)
 with np.load(RESULTS/f'model_{seed}.npz') as f:model={key:f[key] for key in f.files}
 cfg=read(RESULTS/'selected_config.json') if (RESULTS/'selected_config.json').exists() else dict(tau=3.,knowledge_weight=.3,rank=8)
 if overrides:cfg.update(overrides)
 model['knowledge_weight']=cfg['knowledge_weight']
 yphys=flatten(a['observed']);available=flatten(a['mask']);ages=a['age'][:,NODE];T=len(yphys);H=model['H'];R=model['R'];r=H.shape[1]
 center=model['center'];scale=model['scale'];z=np.zeros(r);P=np.eye(r)*2;local=np.zeros(C);lp=np.ones(C)
 age=np.zeros(12);var=np.ones(12)*.02;risk=np.zeros(12);novelty=np.zeros(12);last=np.full(C,np.nan);stuck=np.zeros(C,int)
 prototypes=list(model['prototypes'].copy());dc=model['prototype_center'];ds=model['prototype_scale'];radius=float(model['novelty_radius']);born=0;novelrun=0
 rng=np.random.default_rng(seed);gHist=collections.deque(maxlen=31);initial=24
 kb=model['knowledge_no_graph' if ablation=='no_graph' else 'knowledge_single_scale' if ablation=='single_scale' else 'knowledgeB'].copy();kmask=np.ones_like(kb)
 if ablation=='no_graph':
  for jj in range(9):
   for ii in range(36):kmask[ii+1,jj]=((ii%9)//3==jj//3)
 if ablation=='single_scale':kmask[19:]=0
 kcov=np.eye(kb.shape[0])*.002;pending=collections.deque();kgpred=[];kgbase=[];kgends=[];knowledge_updates=0
 pred=[];local_predictions=[];selected=[];flags=[];scores=[];weights=[];obsmasks=[];novel=[];tokens=[];latencies=[]
 quality=ablation!='no_quality';localmode=ablation in ['no_fusion','no_active_no_fusion']
 if ablation in ['no_active','no_active_no_fusion']:policy='RoundRobin'
 if ablation=='no_knowledge':policy='Information'
 counters=dict(selected_node_minutes=0,received_scalar_values=0,quantized_states=0)
 start=time.perf_counter()
 for t in range(T):
  prior=model['A']@z;P=model['A']@P@model['A'].T+model['Q'];P=(P+P.T)*.5+np.eye(r)*1e-8
  take=np.arange(12) if t<initial else select_nodes(policy,k,P,var,age,risk,novelty,model,rng,t-initial)
  reveal=np.isin(OWNER,take)&available[t];yy=np.zeros(C);yy[reveal]=(yphys[t,reveal]-center[reveal])/scale[reveal]
  # Consecutive equality is counted only when that channel is actually observed.
  stuck[reveal]=np.where(np.isfinite(last[reveal])&(abs(yy[reveal]-last[reveal])<1e-6),stuck[reveal]+1,0);last[reveal]=yy[reveal]
  local=model['localA']*local;lp=lp+model['localQ']
  if localmode:
   prior=np.linalg.lstsq(H,local,rcond=None)[0]
  z,P,ff,ss,ww=conditional_estimate(yy,reveal,prior,P,model,quality,ages[t],stuck,float(cfg['tau']))
  ix=np.flatnonzero(reveal);nr=R[ix]/np.maximum(ww[ix],.01);gain=lp[ix]/(lp[ix]+nr);local[ix]+=gain*(yy[ix]-local[ix]);lp[ix]*=(1-gain)
  local_response=local@model['Bloc']+model['locbias']
  if localmode:
   response=local@model['Bloc']+model['locbias']
  else:response=z@model['B']+model['bias']
  # Lossy quantization is decoded before any state/granule/next-action update.
  if ablation!='no_codec':
   step=.005;z=np.rint(z/step)*step;counters['quantized_states']+=1
   if not localmode:response=z@model['B']+model['bias']
  if 'fusion_weight' in cfg and not localmode:
   lam=np.array(cfg['fusion_weight']);response=lam*response+(1-lam)*local_response
  response[::3]=np.maximum(0,response[::3]);g=region_values(response[None])[0]/np.tile([.10,3.,.05],3);gHist.append(g)
  gh=np.array(gHist)
  if len(gh)>5:
   descriptor=np.r_[gh[-1],gh[-1]-gh[-6],gh[-1]-gh[0]];norm=(descriptor-dc)/ds
   pp=np.array(prototypes);dist=np.linalg.norm(pp-norm,axis=1);token=int(dist.argmin())
   recent_quality=float(np.mean(ww[reveal])) if reveal.any() else 0.
   novelrun=novelrun+1 if dist[token]>radius and recent_quality>.5 else 0
   if novelrun>=3 and ablation!='frozen_knowledge' and len(prototypes)<80:
    prototypes.append(norm.copy());token=len(prototypes)-1;born+=1;novelrun=0
   # +10min forecast depends only on the current buffer, not simulator event/state.
   kfeatures=lag_features(gh,len(gh)-1)
   if len(pending)>=10:
    oldfeat,oldpred=pending.popleft()
    if ablation!='frozen_knowledge' and recent_quality>.5 and t%5==0:
     covx=kcov@oldfeat;gain=covx/(.999+oldfeat@covx)
     kb+=np.outer(gain,g-oldfeat@kb);kb*=kmask;kcov=(kcov-np.outer(gain,covx))/.999;knowledge_updates+=1
   kp=kfeatures@kb
   pending.append((kfeatures.copy(),kp.copy()))
   if t>=initial and t+10<T:kgpred.append(kp.copy());kgbase.append(g.copy());kgends.append(t+10)
   delta=abs(kp-g).reshape(3,3)
   per_region=np.linalg.norm(delta,axis=1)
   novelty=np.clip(per_region[REGION],0,3)
   if ablation=='single_node_grain':novelty=np.zeros(12)
  else:token=-1
  if ablation=='frozen_knowledge':novelty*=0
  physical=response.reshape(12,3)
  risk=np.maximum(np.clip((physical[:,0]-.12)/.4,0,1),np.clip(abs(physical[:,1])/5,0,1))
  innovation=(yy-H@prior)**2
  for n in take:
   ix=(OWNER==n)&reveal
   if ix.any():var[n]=.9*var[n]+.1*float(innovation[ix].mean())
  var+=.0004;age+=1;age[take]=0
  if t>=initial:
   sel=np.zeros(12,bool);sel[take]=True;pred.append(response.copy());local_predictions.append(local_response.copy());selected.append(sel);flags.append(ff);scores.append(ss);weights.append(ww);obsmasks.append(reveal);novel.append(novelty.copy());tokens.append(token)
   counters['selected_node_minutes']+=len(take);counters['received_scalar_values']+=int(reveal.sum())
 elapsed=time.perf_counter()-start
 pred=np.array(pred);sel=np.array(selected);fm=np.array(flags);obs=np.array(obsmasks);score=np.array(scores)
 truth=target(a['latent'])[initial:];met=metrics(pred,truth)
 faults=flatten(a['fault_kind'])[initial:]>0;label=faults&obs
 tp=int((fm&label).sum());fp=int((fm&~faults&obs).sum());fn=int((~fm&label).sum())
 met.update(fault_precision=tp/max(1,tp+fp),fault_recall=tp/max(1,tp+fn),fault_f1=2*tp/max(1,2*tp+fp+fn))
 structural=a['physical_event'][initial:,np.array(FIXED)-1];genuine=structural[:,OWNER]&~faults&obs
 met['physical_retention']=float((~fm[genuine]).mean()) if genuine.any() else None
 met['physical_window_observed']=float(sel[structural].mean()) if structural.any() else None
 all_events=read(DATA/'events.json');hits=0;events=0;delay_list=[]
 for ev in all_events:
  if ev['scene_id']!=scene_id:continue
  lo=max(initial,ev['onset_minute']);hi=min(T,ev['end_minute']);nodes=REGION==ev['region']
  if lo>=hi or not nodes.any():continue
  events+=1;where=np.flatnonzero(sel[lo-initial:hi-initial,nodes].any(1))
  if len(where):hits+=1;delay_list.append(int(where[0])*60)
 met.update(event_observation_recall=hits/max(1,events),event_observed=hits,event_total=events,first_observation_delay_s=float(np.mean(delay_list)) if delay_list else None)
 if kgends:
  reference=region_values(target(a['latent'])[kgends])/np.tile([.10,3.,.05],3)
  met['knowledge_forecast_rmse']=float(np.sqrt(np.mean((np.array(kgpred)-reference)**2)))
  met['knowledge_persistence_rmse']=float(np.sqrt(np.mean((np.array(kgbase)-reference)**2)))
 met['knowledge_updates']=knowledge_updates
 result=dict(scene_id=scene_id,seed=seed,k=k,policy=policy,ablation=ablation,domain=row['domain'],seconds=elapsed,ms_per_step=1000*elapsed/T,query_fraction=k/12,new_prototypes=born,final_prototypes=len(prototypes),**counters,**met)
 if save_trace:
  prefix=cfg.get('trace_prefix','trace')
  np.savez_compressed(RESULTS/f'{prefix}_{scene_id}_{seed}_{k}_{policy}_{ablation}.npz',prediction=pred,local_prediction=np.array(local_predictions),reference=truth,selected=sel,flags=fm,scores=score,revealed=obs,novelty=np.array(novel),tokens=np.array(tokens),physical_event=structural,knowledge_prediction=np.array(kgpred),knowledge_persistence=np.array(kgbase),knowledge_ends=np.array(kgends))
 return result
if __name__=='__main__':
 import sys
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):
  result=run(20,11,6,'Full',save_trace=True);write(RESULTS/'pilot_validation.json',result);print(result,flush=True)
