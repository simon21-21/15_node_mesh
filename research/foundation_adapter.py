"""Matched-backbone temporal-grain mixture, with frozen targets and references.

No data collection, dashboard, source dataset or old experiment is modified.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path
import numpy as np
import torch
from torch import nn

from .common import ART,TARGETS,read_json,write_json,sha256
from .memory_study import MEM,MemoryWindows
from .memory_forecast import extract
from .knowledge import summaries
from .dataset import Windows
from .evaluate import metrics
from .optimize import acceptance

OUT=MEM/'foundation_adapter'
EXPERTS=['memory_persistence','event_3_q0.5','event_5_q0.5','event_8_mean',
         'event_16_mean','event_8_q0.25','event_32_q0.25','event_5_trend0.5']


def protocol():
    OUT.mkdir(exist_ok=True)
    p=OUT/'protocol.json'
    if p.exists():return read_json(p)
    result=dict(dataset_sha256=sha256(ART/'dataset/observations.npz'),
        backbone=read_json(ART/'foundation/provenance.json'),history=300,horizon=3,
        metrics=read_json(MEM/'contract.json')['metrics']['forecast'],required=5,
        references=['strongest refitted 300-second comparator per metric','same raw Chronos backbone',
            'validation-selected backbone/persistence blend','trainable static mixture','linear context mixture'],
        runs=['static_seed11','linear_seed11','granular_seed11','granular_seed23','granular_seed37','no_knowledge_seed11'],
        budget=dict(backbone_calls_per_window=1,maximum_gate_epochs=60,early_stop_patience=12,cpu_threads_per_fit=2),
        selection='global mean of validation relative MAE and RMSE over three tasks; no test selection',
        inputs='causal memory grains, measured modality context, frozen train state prototype distances',
        outputs='explicit median and mean heads, convex mixtures of causal expert predictions',
        limitations='development test has been inspected in prior experiments; no independent field truth')
    write_json(p,result);return result


def prepare():
    protocol()
    for split in [0,1,3]:
        path=OUT/f'grains_{split}.npz'
        if path.exists():continue
        ds=MemoryWindows(split);bank,names,f,local,y,mask,support=extract(ds)
        selected=np.array([names.index(n) for n in EXPERTS])
        # State summaries use only the original causal 32-second tail and the
        # prototypes originally fitted on the train partition.
        raw,_,_=summaries(Windows(split))
        with np.load(MEM.parent/'baseline/knowledge/state_model.npz') as a:
            z=((raw-a['center'])/a['scale']).clip(-10,10)
            distances=((z[:,None]-a['prototypes'][None])**2).sum(-1)
        state=distances.argmin(1)
        knowledge=np.c_[np.eye(8)[state],np.log1p(distances)]
        np.savez_compressed(path,base=bank[selected].transpose(1,2,3,0),
            features=f,local=local,knowledge=knowledge,target=y,mask=mask,ends=ds.ends,scale=ds.scale)
        print('grains prepared',split,len(ds),flush=True)
    return 'causal features prepared'


def data(split):
    with np.load(OUT/f'grains_{split}.npz') as a:r={k:a[k] for k in a.files}
    cache=ART/f'foundation/chronos_split{split}.npz'
    report=read_json(ART/'foundation/evaluation.json')
    contract=protocol()
    if str(split) not in report['results']:
        raise RuntimeError(f'Backbone cache partition {split} is not complete')
    if report['model_provenance']!=contract['backbone'] or report['dataset_sha256']!=contract['dataset_sha256']:
        raise RuntimeError('Backbone cache provenance mismatch')
    with np.load(cache) as a:
        if not (np.array_equal(a['ends'],r['ends']) and np.array_equal(a['mask'],r['mask'])
                and np.array_equal(a['target'],r['target'])):
            raise RuntimeError('Backbone cache targets or masks differ')
        teacher=a['median']
    last=r['base'][...,0]
    difference=teacher-last
    for c in [14,15,16]:
        sc=r['scale'][:,c]
        difference[...,c]=((difference[...,c]*sc+180)%360-180)/sc
    teacher=last+difference
    r['experts']=np.concatenate([r.pop('base'),teacher[...,None]],-1).astype(np.float32)
    for c in [14,15,16]:
        d=r['experts'][...,c,:]-last[...,c,None]
        sc=r['scale'][None,:,c,None]
        r['experts'][...,c,:]=last[...,c,None]+((d*sc+180)%360-180)/sc
    # Local scale equivariance keeps the gate from learning a fixed offset
    # that becomes invalid when the sensor's operating level changes.
    delta=(r['experts']-last[...,None])/r['local'][...,None]
    f=np.concatenate([r['features'],delta],-1)
    r['features']=(np.sign(f)*np.log1p(np.abs(f))).astype(np.float32)
    return r


class Gate(nn.Module):
    def __init__(self,feature_dim,experts,kind='granular',knowledge=True):
        super().__init__();self.kind=kind;self.knowledge=knowledge;self.experts=experts
        if kind=='static':self.logits=nn.Parameter(torch.zeros(15,20,2,experts))
        else:
            self.nodes=nn.Embedding(15,8);self.channels=nn.Embedding(20,8)
            dim=feature_dim+16+16
            self.net=(nn.Linear(dim,2*experts) if kind=='linear' else
                nn.Sequential(nn.Linear(dim,96),nn.GELU(),nn.Dropout(.1),nn.Linear(96,64),nn.GELU(),nn.Linear(64,2*experts)))
            last=self.net if kind=='linear' else self.net[-1]
            nn.init.zeros_(last.weight);nn.init.zeros_(last.bias)

    def forward(self,f,k,node,channel,e):
        if self.kind=='static':logits=self.logits[node,channel]
        else:
            if not self.knowledge:k=torch.zeros_like(k)
            x=torch.cat([f,k,self.nodes(node),self.channels(channel)],-1)
            logits=self.net(x).reshape(-1,2,self.experts)
        weights=logits.softmax(-1)
        return (weights*e[:,None]).sum(-1),weights


def flat(r,observed_only=False):
    shape=r['target'].shape
    valid=r['mask'].astype(bool)
    allow=np.zeros(20,bool)
    for cs in TARGETS.values():allow[cs]=True
    valid &= allow
    # Cold-context targets remain in both training and evaluation; do not
    # silently remove unobservable target samples from the denominator.
    b,n,c=np.where(valid)
    return dict(features=torch.tensor(r['features'][b,n,c]),
        knowledge=torch.tensor(r['knowledge'][b],dtype=torch.float32),
        node=torch.tensor(n),channel=torch.tensor(c),
        experts=torch.tensor(r['experts'][b,n,c]),target=torch.tensor(r['target'][b,n,c]),
        scale=torch.tensor(r['scale'][n,c]),location=(b,n,c),shape=shape)


@torch.no_grad()
def infer(model,r):
    f=flat(r);model.eval();pred=[]
    for first in range(0,len(f['target']),8192):
        sl=slice(first,first+8192)
        args=[f[k][sl] for k in ['features','knowledge','node','channel','experts']]
        p,_=model(*args);pred.append(p.numpy())
    p=np.concatenate(pred);output=np.zeros((*r['target'].shape,2),np.float32)
    output[f['location']]=p
    return output


def error(p,y,channel,scale):
    d=p-y[:,None]
    circular=(channel>=14)&(channel<=16)
    return torch.where(circular[:,None],((d*scale[:,None]+180)%360-180)/scale[:,None],d)


def validation_score(pred,r,reference):
    med=metrics(pred[...,0],r['target'],r['mask'],r['scale'])
    mean=metrics(pred[...,1],r['target'],r['mask'],r['scale'])
    scores=[]
    for g in TARGETS:
        scores.extend([med['modalities'][g]['normalized_mae']/max(reference['modalities'][g]['normalized_mae'],.01),
            mean['modalities'][g]['normalized_rmse']/max(reference['modalities'][g]['normalized_rmse'],.01)])
    return float(np.mean(scores))


def train(kind='granular',seed=11,knowledge=True,epochs=60):
    protocol();torch.set_num_threads(2);torch.manual_seed(seed);np.random.seed(seed)
    tr,va=data(0),data(1);f=flat(tr)
    model=Gate(tr['features'].shape[-1],tr['experts'].shape[-1],kind,knowledge)
    name=f'{kind}_seed{seed}' if knowledge else f'no_knowledge_seed{seed}'
    dest=OUT/'models'/name;dest.mkdir(parents=True,exist_ok=True)
    reference=metrics(va['experts'][...,0],va['target'],va['mask'],va['scale'])
    weights=torch.zeros((len(f['target']),2))
    base=error(f['experts'][:,:1].expand(-1,2),f['target'],f['channel'],f['scale'])
    for cs in TARGETS.values():
        valid=torch.isin(f['channel'],torch.tensor(cs));count=valid.sum()
        weights[valid,0]=1/(base[valid,0].abs().mean().clamp_min(.01)*count)
        weights[valid,1]=1/(base[valid,1].square().mean().clamp_min(.0001)*count)
    weights*=len(weights)/3
    optimizer=torch.optim.AdamW(model.parameters(),lr=8e-4,weight_decay=.003)
    best=float('inf');best_epoch=0;history=[];started=time.perf_counter()
    for epoch in range(epochs):
        model.train();order=torch.randperm(len(weights));losses=[]
        for first in range(0,len(order),2048):
            at=order[first:first+2048]
            p,w=model(*[f[k][at] for k in ['features','knowledge','node','channel','experts']])
            e=error(p,f['target'][at],f['channel'][at],f['scale'][at])
            loss=(e[:,0].abs()*weights[at,0]+e[:,1].square()*weights[at,1]).mean()
            if not torch.isfinite(loss):raise RuntimeError('Nonfinite gate loss')
            optimizer.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),2.);optimizer.step()
            losses.append(float(loss.detach()))
        score=validation_score(infer(model,va),va,reference)
        row=dict(epoch=epoch+1,training_loss=float(np.mean(losses)),validation_score=score,seconds=time.perf_counter()-started)
        history.append(row)
        if score<best:
            best=score;best_epoch=epoch+1
            torch.save(dict(state=model.state_dict(),kind=kind,knowledge=knowledge,feature_dim=tr['features'].shape[-1],
                experts=tr['experts'].shape[-1],epoch=best_epoch,seed=seed,
                dataset_sha256=protocol()['dataset_sha256'],backbone=protocol()['backbone']),dest/'best.pt')
        write_json(dest/'history.json',history)
        if epoch%5==0:print(name,row,flush=True)
        if epoch+1-best_epoch>=12:break
    write_json(dest/'run.json',dict(name=name,kind=kind,seed=seed,knowledge=knowledge,epochs=len(history),
        selected_epoch=best_epoch,validation_score=best,seconds=time.perf_counter()-started,
        parameters=sum(p.numel() for p in model.parameters()),backbone_calls_per_window=1))
    return name


def load(path):
    c=torch.load(path,map_location='cpu',weights_only=True)
    if c['dataset_sha256']!=protocol()['dataset_sha256'] or c['backbone']!=protocol()['backbone']:
        raise RuntimeError('Adapter provenance mismatch')
    model=Gate(c['feature_dim'],c['experts'],c['kind'],c['knowledge']);model.load_state_dict(c['state']);model.eval()
    return model


def evaluate():
    torch.set_num_threads(2);va,te=data(1),data(3)
    references=dict(read_json(MEM/'evaluation.json')['results'])
    references['matched_raw_backbone']=metrics(te['experts'][...,-1],te['target'],te['mask'],te['scale'])
    # Simple matched-backbone calibration gets exactly the same information.
    # Choose coefficients only on validation, separately for the two estimands.
    blend=np.zeros((*te['target'].shape,2),np.float32)
    for c in [c for cs in TARGETS.values() for c in cs]:
        valid=va['mask'][...,c]>0
        if not valid.any():continue
        for head,power in [(0,1),(1,2)]:
            scores=[]
            for alpha in [0.,.25,.5,.75,1.]:
                p=va['experts'][...,0]+alpha*(va['experts'][...,-1]-va['experts'][...,0])
                e=p[...,c]-va['target'][...,c]
                if c in [14,15,16]:e=((e*va['scale'][:,c]+180)%360-180)/va['scale'][:,c]
                scores.append(float((np.abs(e[valid])**power).mean()))
            alpha=[0.,.25,.5,.75,1.][int(np.argmin(scores))]
            blend[...,c,head]=te['experts'][...,0][...,c]+alpha*(te['experts'][...,-1][...,c]-te['experts'][...,0][...,c])
    baseline_heads={}
    baseline_heads['matched_validation_blend']={
        'median':metrics(blend[...,0],te['target'],te['mask'],te['scale']),
        'mean':metrics(blend[...,1],te['target'],te['mask'],te['scale'])}
    predictions={};val_scores={}
    reference=metrics(va['experts'][...,0],va['target'],va['mask'],va['scale'])
    for path in sorted((OUT/'models').glob('*/best.pt')):
        if not (path.parent/'run.json').exists():continue
        model=load(path);pv=infer(model,va);p=infer(model,te);name=path.parent.name
        predictions[name]=p;val_scores[name]=validation_score(pv,va,reference)
        if name.startswith(('static','linear')):
            baseline_heads[name]={'median':metrics(p[...,0],te['target'],te['mask'],te['scale']),
                                  'mean':metrics(p[...,1],te['target'],te['mask'],te['scale'])}
    candidate_names=[f'granular_seed{s}' for s in [11,23,37]]
    if all(n in predictions for n in candidate_names):
        p=np.mean([predictions[n] for n in candidate_names],axis=0)
        pv=np.mean([infer(load(OUT/'models'/n/'best.pt'),va) for n in candidate_names],axis=0)
        predictions['granular_ensemble']=p;val_scores['granular_ensemble']=validation_score(pv,va,reference)
    candidates={}
    for name,p in predictions.items():
        if name.startswith(('static','linear')):continue
        report={'median':metrics(p[...,0],te['target'],te['mask'],te['scale']),
                'mean':metrics(p[...,1],te['target'],te['mask'],te['scale'])}
        rows=[]
        for g in TARGETS:
            for s,head in [('normalized_mae','median'),('normalized_rmse','mean')]:
                options=[(k,v['modalities'][g][s]) for k,v in references.items()]
                options += [(k,v[head]['modalities'][g][s]) for k,v in baseline_heads.items()]
                key,best=min(options,key=lambda v:v[1]);value=report[head]['modalities'][g][s]
                row=acceptance(f'{g}.{s}',best,value,comparable=all(k in predictions for k in ['static_seed11','linear_seed11']))
                row['baseline_name']=key;rows.append(row)
        candidates[name]=dict(results=report,acceptance=rows,wins=sum(r['win'] for r in rows),required=5,
            validation_score=val_scores[name])
        np.savez_compressed(OUT/f'{name}_predictions.npz',median=p[...,0],mean=p[...,1],target=te['target'],mask=te['mask'],ends=te['ends'])
    eligible=[n for n in candidates if n.startswith('granular')]
    selected=min(eligible,key=lambda n:val_scores[n]) if eligible else None
    result=dict(candidates=candidates,selected_on_validation=selected,baseline_heads=baseline_heads,
        raw_and_refitted_references=references,protocol=protocol(),
        achieved=bool(selected and candidates[selected]['wins']>=5))
    write_json(OUT/'evaluation.json',result)
    return dict(selected=selected,wins={n:v['wins'] for n,v in candidates.items()},achieved=result['achieved'])


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('task',choices=['prepare','train','evaluate'])
    p.add_argument('--kind',choices=['static','linear','granular'],default='granular')
    p.add_argument('--seed',type=int,default=11);p.add_argument('--epochs',type=int,default=60)
    p.add_argument('--no-knowledge',action='store_true');args=p.parse_args()
    if args.task=='prepare':print(prepare(),flush=True)
    elif args.task=='evaluate':print(evaluate(),flush=True)
    else:print(train(args.kind,args.seed,not args.no_knowledge,args.epochs),flush=True)
