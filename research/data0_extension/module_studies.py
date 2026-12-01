
"""Independent module experiments with shared scene splits and fixed evaluation endpoints."""
from common import *
from replay import conditional_estimate
import numpy as np,json,time,sys,zlib,struct
from sklearn.linear_model import Ridge
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import precision_recall_fscore_support,average_precision_score,roc_auc_score,normalized_mutual_info_score
from sklearn.ensemble import IsolationForest
from scipy.stats import wilcoxon
from threadpoolctl import threadpool_limits
FINAL='--confirmatory' in sys.argv
TEST_SPLIT='confirmatory_test' if FINAL else 'test'
PREFIX='confirmatory_' if FINAL else ''
def model():
 with np.load(RESULTS/'model_11.npz') as a:return {k:a[k] for k in a.files}
def gather(split,stride=5):
 mm=model();xs=[];ys=[];masks=[];ids=[]
 for row in scenes(split):
  a=load_scene(row);ix=np.arange(30,5760-10,stride);xx=flatten(a['observed'])[ix];mask=flatten(a['mask'])[ix]
  xs.append((xx-mm['center'])/mm['scale']);masks.append(mask);ys.append(target(a['latent'])[ix]);ids.extend([row['scene_id']]*len(ix))
 return np.concatenate(xs),np.concatenate(masks),np.concatenate(ys),np.array(ids)
def fusion():
 m=model();tr,tm,ty,_=gather('train',5);va,vm,vy,vi=gather('validation',5);te,em,ey,ei=gather(TEST_SPLIT,5)
 results=[];cases={'速度':[0],'距离':[1],'倾角':[2],'速度+距离':[0,1],'速度+倾角':[0,2],'距离+倾角':[1,2],'三模态':[0,1,2],'五模态':[0,1,2,3,4]}
 fits={}
 for name,mods in cases.items():
  ix=np.flatnonzero(np.isin(MOD,mods));x=np.nan_to_num(tr[:,ix]);v=np.nan_to_num(va[:,ix]);test=np.nan_to_num(te[:,ix])
  def feat(x,mask):return np.c_[x*mask,mask.astype(float)]
  choices=[]
  for alpha in [1.,10.,100.]:
   reg=Ridge(alpha=alpha).fit(feat(x,tm[:,ix]),ty);val=reg.predict(feat(v,vm[:,ix]));choices.append((metrics(val,vy)['normalized_mae'],reg))
  _,reg=min(choices,key=lambda q:q[0]);fits[name]=reg
  pred=reg.predict(feat(test,em[:,ix]))
  for scene in np.unique(ei):
   pick=ei==scene;results.append(dict(experiment='fusion',method='简单拼接岭回归',modalities=name,channels=len(ix),scene_id=int(scene),**metrics(pred[pick],ey[pick])))
  np.savez_compressed(RESULTS/f'{PREFIX}fusion_ridge_{len(mods)}_{len(ix)}.npz',prediction=pred,reference=ey,scene_id=ei)
  # The conditional estimator has the same target; current revealed subset is explicit.
  predictions=[]
  for row in scenes(TEST_SPLIT):
   a=load_scene(row);raw=(flatten(a['observed'])-m['center'])/m['scale'];mask=flatten(a['mask']);age=a['age'][:,NODE];z=np.zeros(8);P=np.eye(8)*2
   for t in range(30,5750,5):
    for _ in range(5):z=m['A']@z;P=m['A']@P@m['A'].T+m['Q']
    reveal=mask[t]&np.isin(MOD,mods);yy=np.nan_to_num(raw[t])
    z,P,_,_,_=conditional_estimate(yy,reveal,z,P,m,True,age[t],tau=float(read(RESULTS/'selected_config.json')['tau']))
    predictions.append(z@m['B']+m['bias'])
  pred=np.array(predictions)
  for scene in np.unique(ei):
   pick=ei==scene;results.append(dict(experiment='fusion',method='质量约束条件融合',modalities=name,channels=len(ix),scene_id=int(scene),**metrics(pred[pick],ey[pick])))
  print('FUSION',name,flush=True)
 # Late fusion uses separately fitted physical modality experts, validation errors fix weights.
 regpred=[];valpred=[]
 for name in ['速度','距离','倾角']:
  ix=np.flatnonzero(np.isin(MOD,cases[name]));reg=fits[name]
  regpred.append(reg.predict(np.c_[np.nan_to_num(te[:,ix])*em[:,ix],em[:,ix].astype(float)]))
  valpred.append(reg.predict(np.c_[np.nan_to_num(va[:,ix])*vm[:,ix],vm[:,ix].astype(float)]))
 w=1/np.maximum(np.mean((np.array(valpred)-vy[None])**2,axis=1),1e-8);w/=w.sum(0,keepdims=True)
 pred=(np.array(regpred)*w[:,None,:]).sum(0)
 for scene in np.unique(ei):
  pick=ei==scene;results.append(dict(experiment='fusion',method='验证加权晚期融合',modalities='三模态',channels=int(np.isin(MOD,[0,1,2]).sum()),scene_id=int(scene),**metrics(pred[pick],ey[pick])))
 write(RESULTS/(PREFIX+'fusion_results.json'),dict(results=results,protocol='one common 36-response target; train 20 independent scenes; validation selects ridge alpha and late-fusion weights; test 10 independent scenes; fixed 5-min evaluation endpoints',cost='field count differs by modality availability; methods within each combination see identical values'))
def causal_scores(raw,m):
 y=np.nan_to_num(raw);pad=np.pad(y,((31,0),(0,0)),mode='edge')
 h=np.lib.stride_tricks.sliding_window_view(pad,31,axis=0)[:-1]
 med=np.median(h,axis=-1);mad=np.median(abs(h-med[:,:,None]),axis=-1)
 score=abs(y-med)/np.maximum(1.4826*mad,np.maximum(np.sqrt(m['R'])*.3,.01))
 stuck=np.zeros_like(score,bool);run=np.zeros(C,int)
 for t in range(1,len(y)):
  run=np.where(abs(y[t]-y[t-1])<1e-6,run+1,0);stuck[t]=run>=11
 return score,stuck
def fault_metrics(sc,flags,truth,valid,physical):
 p=flags&valid;lab=truth&valid;tp=(p&lab).sum();fp=(p&~lab&valid).sum();fn=(~p&lab).sum()
 pick=valid
 out=dict(precision=float(tp/max(1,tp+fp)),recall=float(tp/max(1,tp+fn)),f1=float(2*tp/max(1,2*tp+fp+fn)),average_precision=float(average_precision_score(lab[pick],sc[pick])))
 genuine=physical[:,OWNER]&~truth&valid;out['physical_retention']=float((~p[genuine]).mean())
 return out
def quality():
 m=model();tr,tm,_,_=gather('train',10);rng=np.random.default_rng(11);iforest={}
 for mod in range(5):
  vals=tr[:,MOD==mod].ravel();vals=vals[np.isfinite(vals)];pick=rng.choice(len(vals),min(20000,len(vals)),replace=False)
  clf=IsolationForest(n_estimators=80,max_samples=512,random_state=11,n_jobs=1).fit(vals[pick,None]);iforest[mod]=clf
 records={}
 for split in ['validation',TEST_SPLIT]:
  records[split]=[]
  for row in scenes(split):
   a=load_scene(row);raw=(flatten(a['observed'])-m['center'])/m['scale'];mask=flatten(a['mask']);kinds=flatten(a['fault_kind']);physical=a['physical_event'][:,np.array(FIXED)-1]
   hs,stuck=causal_scores(raw,m);ps=np.zeros_like(raw);qs=np.zeros_like(raw);fs=np.zeros_like(raw)
   z=np.zeros(8);P=np.eye(8)*2
   for t in range(len(raw)):
    prior=m['A']@z;P=m['A']@P@m['A'].T+m['Q']
    z,P,_,q,_=conditional_estimate(np.nan_to_num(raw[t]),mask[t],prior,P,m,True,a['age'][t,NODE],tau=5)
    qs[t]=q
    # Static PCA conditional residual is a separate traditional multivariate score.
    yy=np.nan_to_num(raw[t]);recon=(yy@m['H'])@m['H'].T;ps[t]=abs(yy-recon)/np.sqrt(m['R'])
   for mod in range(5):
    ix=np.flatnonzero(MOD==mod);v=np.nan_to_num(raw[:,ix]).reshape(-1,1);fs[:,ix]=-iforest[mod].score_samples(v).reshape(len(raw),len(ix))
   records[split].append(dict(scene=row,score={'Hampel':hs,'静态PCA残差':ps,'IsolationForest':fs,'条件一致性':qs},stuck=stuck,truth=kinds>0,kinds=kinds,valid=mask,physical=physical))
   ends=np.arange(24,len(raw)-1,24)
   np.savez_compressed(RESULTS/f'quality_endpoints_{row["scene_id"]}.npz',Hampel=hs[ends],PCA=ps[ends],IsolationForest=fs[ends],Consistency=qs[ends],stuck=stuck[ends],labels=(kinds>0)[ends],mask=mask[ends],physical=physical[ends],ends=ends)
   print('QUALITY',split,row['scene_id'],flush=True)
 thresholds={};results=[]
 for method,grid in [('Hampel',[2,3,4,5,7,10]),('静态PCA残差',[1.5,2,3,4,5]),('IsolationForest',[.45,.5,.55,.6,.65]),('条件一致性',[2,3,4,5,7])]:
  candidates=[]
  for th in grid:
   f1=[]
   for d in records['validation']:
    score=d['score'][method];flag=(score>th)|(d['stuck'] if method in ['Hampel','条件一致性'] else False)
    f1.append(fault_metrics(score[31:],flag[31:],d['truth'][31:],d['valid'][31:],d['physical'][31:])['f1'])
   candidates.append((float(np.mean(f1)),th))
  th=max(candidates)[1];thresholds[method]=dict(threshold=th,validation_macro_f1=max(candidates)[0])
  for d in records[TEST_SPLIT]:
   score=d['score'][method];flag=(score>th)|(d['stuck'] if method in ['Hampel','条件一致性'] else False)
   row=dict(method=method,scene_id=d['scene']['scene_id'],domain=d['scene']['domain'],threshold=th,**fault_metrics(score[31:],flag[31:],d['truth'][31:],d['valid'][31:],d['physical'][31:]))
   for kind,name in [(1,'spike'),(2,'stuck'),(3,'drift'),(4,'shift'),(5,'clock')]:
    pick=(d['kinds'][31:]==kind)&d['valid'][31:];row[name+'_recall']=float(flag[31:][pick].mean()) if pick.any() else None
   results.append(row)
 write(RESULTS/(PREFIX+'quality_results.json'),dict(results=results,thresholds=thresholds,protocol='per-channel point metrics; no point adjustment; five distinct fault types; validation-only thresholds',difficulty='spikes 2 to 6 noise SD, overlap with genuine changes; no oracle removal'))
def codec():
 m=model();rng=np.random.default_rng(11);values=[]
 for key in ['H','center','scale','B','bias']:m[key]=m[key].astype('<f4').astype(float)
 for row in scenes('train'):
  a=load_scene(row);z=(flatten(a['uncorrupted'])[::10]-m['center'])/m['scale'];values.append(z@m['H'])
 vals=np.concatenate(values);km=MiniBatchKMeans(n_clusters=32,n_init=5,random_state=11,batch_size=256).fit(vals)
 results=[];cases=[]
 for delta in [.001,.005,.02,.05]:
  delta=float(np.float32(delta));book=(np.rint(km.cluster_centers_/delta)*delta).astype('<f4').astype(float)
  eps=(np.array([.002,.04,.006,.04,.1])[MOD]*(delta/.005)**.5).astype('<f4').astype(float)
  # Float32 decoder tables and fixed dtype metadata are counted once.
  tables=struct.pack('<8sHHf',b'D0CODEC1',C,8,delta)+eps.astype('<f4').tobytes()+np.r_[m['H'].ravel(),m['center'],m['scale'],book.ravel()].astype('<f4').tobytes();tablebytes=len(tables)
  for row in scenes('test'):
   a=load_scene(row);raw=flatten(a['observed'])[24:];mask=flatten(a['mask'])[24:]
   z=np.nan_to_num((raw-m['center'])/m['scale']);lat=z@m['H'];code=np.argmin(((lat[:,None]-book[None])**2).sum(-1),axis=1).astype(np.uint8)
   residual=np.rint((lat-book[code])/delta);assert abs(residual).max()<32767
   q=residual.astype('<i2');qlat=book[code]+q*delta;pred=(qlat@m['H'].T)*m['scale']+m['center']
   # Preserve complete received observations using a quantized innovation residual.
   remain=np.rint(np.nan_to_num(raw-pred)/eps).astype('<i2');assert abs(remain).max()<32767
   restored=pred+remain*eps
   rawbuf=bytearray();coded=bytearray();states=bytearray()
   for i in range(len(raw)):
    bitmap=np.packbits(mask[i],bitorder='little').tobytes();timestamp=struct.pack('<I',(i+24)*60)
    rawbuf.extend(timestamp+bitmap+np.nan_to_num(raw[i]).astype('<f4').tobytes())
    coded.extend(timestamp+bitmap+bytes([code[i]])+q[i].tobytes()+remain[i].tobytes())
    states.extend(timestamp+bitmap+bytes([code[i]])+q[i].tobytes())
   br=zlib.compress(bytes(rawbuf),6);bc=zlib.compress(bytes(coded),6);bs=zlib.compress(bytes(states),6)
   err=abs(restored-raw);assert np.all(err[mask]<=np.broadcast_to(eps,raw.shape)[mask]/2+1e-5)
   errstate=abs((qlat-lat)@m['B'])/TARGET_SCALE
   result=dict(scene_id=row['scene_id'],delta=delta,raw_zlib_bytes=len(br),complete_codec_bytes=len(bc),state_codec_bytes=len(bs),decoder_bytes=tablebytes,state_response_decoder_bytes=tablebytes+4*(m['B'].size+m['bias'].size),complete_ratio=len(br)/(len(bc)+tablebytes),payload_complete_ratio=len(br)/len(bc),latent_dimension=8,observation_channels=29,dimensional_reduction=1-8/29,latent_nmae=float(errstate.mean()),max_observation_bound_ratio=float(np.max(err[mask]/np.broadcast_to(eps,raw.shape)[mask])))
   results.append(result)
   if abs(delta-.005)<1e-7 and row['scene_id']==26:
    (RESULTS/'complete_observation_codec.bin').write_bytes(bc);(RESULTS/'fusion_state_codec.bin').write_bytes(bs);(RESULTS/'codec_tables.bin').write_bytes(tables)
    decoded=zlib.decompress(bc);per=4+4+1+16+58
    assert len(decoded)==len(raw)*per
    # Independent decoding validates the serialized uint8/int16 layout.
    rr=[]
    for off in range(0,len(decoded),per):
     c=decoded[off+8];qq=np.frombuffer(decoded,dtype='<i2',count=8,offset=off+9)
     er=np.frombuffer(decoded,dtype='<i2',count=29,offset=off+25)
     state=book[c]+qq*delta;rr.append((state@m['H'].T)*m['scale']+m['center']+er*eps)
    assert np.allclose(np.array(rr)[mask],restored[mask],atol=1e-6)
    from decode_codec import decode
    decoded_values,decoded_mask,decoded_time=decode(tables,bc)
    assert np.array_equal(decoded_mask,mask) and np.array_equal(decoded_time,np.arange(24,5760)*60)
    assert np.allclose(decoded_values[mask],restored[mask],atol=1e-9)
    (RESULTS/'state_response_decoder_tables.bin').write_bytes(tables+np.r_[m['B'].ravel(),m['bias']].astype('<f4').tobytes())
    np.savez_compressed(RESULTS/'codec_example.npz',reference=raw,reconstructed=restored,mask=mask,latent=lat,decoded_latent=qlat)
 write(RESULTS/'codec_results.json',dict(results=results,protocol='same zlib level, timestamps, validity and all 29 received fields; decoder tables counted once; observation residual guarantees an explicit per-modality error bound',full_packet_bytes=83,roundtrip='passed',state_scope='fusion-state stream separately reported; not called complete raw observation compression'))
if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):
  {'fusion':fusion,'quality':quality,'codec':codec}[sys.argv[-1]]()
