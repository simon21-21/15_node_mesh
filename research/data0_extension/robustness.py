"""Controlled extra missingness/noise on the unchanged test trajectories."""
from common import *
from replay import conditional_estimate
from module_studies import model
from threadpoolctl import threadpool_limits
import sys,time

def main():
 start=time.perf_counter();m=model();lam=np.array(read(RESULTS/'fusion_weight_11.json')['weight']);rows=[]
 for seed in [601,907]:
  for row in scenes('test'):
   a=load_scene(row);physical=flatten(a['observed']);mask=flatten(a['mask']);truth=target(a['latent']);age=a['age'][:,NODE]
   rng=np.random.default_rng(seed+row['scene_id']);noise=rng.normal(size=physical.shape);uniform=rng.random(physical.shape)
   for drop in [0.,.15,.35,.55]:
    for multiplier in [1.,2.,4.]:
     sigma=np.array([.003,.08,.012,.08,.2])[MOD]*np.sqrt(multiplier**2-1)
     y=np.nan_to_num((physical+noise*sigma-m['center'])/m['scale']);valid=mask&(uniform>=drop);z=np.zeros(8);P=np.eye(8)*2;local=np.zeros(C);lp=np.ones(C);pg=[];pl=[];pr=[];ref=[]
     for t in range(30,5750,5):
      for _ in range(5):z=m['A']@z;P=m['A']@P@m['A'].T+m['Q'];local*=m['localA'];lp+=m['localQ']
      z,P,_,_,w=conditional_estimate(y[t],valid[t],z,P,m,True,age[t],tau=5)
      ix=np.flatnonzero(valid[t]);rv=m['R'][ix]/np.maximum(w[ix],.01);gain=lp[ix]/(lp[ix]+rv);local[ix]+=gain*(y[t,ix]-local[ix]);lp[ix]*=(1-gain)
      g=z@m['B']+m['bias'];l=local@m['Bloc']+m['locbias'];h=lam*g+(1-lam)*l
      pg.append(g);pl.append(l);pr.append(h);ref.append(truth[t])
     for name,pred in [('global',pg),('local',pl),('hybrid',pr)]:rows.append(dict(method=name,scene_id=row['scene_id'],seed=seed,extra_missing=drop,noise_multiplier=multiplier,**metrics(np.array(pred),np.array(ref))))
   print('ROBUSTNESS',seed,row['scene_id'],flush=True)
 write(RESULTS/'robustness_results.json',dict(results=rows,protocol='same frames, perturbation arrays and targets across methods; extra dropout acts on already corrupted observations; added Gaussian noise relative to configured reference noise, not a claim to multiply every heterogeneous component exactly; weights frozen from validation',seconds=time.perf_counter()-start))

if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):main()
