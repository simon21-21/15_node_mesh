"""Common-target modality ablations with validation-fitted complementary fusion."""
from common import *
from module_studies import model
from replay import conditional_estimate
from threadpoolctl import threadpool_limits
import sys

def estimate(row,mods,m):
 a=load_scene(row);raw=np.nan_to_num((flatten(a['observed'])-m['center'])/m['scale']);mask=flatten(a['mask']);age=a['age'][:,NODE];z=np.zeros(8);P=np.eye(8)*2;local=np.zeros(C);lp=np.ones(C);gg=[];ll=[]
 for t in range(30,5750,5):
  for _ in range(5):z=m['A']@z;P=m['A']@P@m['A'].T+m['Q'];local*=m['localA'];lp+=m['localQ']
  reveal=mask[t]&np.isin(MOD,mods);z,P,_,_,w=conditional_estimate(raw[t],reveal,z,P,m,True,age[t],tau=5)
  ix=np.flatnonzero(reveal);r=m['R'][ix]/np.maximum(w[ix],.01);gain=lp[ix]/(lp[ix]+r);local[ix]+=gain*(raw[t,ix]-local[ix]);lp[ix]*=(1-gain)
  gg.append(z@m['B']+m['bias']);ll.append(local@m['Bloc']+m['locbias'])
 return np.array(gg),np.array(ll),target(a['latent'])[30:5750:5]

def main():
 m=model();rows=[];weights={};cases={'速度':[0],'距离':[1],'倾角':[2],'速度+距离':[0,1],'速度+倾角':[0,2],'距离+倾角':[1,2],'三模态':[0,1,2],'五模态':[0,1,2,3,4]}
 final='--confirmatory' in sys.argv
 for name,mods in cases.items():
  va=[estimate(row,mods,m) for row in scenes('validation')];g=np.concatenate([x[0] for x in va]);l=np.concatenate([x[1] for x in va]);y=np.concatenate([x[2] for x in va]);d=g-l;lam=np.clip(np.sum(d*(y-l),axis=0)/np.maximum(np.sum(d*d,axis=0),1e-12),0,1);weights[name]=lam.tolist()
  if final:
   frozen=np.array(read(RESULTS/'refined_fusion_results.json')['weights'][name]);assert np.allclose(lam,frozen,atol=1e-12);lam=frozen
  for row in scenes('confirmatory_test' if final else 'test'):
   g,l,y=estimate(row,mods,m)
   for method,p in [('互补融合',lam*g+(1-lam)*l),('节点局部估计',l)]:rows.append(dict(method=method,modalities=name,channels=int(np.isin(MOD,mods).sum()),scene_id=row['scene_id'],**metrics(p,y)))
  print('COMPLEMENTARY',name,flush=True)
 write(RESULTS/('confirmatory_refined_fusion_results.json' if final else 'refined_fusion_results.json'),dict(results=rows,weights=weights,protocol='same 36 physical responses, availability, frames and normalization; each modality combination has a validation-fitted convex readout; train global/local bases unchanged; weights frozen before new holdout'))

if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):main()
