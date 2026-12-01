"""Evaluate previously trained official cores on new untouched trajectories; no retraining."""
from common import *
import sys,torch
import official_cores as official
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits

def windows(split):
 with np.load(RESULTS/'model_11.npz') as a:c=a['center'];s=a['scale']
 x=[];y=[];fault=[];label=[];mask=[];ids=[];ends=[]
 for row in scenes(split):
  a=load_scene(row);clean=(flatten(a['uncorrupted'])-c)/s;obs=np.nan_to_num((flatten(a['observed'])-c)/s)
  for t in range(24,5759,24):x.append(clean[t-24:t]);y.append(clean[t]);fault.append(obs[t-23:t+1]);label.append(flatten(a['fault_kind'])[t]>0);mask.append(flatten(a['mask'])[t]);ids.append(row['scene_id']);ends.append(t)
 return np.array(x,np.float32),np.array(y,np.float32),np.array(fault,np.float32),np.array(label),np.array(mask),np.array(ids),np.array(ends)

def main():
 torch.set_num_threads(2);tr,ty,*_=windows('train');va,vy,*_=windows('validation');te,ey,tf,labels,mask,ids,ends=windows('confirmatory_test');dest=RESULTS/'advanced_confirmatory';dest.mkdir(exist_ok=True)
 feat=lambda x:np.c_[x[:,-1]-x[:,-2],x[:,-1]-x[:,-6],x[:,-1]-x[:,-16]]
 fits=[]
 for alpha in [1,10,100]:
  r=Ridge(alpha=alpha).fit(feat(tr),ty-tr[:,-1]);fits.append((abs(va[:,-1]+r.predict(feat(va))-vy).mean(),r))
 reg=min(fits,key=lambda v:v[0])[1]
 with np.load(RESULTS/'model_11.npz') as a:h=a['H'];A=a['A']
 rows=[]
 def evaluate(name,p,seed):
  for sid in np.unique(ids):
   e=p[ids==sid]-ey[ids==sid];rows.append(dict(method=name,seed=seed,scene_id=int(sid),nmae=float(abs(e).mean()),nrmse=float(np.sqrt(np.mean(e*e)))))
 for name,p in [('持续值',te[:,-1]),('局部趋势',te[:,-1]+(te[:,-1]-te[:,-4])/3),('子空间一步预测',(te[:,-1]@h)@A.T@h.T),('差分岭回归',te[:,-1]+reg.predict(feat(te)))]:evaluate(name,p,0)
 for seed in [11,23,37]:
  model=official.TimeFilter(official.tfconfig());model.load_state_dict(torch.load(RESULTS/f'advanced/timefilter_{seed}.pt',weights_only=True));model.eval();pp=[]
  with torch.no_grad():
   for i in range(0,len(te),128):pp.append(model(torch.tensor(te[i:i+128]),official.MASK,False)[0][:,0].numpy())
  evaluate('TimeFilter任务适配',np.concatenate(pp),seed)
  model=official.CATCHModel(official.catchconfig());model.load_state_dict(torch.load(RESULTS/f'advanced/catch_{seed}.pt',weights_only=True));model.eval();score=[];torch.manual_seed(1926)
  with torch.no_grad():
   for i in range(0,len(tf),128):
    x=torch.tensor(tf[i:i+128]);rec,_,_=model(x);score.append(((rec[:,-1]-x[:,-1])**2).numpy())
  np.savez_compressed(dest/f'quality_{seed}.npz',score=np.concatenate(score),labels=labels,mask=mask,scene_id=ids,ends=ends)
 write(dest/'results.json',dict(forecast=rows,protocol='frozen trained checkpoints; same histories, scales and evaluation endpoints as development; no fitting on final holdout'))
 print('ADVANCED HOLDOUT DONE',flush=True)

if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):main()
