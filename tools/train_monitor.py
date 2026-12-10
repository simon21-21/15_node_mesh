"""Recorded normal sessions -> fully trained causal TCN -> float32 ESP32 bundle.

Training requires NumPy/PyTorch, not the lightweight gateway dashboard.
No data/ recordings are selected automatically. Synthetic weights cannot export.
"""
from __future__ import annotations
import argparse,copy,hashlib,json,math,os,pathlib,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import numpy as np
import torch
from torch.nn import functional as F
from monitor_data import FLOORS,load_sessions,atomic_json
import deep_monitor as net

def tag(bundle):
    return int(hashlib.sha256(json.dumps({k:v for k,v in bundle.items() if k!='tag'},sort_keys=True).encode()).hexdigest()[:8],16) or 1

def predict(model,arrays,batch=128):
    model.eval();ys=[]
    with torch.no_grad():
        for start in range(0,len(arrays[0]),batch):
            ys.append(model(torch.from_numpy(arrays[0][start:start+batch]),torch.from_numpy(arrays[1][start:start+batch])).cpu().numpy())
    return np.concatenate(ys)

def evaluate(model,arrays,d):
    y=predict(model,arrays)[:,:d];prior=arrays[3];target=arrays[2]
    errors=np.clip(prior+np.clip(y,-8,8),-8,8)-(prior+target)
    return dict(normalized_delta_mae=float(np.mean(np.abs(errors))),persistence_mae=float(np.mean(np.abs(target))),transitions=len(y))

def fit_arrays(train,validation,d,epochs=20,lr=.001,seed=17,attention=True,blocks=4,checkpoint=None,identity=None,resume=None):
    torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
    model=net.DeepMonitor(seed=seed,attention=attention,blocks=blocks)
    optimizer=torch.optim.AdamW(model.parameters(),lr=lr,weight_decay=1e-4)
    start=0;best=None;best_loss=math.inf;history=[]
    if resume:
        saved=torch.load(resume,map_location='cpu',weights_only=True)
        if saved['schema']!=net.SCHEMA or saved['identity']!=identity or saved['attention']!=attention or saved['blocks']!=blocks:
            raise ValueError('Resume data/model mismatch')
        model.load_state_dict(saved['state']);optimizer.load_state_dict(saved['optimizer'])
        for group in optimizer.param_groups:group['lr']=lr
        start=saved['epochs'];best=saved['best'];best_loss=saved['best_loss'];history=saved['history']
    x=torch.from_numpy(train[0]);lengths=torch.from_numpy(train[1]);target=torch.from_numpy(train[2])
    for epoch in range(start,start+epochs):
        model.train();order=torch.randperm(len(x),generator=torch.Generator().manual_seed(seed+epoch));losses=[]
        reset_rng=torch.Generator().manual_seed(seed+epoch+50000)
        for ids in order.split(64):
            optimizer.zero_grad(set_to_none=True)
            # Hardware probes/settings regularly reset temporal context. Train
            # all branches on short contexts too, while keeping the same target.
            active=torch.minimum(lengths[ids],torch.randint(8,65,(len(ids),),generator=reset_rng))
            mask=torch.arange(64)[None,:]>=64-active[:,None]
            batch=x[ids]*mask[:,:,None]
            y=model(batch,active)[:,:d]
            loss=F.huber_loss(y,target[ids],delta=1)
            loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            optimizer.step()
            with torch.no_grad():
                for p in model.parameters():p.clamp_(-8,8)
            losses.append(float(loss.detach()))
        value=evaluate(model,validation,d)['normalized_delta_mae']
        if value<best_loss:best_loss=value;best=copy.deepcopy(model.state_dict())
        history.append(dict(epoch=epoch+1,train_huber=float(np.mean(losses)),validation_mae=value))
        if checkpoint:
            path=pathlib.Path(checkpoint);path.parent.mkdir(parents=True,exist_ok=True)
            temp=path.with_suffix(path.suffix+'.tmp')
            with temp.open('wb') as stream:
                torch.save(dict(schema=net.SCHEMA,identity=identity,state=model.state_dict(),optimizer=optimizer.state_dict(),
                    epochs=epoch+1,best=best,best_loss=best_loss,history=history,attention=attention,blocks=blocks),stream)
                stream.flush();os.fsync(stream.fileno())
            temp.replace(path)
    model.load_state_dict(best);model.eval()
    return model,history,start+epochs

def calibration(model,validation,d):
    prediction=predict(model,validation)[:,:d];prior=validation[3]
    error=np.abs(np.clip(prior+np.clip(prediction,-8,8),-8,8)-(prior+validation[2]))
    # One fixed normal residual-noise scale, NOT another installation baseline.
    return np.maximum(.25,np.quantile(error,.995,axis=0)/3.5).astype(np.float32).tolist()

def train(manifest,output,epochs=20,lr=.001,allow_synthetic=False,resume=None,cadences=(1,2,4)):
    spec,sessions,audit=load_sessions(manifest,allow_synthetic)
    d=len(FLOORS[spec['sensor']]);normal=np.asarray([x for _,split,points in sessions if split=='train' for _,x in points],np.float32)
    reference=np.median(normal,axis=0);scales=np.maximum(FLOORS[spec['sensor']],np.median(np.abs(normal-reference),axis=0)/.6745).astype(np.float32)
    arrays={split:net.pack([points for _,part,points in sessions if part==split],reference,scales,split=='train',cadences if split=='train' else (1,)) for split in ('train','validation','test')}
    if any(len(a[0])<32 for a in arrays.values()):raise ValueError('Need >=32 valid causal windows in each split')
    audit_hash=hashlib.sha256(json.dumps(audit,sort_keys=True).encode()).hexdigest()
    identity=dict(audit_hash=audit_hash,node=spec['node'],sensor=spec['sensor'],cadences=list(cadences))
    model,history,total=fit_arrays(arrays['train'],arrays['validation'],d,epochs,lr,checkpoint=str(output)+'.checkpoint.pt',identity=identity,resume=resume)
    result=dict(schema=net.SCHEMA,node=spec['node'],sensor=spec['sensor'],dimensions=d,
        reference=reference.tolist(),scale=scales.tolist(),prediction_scale=calibration(model,arrays['validation'],d),
        parameters=net.parameters(model),audit=audit,audit_hash=audit_hash,epochs=total,
        synthetic=bool(spec.get('synthetic')),provenance=spec['provenance'],history=history,
        architecture=dict(**net.complexity(),channels=16,dilations=[1,2,4,8],kernel=3,blocks=4,
            time_gap_input=True,attention=True,cadence_augmentation=list(cadences),
            history_reset_augmentation=[8,64],
            optimizer='AdamW',training_loss='Huber(delta=1)',online_half_life_hours=6),
        validation=evaluate(model,arrays['validation'],d),test=evaluate(model,arrays['test'],d),deployment_approved=False)
    result['tag']=tag(result);atomic_json(output,result);return result

def cpp_array(value):
    if isinstance(value,(list,tuple)):return '{'+','.join(cpp_array(x) for x in value)+'}'
    if not math.isfinite(value):raise ValueError('Non-finite model parameter')
    return f'{float(value):.9e}f'

def cpp_initializer(s):
    """Low-level serializer used by runtime parity tests; export enforces provenance."""
    d=s['dimensions'];p=s['parameters']
    if len(p['blocks'])!=4:raise ValueError('Deployment requires exactly four residual blocks')
    # Tensor shape validation runs before producing a compilable declaration.
    model=net.DeepMonitor();net.load_parameters(model,p)
    fields=[str(s['tag'])+'u',str(s['node']),str(s['sensor']),str(d),cpp_array(s['reference']+[0.]*(7-d)),
        cpp_array(s['scale']+[1.]*(7-d)),cpp_array(s['prediction_scale']+[1.]*(7-d)),cpp_array(p['stem']),cpp_array(p['stemBias'])]
    blocks=[]
    for b in p['blocks']:
        blocks.append('{'+','.join(cpp_array(b[k]) for k in ['depth1','depth1Bias','point1','point1Bias','depth2','depth2Bias','point2','point2Bias'])+'}')
    fields.append('{'+','.join(blocks)+'}')
    fields += [cpp_array(p[k]) for k in ['attention','embedding','embeddingBias','output']]
    return '{'+','.join(fields)+'}'

def export(bundles,output,approve=False):
    if not approve:raise ValueError('Review validation/test results before --approve-deployment')
    specs=[json.loads(pathlib.Path(p).read_text(encoding='utf-8')) for p in bundles];keys=set()
    text=['#pragma once','#include "MonitorParameters.h"','namespace Learning {']
    for index,s in enumerate(specs):
        if s['schema']!=net.SCHEMA or s['synthetic']:raise ValueError('Synthetic/unrecognized model cannot be deployed')
        if s.get('tag')!=tag(s):raise ValueError('Bundle was modified or corrupted after training')
        sensor=int(s['sensor']);node=int(s['node']);d=len(FLOORS[sensor])
        if not 1<=node<=15 or s['dimensions']!=d:raise ValueError('Feature schema mismatch')
        if len(s['reference'])!=d or len(s['scale'])!=d or len(s['prediction_scale'])!=d:raise ValueError('Normalization shape mismatch')
        if any(not math.isfinite(x) or x<f for x,f in zip(s['scale'],FLOORS[sensor])) or any(not math.isfinite(x) or x<.25 for x in s['prediction_scale']):raise ValueError('Invalid normalization scales')
        if (node,sensor) in keys:raise ValueError('Duplicate node/sensor')
        keys.add((node,sensor));text.append(f'static const MonitorParameters monitor{index}='+cpp_initializer(s)+';')
    text.append('inline const MonitorParameters* trainedMonitor(unsigned node,unsigned sensor) {')
    for i,s in enumerate(specs):text.append(f'if(node=={s["node"]} && sensor=={s["sensor"]}) return &monitor{i};')
    text+=['return nullptr;','}','}'];path=pathlib.Path(output);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text('\n'.join(text)+'\n',encoding='utf-8');temp.replace(path)
    atomic_json(str(path)+'.manifest.json',dict(approved_on_export=True,tags=[s['tag'] for s in specs],schema=net.SCHEMA,header_sha256=hashlib.sha256(path.read_bytes()).hexdigest()))

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    t=sub.add_parser('train');t.add_argument('--manifest',required=True);t.add_argument('--output',required=True)
    t.add_argument('--epochs',type=int,default=20);t.add_argument('--lr',type=float,default=.001)
    t.add_argument('--allow-synthetic',action='store_true');t.add_argument('--resume')
    e=sub.add_parser('export');e.add_argument('--bundle',action='append',required=True);e.add_argument('--output',required=True);e.add_argument('--approve-deployment',action='store_true')
    args=parser.parse_args()
    if args.command=='train':
        if not 1<=args.epochs<=10000 or not 0<args.lr<=.1:parser.error('Invalid epochs/lr')
        result=train(args.manifest,args.output,args.epochs,args.lr,args.allow_synthetic,args.resume)
        print(json.dumps({k:result[k] for k in ['epochs','validation','test','synthetic','architecture']},ensure_ascii=False))
    else:export(args.bundle,args.output,args.approve_deployment)
if __name__=='__main__':main()
