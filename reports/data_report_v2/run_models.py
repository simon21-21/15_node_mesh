"""Run official TimeFilter/CATCH task adaptations with train-only scaling."""
from pathlib import Path
import sys,json,math,time,copy,hashlib
from types import SimpleNamespace
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader,TensorDataset
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.path[:0]=[str(OUT/'vendor/timefilter'),str(OUT/'vendor/catch')]
from models.TimeFilter import Model as TimeFilter
from ts_benchmark.baselines.catch.models.CATCH_model import CATCHModel
sys.stdout.reconfigure(encoding='utf-8');torch.set_num_threads(2);torch.set_num_interop_threads(2)
P=json.loads((OUT/'study_protocol.json').read_text(encoding='utf-8'));a=np.load(OUT/'study_data.npz');Z=a['z'].astype(np.float32);C=Z.shape[1];H=24
DEST=OUT/'experiments';DEST.mkdir(exist_ok=True)
def dump(name,o):(DEST/name).write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def windows(bounds,include_current=False):
 lo,hi=bounds;ends=np.arange(lo+H,hi);x=np.stack([Z[t-H:t] for t in ends]);y=Z[ends]
 return torch.tensor(x),torch.tensor(y),ends
TR,TY,tri=windows(P['train']);VA,VY,vai=windows(P['validation']);TE,EY,tei=windows(P['test'])
def tfconfig():
 return SimpleNamespace(task_name='long_term_forecast',seq_len=H,pred_len=1,c_out=C,enc_in=C,d_model=32,d_ff=64,patch_len=8,alpha=.1,top_p=.5,pos=True,n_heads=4,e_layers=1,dropout=.05)
def catchconfig():
 return SimpleNamespace(c_in=C,affine=False,subtract_last=False,patch_size=8,patch_stride=8,seq_len=H,cf_dim=16,e_layers=1,n_heads=2,d_ff=32,head_dim=8,dropout=.05,d_model=16,regular_lambda=.5,temperature=.07,individual=False,head_dropout=.05)
def masks():
 patches=H//8;L=C*patches
 out=[]
 for k in range(L):
  i=torch.arange(L);S=((i%patches==k%patches)&(i!=k)).float();T=((i>=k//patches*patches)&(i<k//patches*patches+patches)).float()
  out.append(torch.stack([S,T,1-S-T]))
 return torch.stack(out)
MASK=masks()
@torch.no_grad()
def tf_infer(model,x,batch=128):
 model.eval();ret=[]
 for i in range(0,len(x),batch):ret.append(model(x[i:i+batch],MASK,False)[0][:,0].numpy())
 return np.concatenate(ret)
def train_tf(seed,epochs=12):
 torch.manual_seed(seed);np.random.seed(seed);model=TimeFilter(tfconfig());optim=torch.optim.AdamW(model.parameters(),lr=.0005,weight_decay=.001)
 loader=DataLoader(TensorDataset(TR,TY),batch_size=64,shuffle=True,generator=torch.Generator().manual_seed(seed))
 best=1e9;bestepoch=0;history=[];start=time.perf_counter();dest=DEST/f'timefilter_{seed}';dest.mkdir(exist_ok=True)
 for epoch in range(epochs):
  model.train();losses=[]
  for x,y in loader:
   pred,aux=model(x,MASK,True);loss=nn.functional.smooth_l1_loss(pred[:,0],y)+.005*aux
   if not torch.isfinite(loss):raise RuntimeError('TimeFilter nonfinite loss')
   optim.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);optim.step();losses.append(float(loss.detach()))
  p=tf_infer(model,VA);score=float(abs(p-VY.numpy()).mean());history.append(dict(epoch=epoch+1,train_loss=float(np.mean(losses)),val_mae=score))
  if score<best:best=score;bestepoch=epoch+1;torch.save(model.state_dict(),dest/'best.pt')
  print('TimeFilter',seed,epoch+1,'val',round(score,6),'sec',round(time.perf_counter()-start,1),flush=True)
  if epoch+1-bestepoch>=4:break
 model.load_state_dict(torch.load(dest/'best.pt',weights_only=True))
 np.savez_compressed(dest/'predictions.npz',validation=tf_infer(model,VA),test=tf_infer(model,TE),val_ends=vai,test_ends=tei)
 dump(f'timefilter_{seed}/run.json',dict(seed=seed,parameters=sum(p.numel() for p in model.parameters()),epochs=len(history),selected_epoch=bestepoch,seconds=time.perf_counter()-start,history=history,config=vars(tfconfig()),architecture='official TimeFilter ICML2025',adaptation='Dataset0 29-channel minute series, 24-minute context, 1-minute response forecast; Huber loss; smaller width and one graph layer; all tuning validation only'))
 return model
@torch.no_grad()
def catch_scores(model,z,batch=128):
 model.eval();torch.manual_seed(1926);ret=np.full(z.shape,np.nan,np.float32)
 for first in range(H-1,len(z),batch):
  ends=np.arange(first,min(len(z),first+batch));x=torch.tensor(np.stack([z[t-H+1:t+1] for t in ends]))
  pred,_,_=model(x);ret[ends]=((pred[:,-1]-x[:,-1])**2).numpy()
 return ret
def train_catch(seed,epochs=5):
 torch.manual_seed(seed);np.random.seed(seed);model=CATCHModel(catchconfig());dest=DEST/f'catch_{seed}';dest.mkdir(exist_ok=True)
 # Normal-background fit uses D1; validation is a later causal portion of D1.
 fit=torch.stack([torch.tensor(Z[t-H:t]) for t in range(H,1152)]);val=torch.stack([torch.tensor(Z[t-H:t]) for t in range(1176,1440)])
 loader=DataLoader(TensorDataset(fit),batch_size=64,shuffle=True,generator=torch.Generator().manual_seed(seed))
 core=[p for n,p in model.named_parameters() if 'mask_generator' not in n];opt=torch.optim.Adam(core,lr=.0005);optm=torch.optim.Adam(model.mask_generator.parameters(),lr=.00005)
 best=1e9;history=[];start=time.perf_counter();patience=0
 for epoch in range(epochs):
  model.train();losses=[];optm.zero_grad()
  for j,(x,) in enumerate(loader):
   rec,fc,dc=model(x);normalized=model.revin_layer(x,'transform')
   fl=(fc-torch.fft.fft(normalized,dim=1)).abs().mean()
   loss=((rec-x)**2).mean()+.005*dc+.005*fl
   if not torch.isfinite(loss):raise RuntimeError('CATCH nonfinite loss')
   opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step()
   if (j+1)%5==0 or j+1==len(loader):optm.step();optm.zero_grad()
   losses.append(float(loss.detach()))
  model.eval()
  with torch.no_grad():
   vals=[]
   for first in range(0,len(val),128):
    x=val[first:first+128];rec,_,_=model(x);vals.append(float(((rec-x)**2).mean()))
  score=float(np.mean(vals));history.append(dict(epoch=epoch+1,loss=float(np.mean(losses)),validation_mse=score))
  if score<best:best=score;patience=0;torch.save(model.state_dict(),dest/'best.pt')
  else:patience+=1
  print('CATCH',seed,epoch+1,'val',round(score,6),'sec',round(time.perf_counter()-start,1),flush=True)
  if patience>=3:break
 model.load_state_dict(torch.load(dest/'best.pt',weights_only=True))
 clean=catch_scores(model,Z)
 np.savez_compressed(dest/'clean_scores.npz',scores=clean)
 dump(f'catch_{seed}/run.json',dict(seed=seed,parameters=sum(p.numel() for p in model.parameters()),seconds=time.perf_counter()-start,history=history,config=vars(catchconfig()),architecture='official CATCH ICLR2025',adaptation='24-minute windows of register features, reduced width; separate core/mask optimizers; endpoint per-channel temporal reconstruction score; no test percentile or point adjustment; D1-only fit; 80/20 within D1 validation'))
 return model
def main():
 for seed in [11,23,37]:train_tf(seed)
 for seed in [11,23,37]:train_catch(seed)
 # Matched causal baselines; Ridge hyperparameter selected only on validation.
 from sklearn.linear_model import Ridge
 baseline={'Persistence':TE[:,-1].numpy(),'LocalTrend':TE[:,-1].numpy()+((TE[:,-1]-TE[:,-4])/3).numpy()}
 vpersist=VA[:,-1].numpy()
 scores=[]
 for alpha in [.1,1,10]:
  ridge=Ridge(alpha=alpha).fit(TR.numpy().reshape(len(TR),-1),TY.numpy());pred=ridge.predict(VA.numpy().reshape(len(VA),-1));scores.append((float(abs(pred-VY.numpy()).mean()),alpha,ridge))
 score,alpha,ridge=min(scores,key=lambda r:r[0]);baseline['Ridge']=ridge.predict(TE.numpy().reshape(len(TE),-1))
 import joblib;joblib.dump(ridge,DEST/'ridge.joblib')
 np.savez_compressed(DEST/'baselines.npz',**baseline,target=EY.numpy(),test_ends=tei,val_target=VY.numpy(),val_persistence=vpersist)
 modalities=sorted(set(c['modality'] for c in P['channels']));rows=[]
 def metrics(name,p,seed=None):
  e=p-EY.numpy();row=dict(model=name,seed=seed,normalized_mae=float(abs(e).mean()),normalized_rmse=float(np.sqrt((e**2).mean())))
  for g in modalities:
   idx=[c['index'] for c in P['channels'] if c['modality']==g];sc=a['scale'][idx]
   row[g+'_mae']=float((abs(e[:,idx])*sc).mean());row[g+'_rmse']=float(np.sqrt(((e[:,idx]*sc)**2).mean()))
  rows.append(row)
 for k,v in baseline.items():metrics(k,v)
 for seed in [11,23,37]:metrics('TimeFilter',np.load(DEST/f'timefilter_{seed}/predictions.npz')['test'],seed)
 dump('forecast_metrics.json',dict(results=rows,selected_ridge_alpha=alpha,test_endpoints=len(tei),target='observed next-minute means, not simulator truth',seed_summary='3 optimizer seeds; serial test errors not independent replicates'))
 print('FORECAST COMPLETE',json.dumps(rows,ensure_ascii=False),flush=True)
if __name__=='__main__':main()
