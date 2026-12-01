"""Multimodal VQ temporal grains, compression accounting, causal evolving prototypes."""
from pathlib import Path
import sys,json,time,collections,math
import numpy as np
import torch
from torch import nn
from sklearn.cluster import MiniBatchKMeans
from sklearn.decomposition import PCA
from sklearn.metrics import adjusted_rand_score,normalized_mutual_info_score
OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1];E=OUT/'experiments'
a=np.load(OUT/'study_data.npz');P=json.loads((OUT/'study_protocol.json').read_text(encoding='utf-8'));Z=a['z'].astype(np.float32);H=24;C=29;D=H*C
sys.stdout.reconfigure(encoding='utf-8');torch.set_num_threads(2)
def dump(name,o):(E/name).write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def win(lo,hi,stride=1):
 ends=np.arange(lo+H,hi,stride);raw=np.stack([Z[t-H:t] for t in ends]);mu=raw.mean(1,keepdims=True);sd=np.maximum(raw.std(1,keepdims=True),.02);return ((raw-mu)/sd).reshape(-1,D),mu,sd,ends,raw
tr,_,_,_,_=win(0,2875,2);va,vm,vs,vi,vraw=win(2880,4315,6);te,tm,ts,ti,traw=win(4320,5760,24)
class VQ(nn.Module):
 def __init__(self):
  super().__init__();self.encoder=nn.Sequential(nn.Linear(D,48),nn.GELU(),nn.Linear(48,8));self.codebook=nn.Embedding(32,8);self.decoder=nn.Sequential(nn.Linear(8,48),nn.GELU(),nn.Linear(48,D))
 def forward(self,x):
  z=self.encoder(x);dist=(z[:,None]-self.codebook.weight[None]).square().sum(-1);code=dist.argmin(1);q=self.codebook(code)
  loss=(q-z.detach()).square().mean()+.25*(z-q.detach()).square().mean();straight=z+(q-z).detach()
  return self.decoder(straight),loss,code,z
results=[];start=time.perf_counter()
for seed in [11,23,37]:
 torch.manual_seed(seed);rng=np.random.default_rng(seed);model=VQ();opt=torch.optim.AdamW(model.parameters(),lr=.001,weight_decay=.0001)
 with torch.no_grad():initial=model.encoder(torch.tensor(tr)).numpy()
 km=MiniBatchKMeans(n_clusters=32,random_state=seed,n_init=3,batch_size=256).fit(initial)
 with torch.no_grad():model.codebook.weight.copy_(torch.tensor(km.cluster_centers_))
 best=1e9;history=[];beststate=None
 for epoch in range(25):
  model.train();order=rng.permutation(len(tr));losses=[]
  for first in range(0,len(order),128):
   clean=torch.tensor(tr[order[first:first+128]]);noisy=clean+torch.randn_like(clean)*.03
   pred,ql,_,_=model(noisy);loss=(pred-clean).square().mean()+.1*ql
   opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step();losses.append(float(loss.detach()))
  model.eval()
  with torch.no_grad():recon,_,_,_=model(torch.tensor(va));score=float((recon-torch.tensor(va)).square().mean())
  history.append(dict(epoch=epoch+1,training_loss=float(np.mean(losses)),validation_mse=score))
  if score<best:best=score;beststate={k:v.clone() for k,v in model.state_dict().items()};bestepoch=epoch+1
  if epoch+1-bestepoch>=6:break
 model.load_state_dict(beststate);torch.save(model.state_dict(),E/f'vq_{seed}.pt')
 with torch.no_grad():recon,_,codes,latent=model(torch.tensor(te))
 pred=recon.numpy().reshape(-1,H,C)*ts+tm;error=(pred-traw)*a['scale'][None,None]
 row=dict(model='MultimodalVQ',seed=seed,validation_mse=best,test_nrmse=float(np.sqrt(((pred-traw)**2).mean())),bytes_model=(E/f'vq_{seed}.pt').stat().st_size,parameters=sum(p.numel() for p in model.parameters()),code_usage=int(codes.unique().numel()))
 for g in sorted(set(c['modality'] for c in P['channels'])):
  idx=[c['index'] for c in P['channels'] if c['modality']==g];row[g+'_mae']=float(abs(error[:,:,idx]).mean())
 results.append(row)
 if seed==11:
  np.savez_compressed(E/'vq_reconstruction.npz',reconstructed=pred,reference=traw,codes=codes.numpy(),latent=latent.numpy(),ends=ti,mu=tm,sd=ts)
  # Explicit transport budget: code + per-variable mean/std + validity bits + timestamp.
  perwindow=1+2*C*4+math.ceil(H*C/8)+8
  rawbytes=len(ti)*H*C*4;payload=len(ti)*perwindow;modelbytes=row['bytes_model']
  coding=dict(test_windows=len(ti),raw_float32_value_bytes=rawbytes,grain_payload_bytes=payload,model_once_bytes=modelbytes,payload_only_ratio=rawbytes/payload,end_to_end_ratio=rawbytes/(payload+modelbytes),per_window_bytes=perwindow,components='uint8 code + 29 float32 means + 29 float32 stds + 696 validity bits + uint64 time; original data not deleted',horizon_crossover_windows=modelbytes/max(1,H*C*4-perwindow))
 print('VQ',seed,row['test_nrmse'],'sec',round(time.perf_counter()-start,1),flush=True)
 dump(f'vq_history_{seed}.json',history)
# Linear and vector-quantized linear bottlenecks receive the same instance normalization.
pca=PCA(n_components=8,random_state=11).fit(tr);pc=pca.transform(te);pred=pca.inverse_transform(pc).reshape(-1,H,C)*ts+tm
results.append(dict(model='PCA8',seed=11,test_nrmse=float(np.sqrt(((pred-traw)**2).mean())),bytes_model=int(pca.components_.nbytes+pca.mean_.nbytes),payload_bytes=int(len(ti)*(8*4+2*C*4+math.ceil(H*C/8)+8))))
km=MiniBatchKMeans(n_clusters=32,random_state=11,n_init=3,batch_size=256).fit(pca.transform(tr));codes=km.predict(pc);predq=pca.inverse_transform(km.cluster_centers_[codes]).reshape(-1,H,C)*ts+tm
results.append(dict(model='PCA8-VQ32',seed=11,test_nrmse=float(np.sqrt(((predq-traw)**2).mean())),bytes_model=int(pca.components_.nbytes+pca.mean_.nbytes+km.cluster_centers_.nbytes),payload_bytes=coding['grain_payload_bytes']))
dump('compression_metrics.json',dict(results=results,coding=coding,scope='24-minute nonoverlapping test blocks across 29 channels and five modalities; unit-wise errors separate; model overhead included',source='new study VQ codec motivated by recent discrete/granular representations; not an HDT or GBOC reproduction'))
# Knowledge grains use calibrated auxiliary means already available causally in Dataset0.
physical=a['observed'].copy();old=np.load(ROOT/'reports/data_report_20261027/dataset0_view.npz')['features']
for c in P['channels']:
 if c['modality'] in ('inclination','distance'):physical[:,c['index']]=old[:,P['nodes'].index(c['node_id']),3]
ranges=np.array([dict(velocity=.67,distance=12,inclination=.95,temperature=10,humidity=30)[c['modality']] for c in P['channels']])
# Equal modality mass prevents 12 velocity channels dominating two angle channels.
mass=np.array([1/math.sqrt(sum(x['modality']==c['modality'] for x in P['channels'])) for c in P['channels']])
f=(physical-physical[:1440].mean(0))/ranges*mass
sm=np.array([f[max(0,t-4):t+1].mean(0) for t in range(len(f))])
init=MiniBatchKMeans(n_clusters=8,random_state=11,n_init=5,batch_size=128).fit(sm[:2875])
prototypes=list(init.cluster_centers_);nearest=np.min(np.linalg.norm(sm[:2875,None]-init.cluster_centers_[None],axis=-1),axis=1)
radius=max(.05,float(np.quantile(nearest,.995))*2)
counts=[0]*8;tokens=[];births=[];novelrun=0;transitions=collections.Counter();last=None;distlog=[]
# Train prototypes are frozen at the end of training; later updates are prospective only.
for t,row in enumerate(sm):
 ds=np.linalg.norm(np.array(prototypes)-row,axis=1);code=int(ds.argmin());distance=float(ds[code])
 if t>=2880 and distance>radius:novelrun+=1
 else:novelrun=0
 if novelrun>=3:
  code=len(prototypes);prototypes.append(row.copy());counts.append(0);births.append(dict(time_s=(t+1)*60,token=code,nearest_distance=distance));novelrun=0
 counts[code]+=1;tokens.append(code);distlog.append(distance)
 if t>=4320 and last is not None:transitions[(last,code)]+=1
 last=code
prototypes=np.array(prototypes);tokens=np.array(tokens);state=a['states'].max(1)
rules=[]
outcount=collections.Counter()
for (u,v),n in transitions.items():outcount[u]+=n
for (u,v),n in transitions.items():
 if u==v or n<2:continue
 rules.append(dict(antecedent_token=u,consequent_token=v,support_count=n,confidence=n/outcount[u]))
semantics=[]
for k,p in enumerate(prototypes):
 top=np.argsort(abs(p))[::-1][:3]
 semantics.append(dict(token=k,observations=int(counts[k]),key_responses=[dict(node_id=P['channels'][j]['node_id'],modality=P['channels'][j]['modality'],normalized_change=float(p[j])) for j in top],birth_s=next((b['time_s'] for b in births if b['token']==k),0)))
np.savez_compressed(E/'knowledge_evolution.npz',tokens=tokens,prototype_distance=np.array(distlog),prototypes=prototypes,simulator_state=state,physical_features=physical)
dump('knowledge_metrics.json',dict(initial_prototypes=8,final_prototypes=len(prototypes),novelty_radius=radius,births=births,rules=rules,semantics=semantics,test_nmi=float(normalized_mutual_info_score(state[4320:],tokens[4320:])),test_ari=float(adjusted_rand_score(state[4320:],tokens[4320:])),definitions='grain=causal five-minute response summary + original calibration context; births need 3 consecutive novelty points; edges are observed transitions, not causal laws',ground_truth_usage='simulator state used only for final NMI/ARI diagnostic; not in clustering, token creation, thresholds or rule generation',calibration='auxiliary means use the original causally calibrated 60s features; observations unchanged'))
print('KNOWLEDGE',len(prototypes),'births',len(births),'rules',len(rules),flush=True)
