
"""Retrain official TimeFilter/CATCH cores on the independent scene split."""
from pathlib import Path
import sys,time,json
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader,TensorDataset
from common import *
import official_cores as official
from sklearn.linear_model import Ridge
from sklearn.metrics import precision_recall_fscore_support,average_precision_score
from threadpoolctl import threadpool_limits
DEST=RESULTS/'advanced';DEST.mkdir(exist_ok=True)
with np.load(RESULTS/'model_11.npz') as f:center=f['center'];scale=f['scale'];H=f['H'];A=f['A']
def windows(split):
 xs=[];ys=[];labels=[];masks=[];scenes_out=[];ends=[]
 for row in scenes(split):
  a=load_scene(row);clean=(flatten(a['uncorrupted'])-center)/scale;obs=(flatten(a['observed'])-center)/scale;obs=np.nan_to_num(obs);fault=flatten(a['fault_kind'])>0;mask=flatten(a['mask'])
  for t in range(24,len(clean)-1,24):
   xs.append(clean[t-24:t]);ys.append(clean[t]);labels.append(fault[t]);masks.append(mask[t]);scenes_out.append(row['scene_id']);ends.append(t)
 return np.array(xs,np.float32),np.array(ys,np.float32),np.array(labels),np.array(masks),np.array(scenes_out),np.array(ends)
tr,ty,*_=windows('train');va,vy,vlabel,vmask,vscene,vends=windows('validation');te,ey,tlabel,tmask,tscene,tends=windows('test')
# Endpoint reconstruction windows include the current observation and are causal.
def fault_windows(split):
 out=[]
 for row in scenes(split):
  a=load_scene(row);obs=np.nan_to_num((flatten(a['observed'])-center)/scale)
  out.extend(obs[t-23:t+1] for t in range(24,len(obs)-1,24))
 return np.array(out,np.float32)
vf=fault_windows('validation');tf=fault_windows('test')
def infer_tf(model,x):
 model.eval();out=[]
 with torch.no_grad():
  for i in range(0,len(x),128):out.append(model(torch.tensor(x[i:i+128]),official.MASK,False)[0][:,0].numpy())
 return np.concatenate(out)
def infer_catch(model,x):
 model.eval();out=[];torch.manual_seed(1926)
 with torch.no_grad():
  for i in range(0,len(x),128):
   v=torch.tensor(x[i:i+128]);p,_,_=model(v);out.append(((p[:,-1]-v[:,-1])**2).numpy())
 return np.concatenate(out)
results=[];quality_rows=[];start=time.perf_counter()
for name,p in [('持续值',te[:,-1]),('局部趋势',te[:,-1]+(te[:,-1]-te[:,-4])/3),('子空间一步预测',(te[:,-1]@H)@A.T@H.T)]:
 for sid in np.unique(tscene):
  pick=tscene==sid;e=p[pick]-ey[pick];results.append(dict(method=name,seed=0,scene_id=int(sid),nmae=float(abs(e).mean()),nrmse=float(np.sqrt((e**2).mean()))))
# Strong residual ridge fits increments with frozen validation selection.
features=lambda x:np.c_[x[:,-1]-x[:,-2],x[:,-1]-x[:,-6],x[:,-1]-x[:,-16]]
candidates=[]
for alpha in [1,10,100]:
 reg=Ridge(alpha=alpha).fit(features(tr),ty-tr[:,-1]);score=abs(va[:,-1]+reg.predict(features(va))-vy).mean();candidates.append((score,reg))
reg=min(candidates,key=lambda x:x[0])[1];p=te[:,-1]+reg.predict(features(te))
for sid in np.unique(tscene):
 pick=tscene==sid;e=p[pick]-ey[pick];results.append(dict(method='差分岭回归',seed=0,scene_id=int(sid),nmae=float(abs(e).mean()),nrmse=float(np.sqrt((e**2).mean()))))
for seed in [11,23,37]:
 torch.manual_seed(seed);np.random.seed(seed)
 model=official.TimeFilter(official.tfconfig());opt=torch.optim.AdamW(model.parameters(),lr=.0005,weight_decay=.001);loader=DataLoader(TensorDataset(torch.tensor(tr),torch.tensor(ty)),batch_size=64,shuffle=True,generator=torch.Generator().manual_seed(seed));best=1e9;history=[]
 for epoch in range(6):
  model.train();losses=[]
  for x,y in loader:
   p,aux=model(x,official.MASK,True);loss=nn.functional.smooth_l1_loss(p[:,0],y)+.005*aux;opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step();losses.append(float(loss.detach()))
  v=infer_tf(model,va);score=float(abs(v-vy).mean());history.append(dict(epoch=epoch+1,train_loss=float(np.mean(losses)),validation_mae=score))
  if score<best:best=score;torch.save(model.state_dict(),DEST/f'timefilter_{seed}.pt')
  print('TIMEFILTER',seed,epoch+1,round(score,5),round(time.perf_counter()-start,1),flush=True)
 model.load_state_dict(torch.load(DEST/f'timefilter_{seed}.pt',weights_only=True));p=infer_tf(model,te)
 for sid in np.unique(tscene):
  pick=tscene==sid;e=p[pick]-ey[pick];results.append(dict(method='TimeFilter任务适配',seed=seed,scene_id=int(sid),nmae=float(abs(e).mean()),nrmse=float(np.sqrt((e**2).mean()))))
 np.savez_compressed(DEST/f'forecast_{seed}.npz',prediction=p,reference=ey,scene_id=tscene,ends=tends);write(DEST/f'timefilter_{seed}.json',dict(config=vars(official.tfconfig()),history=history,train_windows=len(tr),validation_windows=len(va),test_windows=len(te),split='entire independent trajectories',source='official core from V2 vendor; newly trained on extension; six epochs CPU budget'))
 torch.manual_seed(seed);model=official.CATCHModel(official.catchconfig());opt=torch.optim.Adam(model.parameters(),lr=.0005);loader=DataLoader(TensorDataset(torch.tensor(tr)),batch_size=64,shuffle=True,generator=torch.Generator().manual_seed(seed));best=1e9;history=[]
 for epoch in range(4):
  model.train();losses=[]
  for (x,) in loader:
   rec,fc,dc=model(x);norm=model.revin_layer(x,'transform');fl=(fc-torch.fft.fft(norm,dim=1)).abs().mean();loss=((rec-x)**2).mean()+.005*dc+.005*fl;opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step();losses.append(float(loss.detach()))
  # Checkpoint selection uses fault-free validation reconstruction, not fault labels.
  score=float(np.mean(infer_catch(model,va)));history.append(dict(epoch=epoch+1,train_loss=float(np.mean(losses)),validation_reconstruction_mse=score))
  if score<best:best=score;torch.save(model.state_dict(),DEST/f'catch_{seed}.pt')
  print('CATCH',seed,epoch+1,round(score,5),round(time.perf_counter()-start,1),flush=True)
 model.load_state_dict(torch.load(DEST/f'catch_{seed}.pt',weights_only=True));vs=infer_catch(model,vf);ts=infer_catch(model,tf);thgrid=np.quantile(vs[vmask],[.7,.8,.9,.95,.975,.99,.995])
 choices=[]
 for th in thgrid:
  ff=precision_recall_fscore_support(vlabel[vmask],(vs>th)[vmask],average='binary',zero_division=0)[2];choices.append((ff,float(th)))
 th=max(choices)[1]
 for sid in np.unique(tscene):
  pick=tscene==sid;mask=tmask[pick];y=tlabel[pick][mask];p=(ts[pick]>th)[mask];pr,re,f,_=precision_recall_fscore_support(y,p,average='binary',zero_division=0)
  quality_rows.append(dict(method='CATCH任务适配',seed=seed,scene_id=int(sid),precision=float(pr),recall=float(re),f1=float(f),average_precision=float(average_precision_score(y,ts[pick][mask])),threshold=th))
 np.savez_compressed(DEST/f'quality_{seed}.npz',score=ts,labels=tlabel,mask=tmask,scene_id=tscene,ends=tends);write(DEST/f'catch_{seed}.json',dict(config=vars(official.catchconfig()),history=history,training='fault-free training observations from all physical states; normal data-quality does not mean healthy structure',threshold='validation point-F1',adaptation='joint Adam for core and channel mask; endpoint time reconstruction score; not full paper protocol'))
 write(DEST/'results.json',dict(forecast=results,quality=quality_rows,protocol='24-minute contexts; disjoint trajectories; 24-minute endpoint stride; all forecast methods have same history and endpoints; CATCH endpoint reconstruction has current input',seconds=time.perf_counter()-start))
print('ADVANCED DONE',round(time.perf_counter()-start,1),flush=True)
