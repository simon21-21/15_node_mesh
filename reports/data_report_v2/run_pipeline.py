
"""Execute the quality-to-multimodal-codec pipeline and serialize its transport payload."""
from pathlib import Path
import ast,json,struct
import numpy as np
import torch
from torch import nn
O=Path(__file__).resolve().parent;E=O/'experiments';D=696;H=24;C=29
tree=ast.parse((O/'run_granules.py').read_text(encoding='utf-8-sig'))
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='VQ')
exec(compile(ast.Module(body=[cls],type_ignores=[]),str(O/'run_granules.py'),'exec'))
s=np.load(O/'study_data.npz');z=s['z'];fault=np.load(E/'fault_QualityFusion.npz');ends=np.arange(4344,5760,24);ref=np.stack([z[t-24:t] for t in ends])
model=VQ();model.load_state_dict(torch.load(E/'vq_11.pt',weights_only=True));model.eval()
results=[]
for name,series in [('uncorrupted',z),('fault_no_gate',fault['corrupted']),('quality_then_codec',fault['cleaned'])]:
 raw=np.stack([series[t-24:t] for t in ends]).astype(np.float32);mu=raw.mean(1,keepdims=True);sd=np.maximum(raw.std(1,keepdims=True),.02)
 norm=((raw-mu)/sd).reshape(-1,D)
 with torch.no_grad():recon,_,codes,_=model(torch.tensor(norm))
 pred=recon.numpy().reshape(-1,24,29)*sd+mu
 row=dict(pipeline=name,seed=11,windows=len(ends),normalized_rmse=float(np.sqrt(((pred-ref)**2).mean())),normalized_mae=float(abs(pred-ref).mean()))
 for mod in ['velocity','distance','inclination','temperature','humidity']:
  ch=[c['index'] for c in json.loads((O/'study_protocol.json').read_text(encoding='utf-8'))['channels'] if c['modality']==mod]
  row[mod+'_mae']=float((abs(pred-ref)[:,:,ch]*s['scale'][ch]).mean())
 results.append(row)
 if name=='quality_then_codec':
  payload=bytearray()
  for i,t in enumerate(ends):
   valid=s['mask'][t-24:t]&~fault['flags'][t-24:t]
   payload.extend(struct.pack('<BQ',int(codes[i]),int(t*60)))
   payload.extend(mu[i].astype('<f4').tobytes());payload.extend(sd[i].astype('<f4').tobytes())
   payload.extend(np.packbits(valid.ravel(),bitorder='little').tobytes())
  (E/'quality_fused_grains.bin').write_bytes(payload)
  assert len(payload)==328*len(ends)
  # Decode independently and reconstruct, including metadata and validity mask.
  decoded=[];validn=0
  for off in range(0,len(payload),328):
   code,stamp=struct.unpack_from('<BQ',payload,off);m=np.frombuffer(payload,dtype='<f4',count=29,offset=off+9);sd2=np.frombuffer(payload,dtype='<f4',count=29,offset=off+125)
   bits=np.unpackbits(np.frombuffer(payload,dtype=np.uint8,count=87,offset=off+241),bitorder='little')[:696];validn+=bits.sum()
   with torch.no_grad():v=model.decoder(model.codebook(torch.tensor([code]))).numpy().reshape(24,29)
   decoded.append(v*sd2+m)
  assert np.allclose(np.array(decoded),pred,atol=2e-5)
  np.savez_compressed(E/'quality_fusion_pipeline.npz',reconstructed=pred,reference=ref,codes=codes.numpy(),ends=ends,valid_bits=np.packbits(np.stack([s['mask'][t-24:t]&~fault['flags'][t-24:t] for t in ends]),axis=None,bitorder='little'))
report=dict(results=results,payload_bytes=len(payload),bytes_per_window=328,payload_roundtrip='passed',layout='little endian: uint8 code, uint64 end_time_s, float32[29] mean, float32[29] sd, packed LSB-first validity[696]',model='vq_11.pt; trained only on original train segment',source='fault_QualityFusion.npz; no original mutations; restored values carry zero validity bit')
(E/'fusion_pipeline_metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
