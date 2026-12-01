"""Derive 60-second multimodal study arrays from immutable Dataset0 streams."""
from pathlib import Path
import csv,gzip,json,sys,hashlib,time
import numpy as np
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding='utf-8')
def write(name,o):(OUT/name).write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf-8')
m=json.loads((ROOT/'cave_monitor/data/Dataset0/manifest.json').read_text(encoding='utf-8'))
ids=m['fixed_ids'];ni={n:j for j,n in enumerate(ids)};T=5760
sums=np.zeros((T,12,5));weights=np.zeros_like(sums);latent=np.zeros((T,12,2));lweights=np.zeros_like(latent);states=np.zeros((T,12),np.int8);wet=np.zeros((T,12));count=np.zeros((T,12),np.int32)
start=time.time();rows=0;invalid=0
with gzip.open(ROOT/'cave_monitor/data/Dataset0/observations.csv.gz','rt',encoding='utf-8',newline='') as rf,gzip.open(ROOT/'cave_monitor/data/Dataset0/ground_truth.csv.gz','rt',encoding='utf-8',newline='') as gf:
 r=csv.reader(rf);g=csv.reader(gf);next(r);next(g)
 for a,b in zip(r,g,strict=True):
  rows+=1;assert a[0]==b[0];n=int(a[2]);invalid+=a[7]!='1'
  if n not in ni:continue
  t=int(float(a[1])//60);j=ni[n];w=float(a[6]);states[t,j]=max(states[t,j],int(b[6]));count[t,j]+=1
  if a[7]!='1':continue
  vals=[a[8],a[11] or a[12],a[13],a[14],a[15]]
  # channel order: vibration, heterogeneous auxiliary, temperature, humidity, wet
  for k,v in enumerate(vals):
   if v:sums[t,j,k]+=w*float(v);weights[t,j,k]+=w
  latent[t,j,0]+=w*float(b[3]);lweights[t,j,0]+=w
  if a[11] or a[12]:latent[t,j,1]+=w*float(b[4]);lweights[t,j,1]+=w
  if rows%500000==0:print('processed',rows,'seconds',round(time.time()-start,1),flush=True)
assert rows==m['rows'] and invalid==m['invalid_rows']
v=np.divide(sums,weights,out=np.full_like(sums,np.nan),where=weights>0)
truth=np.divide(latent,lweights,out=np.full_like(latent,np.nan),where=lweights>0)
channels=[];arrays=[];lats=[]
for k in range(4):
 for j,n in enumerate(ids):
  if not np.isfinite(v[:,j,k]).any():continue
  kind='velocity' if k==0 else 'inclination' if k==1 and n in (4,5) else 'distance' if k==1 else 'temperature' if k==2 else 'humidity'
  channels.append(dict(index=len(channels),node_id=n,modality=kind,unit=dict(velocity='mm/s',inclination='deg',distance='mm',temperature='degC',humidity='%RH')[kind],sensor_model='WTVB02' if k==0 else 'HWT901B-485' if kind=='inclination' else 'SGF' if kind=='distance' else 'FST100-2001'))
  arrays.append(v[:,j,k]);lats.append(truth[:,j,k] if k<2 else v[:,j,k])
x=np.array(arrays,dtype=np.float32).T;target=np.array(lats,dtype=np.float32).T;mask=np.isfinite(x)
train_end=2875;center=np.nanmedian(x[:train_end],axis=0);scale=np.nanpercentile(x[:train_end],75,axis=0)-np.nanpercentile(x[:train_end],25,axis=0)
floors=np.array([dict(velocity=.02,inclination=.02,distance=.1,temperature=.1,humidity=.5)[c['modality']] for c in channels])
scale=np.maximum(scale,floors);filled=np.where(mask,x,center).copy()
for t in range(1,T):filled[t]=np.where(mask[t],filled[t],filled[t-1])
z=(filled-center)/scale
np.savez_compressed(OUT/'study_data.npz',observed=x,latent=target,mask=mask,z=z,center=center,scale=scale,states=states,wet=v[:,:,4],node_features=v,weights=weights,counts=count)
sources={}
for n in ['observations.csv.gz','ground_truth.csv.gz','features_60s.csv.gz']:
 p=ROOT/'cave_monitor/data/Dataset0'/n;sources[n]=hashlib.sha256(p.read_bytes()).hexdigest()
write('study_protocol.json',dict(name='Dataset0 multimodal study',simulated=True,aggregation_seconds=60,aggregation='interval-weighted right-endpoint; window edge quadrature <=3s',channels=channels,modalities=sorted(set(c['modality'] for c in channels)),nodes=ids,train=[0,2875],validation=[2880,4315],test=[4320,5760],history=24,horizon=1,purge_seconds=300,source_hashes=sources,source_rows=rows,invalid_rows=invalid,normalization='train-only median/IQR with measurement-scale floors; no global normalization',hardware_correction='all 15 vibration devices WTVB02 per user confirmation; raw legacy model strings preserved',active_sensing='minute-level sensor admission experiment; does not replace 0.5/1/3s device sampling',labels='simulator latent state used for evaluation only; injected faults separate from physical state'))
print('READY',x.shape,dict(zip(*np.unique([c['modality'] for c in channels],return_counts=True))),flush=True)
