"""Label-free multiscale grains and validation-screened predictive relations."""
from common import *
from sklearn.linear_model import Ridge
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import adjusted_rand_score,normalized_mutual_info_score
from threadpoolctl import threadpool_limits
import sys,time

SCALE=np.tile([.10,3.,.05],3)
def parts(split):
 with np.load(RESULTS/'model_11.npz') as a:m={k:a[k] for k in a.files}
 out=[]
 for row in scenes(split):
  a=load_scene(row);x=np.nan_to_num((flatten(a['observed'])-m['center'])/m['scale'])
  response=x@m['H']@m['B']+m['bias'];g=region_values(response)/SCALE
  ref=region_values(target(a['latent']))/SCALE
  # Representative physical node is fixed from topology, without response labels.
  representative=np.array([np.flatnonzero(REGION==r)[len(np.flatnonzero(REGION==r))//2] for r in range(3)])
  ng=response.reshape(-1,12,3)[:,representative,:].reshape(-1,9)/SCALE
  ix=np.arange(30,len(g)-10,5)
  out.append(dict(scene=row['scene_id'],g=g,reference=ref,node=ng,ix=ix,state=a['state'][:,np.array(FIXED)-1].max(1)))
 return out

def predictor(p,mode):
 g=p['node'] if mode=='single_node' else p['g'];ix=p['ix']
 lags=[0,1] if mode=='single_scale' else [0,1,5,30]
 return np.concatenate([g[ix-lag] for lag in lags],axis=1)

def forecast(train,test,output_name='knowledge_forecast_example'):
 rows=[];predictions={}
 for mode in ['single_node','single_scale','no_graph','multiscale']:
  X=np.concatenate([predictor(p,mode) for p in train]);Y=np.concatenate([p['g'][p['ix']+10] for p in train])
  if mode=='no_graph':
   models=[]
   for r in range(3):
    cols=np.array([lag*9+r*3+j for lag in range(4) for j in range(3)])
    models.append((cols,Ridge(alpha=30).fit(X[:,cols],Y[:,r*3:r*3+3])))
  else:model=Ridge(alpha=30).fit(X,Y)
  for p in test:
   x=predictor(p,mode)
   pred=np.concatenate([m.predict(x[:,c]) for c,m in models],axis=1) if mode=='no_graph' else model.predict(x)
   truth=p['reference'][p['ix']+10];pers=p['g'][p['ix']]
   rows.append(dict(method=mode,scene_id=p['scene'],rmse=float(np.sqrt(np.mean((pred-truth)**2))),persistence_rmse=float(np.sqrt(np.mean((pers-truth)**2)))))
   if p['scene']==test[0]['scene']:predictions[mode]=pred
 np.savez_compressed(RESULTS/(output_name+'.npz'),**predictions,reference=test[0]['reference'][test[0]['ix']+10],ends=test[0]['ix']+10)
 return rows

def bh(ps):
 order=np.argsort(ps);ranked=np.array(ps)[order]*len(ps)/np.arange(1,len(ps)+1);ranked=np.minimum.accumulate(ranked[::-1])[::-1]
 q=np.empty(len(ps));q[order]=np.clip(ranked,0,1);return q

def relations(train,val,test):
 rng=np.random.default_rng(731);rows=[]
 for source in range(3):
  for dest in range(3):
   if source==dest:continue
   for lag in [1,5,30]:
    def matrices(p,reference=False):
     ix=p['ix'];g=p['g'];b=np.c_[g[ix,dest*3:dest*3+3],g[ix-1,dest*3:dest*3+3],g[ix-5,dest*3:dest*3+3],g[ix-30,dest*3:dest*3+3]]
     s=g[ix-lag,source*3:source*3+3]
     y=(p['reference'] if reference else g)[ix+10,dest*3+1]-g[ix,dest*3+1]
     return b,s,y
    tr=[matrices(p) for p in train];b=np.concatenate([a[0] for a in tr]);s=np.concatenate([a[1] for a in tr]);y=np.concatenate([a[2] for a in tr])
    base=Ridge(alpha=30).fit(b,y);joint=Ridge(alpha=30).fit(np.c_[b,s],y)
    va=[matrices(p) for p in val];gains=[];null=[]
    for b,s,y in va:gains.append(float(np.mean((base.predict(b)-y)**2)-np.mean((joint.predict(np.c_[b,s])-y)**2)))
    observed=float(np.mean(gains))
    for repeat in range(399):
     surrogate=[]
     for b,s,y in va:
      shift=int(rng.integers(12,len(s)-12));surrogate.append(np.mean((base.predict(b)-y)**2)-np.mean((joint.predict(np.c_[b,np.roll(s,shift,axis=0)])-y)**2))
     null.append(float(np.mean(surrogate)))
    pv=(1+np.count_nonzero(np.array(null)>=observed))/400
    tests=[]
    for p in test:
     b,s,y=matrices(p,True);e0=float(np.mean((base.predict(b)-y)**2));e1=float(np.mean((joint.predict(np.c_[b,s])-y)**2));tests.append(dict(scene_id=p['scene'],base_mse=e0,joint_mse=e1,gain=e0-e1))
    rows.append(dict(source_region=source,target_region=dest,lag_minutes=lag,validation_gain=observed,positive_validation_scenes=int(np.sum(np.array(gains)>0)),p=float(pv),test=tests))
 qs=bh([r['p'] for r in rows])
 for r,q in zip(rows,qs):r.update(q=float(q),accepted=bool(q<=.05 and r['validation_gain']>0 and r['positive_validation_scenes']>=4))
 return rows

def granularity(train,test):
 def descriptor(p):
  g=p['g'];t=p['ix'];return np.c_[g[t],g[t]-g[t-5],g[t]-g[t-30]]
 X=np.concatenate([descriptor(p) for p in train]);Y=np.concatenate([descriptor(p) for p in test]);label=np.concatenate([p['state'][p['ix']] for p in test])
 center=np.median(X,0);scale=np.maximum(np.percentile(X,75,axis=0)-np.percentile(X,25,axis=0),.08);X=(X-center)/scale;Y=(Y-center)/scale
 rows=[]
 for k in [6,12,24]:
  assignments=[]
  for seed in [11,23,37]:
   km=MiniBatchKMeans(n_clusters=k,n_init=5,random_state=seed,batch_size=256).fit(X);a=km.predict(Y);assignments.append(a)
   rows.append(dict(k=k,seed=seed,nmi_simulated_state=float(normalized_mutual_info_score(label,a)),coverage=float(np.mean(np.min(((Y[:,None]-km.cluster_centers_[None])**2).sum(-1),axis=1)<=np.quantile(np.min(((X[:,None]-km.cluster_centers_[None])**2).sum(-1),axis=1),.99))),quantization_mse=float(np.mean((Y-km.cluster_centers_[a])**2))))
  stability=float(np.mean([adjusted_rand_score(assignments[i],assignments[j]) for i in range(3) for j in range(i)]))
  for r in rows:
   if r['k']==k:r['seed_pair_ari']=stability
 return rows

def publish_grains():
 path=RESULTS/'confirmatory_trace_36_11_6_Full_none.npz'
 if not path.exists():path=RESULTS/'refined_trace_26_11_6_Full_none.npz'
 if not path.exists():path=RESULTS/'trace_26_11_6_Full_none.npz'
 with np.load(path) as a:p=a['prediction'].reshape(-1,12,3);flag=a['flags'];reveal=a['revealed'];sel=a['selected']
 quality=np.zeros((len(p),12));age=np.zeros(12)
 for t in range(len(p)):
  age+=1;age[sel[t]]=0
  for n in range(12):
   ix=OWNER==n;received=reveal[t,ix].sum();q=1-flag[t,ix].sum()/max(1,received)
   quality[t,n]=q*np.exp(-age[n]/8)
 eps=np.array([.01,.1,.005]);grains=[];total_error=[]
 def emit(v,q,level,ident):
  start=0
  def fit_segment(a,b):
   xx=np.arange(b-a);vv=v[a:b];coef=np.polyfit(xx,vv,1) if len(xx)>1 else np.vstack([np.zeros(3),vv[0]])
   fit=xx[:,None]*coef[0]+coef[1];err=np.max(abs(fit-vv)/eps)
   return coef,err
  for end in range(1,len(v)+1):
   coef,err=fit_segment(start,end)
   boundary=(end-start>30 or err>1 or (q[end-1]<.3 and end-start>1))
   if boundary:
    oldcoef,olderr=fit_segment(start,end-1);vv=v[start:end-1]
    grains.append(dict(grain_id=len(grains),level=level,object_id=ident,start_minute=start+24,end_minute=end-1+24,published_at_minute=end-1+24,support=len(vv),mean=vv.mean(0).tolist(),variance=vv.var(0).tolist(),quality=float(q[start:end-1].mean()),slope=oldcoef[0].tolist(),intercept=oldcoef[1].tolist(),max_bound_ratio=float(olderr),source_trace=path.name));total_error.append(olderr);start=end-1
  coef,err=fit_segment(start,len(v));vv=v[start:];grains.append(dict(grain_id=len(grains),level=level,object_id=ident,start_minute=start+24,end_minute=len(v)+24,published_at_minute=len(v)+24,support=len(vv),mean=vv.mean(0).tolist(),variance=vv.var(0).tolist(),quality=float(q[start:].mean()),slope=coef[0].tolist(),intercept=coef[1].tolist(),max_bound_ratio=float(err),source_trace=path.name));total_error.append(err)
 for n in range(12):emit(p[:,n],quality[:,n],'local',int(FIXED[n]))
 for r in range(3):
  ix=REGION==r;w=np.maximum(quality[:,ix],.01);v=(p[:,ix]*w[:,:,None]).sum(1)/w.sum(1)[:,None];emit(v,w.mean(1),'regional',r)
 with (RESULTS/'hierarchical_grains.jsonl').open('w',encoding='utf-8') as f:
  for g in grains:f.write(json.dumps(g,ensure_ascii=False)+'\n')
 return dict(count=len(grains),local=sum(g['level']=='local' for g in grains),regional=sum(g['level']=='regional' for g in grains),epsilon=eps.tolist(),max_bound_ratio=max(total_error),variance_definition='empirical within-grain variability, not posterior uncertainty',causality='append one current sample; if bound fails, publish previous prefix; no future access',adaptive_merge_role='downstream bounded storage; active feedback uses causal fixed-scale regional response buffers')

def main():
 final='--confirmatory' in sys.argv
 start=time.perf_counter();tr=parts('train');va=parts('validation');te=parts('confirmatory_test' if final else 'test')
 result=dict(forecast=forecast(tr,te,'confirmatory_knowledge_example' if final else 'knowledge_forecast_example'),relations=relations(tr,va,te),granularity=granularity(tr,te),grains=publish_grains(),protocol='class labels excluded from fitting, relation screening and action; test labels only evaluate NMI; relations are predictive associations, not causal damage rules',seconds=time.perf_counter()-start)
 write(RESULTS/('confirmatory_knowledge_results.json' if final else 'knowledge_results.json'),result);print('KNOWLEDGE DONE',round(result['seconds'],1),flush=True)

if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):main()
