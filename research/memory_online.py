"""Causal expert-risk adaptation inside temporal memory grains.

Past forecast errors are evaluated at the same three-second horizon using
only values already revealed inside the input. Future test targets never
enter the risk updates. Hyperparameters are chosen on validation only.
"""
from __future__ import annotations

import time
import numpy as np

from .common import ART,TARGETS,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze
from .memory_forecast import compact_events,masked_quantile
from .evaluate import metrics


def expert_bank(value,clock,valid,query):
    ranks=np.cumsum(valid[...,::-1],axis=-1)[...,::-1]
    idx=np.where(valid,np.arange(value.shape[-1]),-1).max(-1)
    last=np.take_along_axis(value,np.maximum(idx,0)[...,None],axis=-1)[...,0]
    last=np.where(idx>=0,last,0.)
    bank=[last];names=['persistence']
    for k in [3,5,8,16,32]:
        use=valid&(ranks<=k);cnt=use.sum(-1).clip(1)
        median=masked_quantile(value,use,.5)
        bank.append(median);names.append(f'median_{k}')
        mean=(value*use).sum(-1)/cnt
        bank.append(mean);names.append(f'mean_{k}')
        tm=(clock*use).sum(-1)/cnt;dt=clock-tm[...,None]
        slope=((value-mean[...,None])*dt*use).sum(-1)/(dt**2*use).sum(-1).clip(1.)
        for damping in [.25,.5,1.]:
            pred=last+damping*slope*(query-np.take_along_axis(clock,np.maximum(idx,0)[...,None],axis=-1)[...,0])
            bank.append(pred);names.append(f'trend_{k}_{damping}')
        q1=masked_quantile(value,use,.25);q3=masked_quantile(value,use,.75)
        trimmed=use&(value>=q1[...,None])&(value<=q3[...,None])
        pred=(value*trimmed).sum(-1)/trimmed.sum(-1).clip(1)
        bank.append(np.where(trimmed.any(-1),pred,last));names.append(f'trimmed_{k}')
    return np.array(bank,np.float32),names


def components(x,m,scale,horizon=3):
    value,clock,valid=compact_events(x,m,scale)
    current=x.shape[1]-1
    bank,names=expert_bank(value,clock,valid,np.full(value.shape[:-1],current+horizon))
    errors=[];ages=[];weights=[]
    # Targets here are past observations inside the input window, not the
    # held-out future observations used by the experiment scorer.
    for i in range(16,32):
        query=clock[...,i]
        seen=valid&(clock<=query[...,None]-horizon)
        past,_=expert_bank(value,clock,seen,query)
        error=past-value[...,i][None]
        error[...,14:17]=((error[...,14:17]*scale[None,None,:,14:17]+180)%360-180)/scale[None,None,:,14:17]
        errors.append(np.abs(error));ages.append(current-query)
        weights.append(valid[...,i]&(seen.sum(-1)>=2))
    return bank,names,np.stack(errors,-1),np.stack(ages,-1),np.stack(weights,-1)


def combine(bank,errors,ages,valid,tau,eta,power):
    w=np.exp(-ages/tau)*valid
    denominator=w.sum(-1).clip(1e-8)
    risk=(np.minimum(errors,1e5)**power*w[None]).sum(-1)/denominator[None]
    baseline=risk[0]
    # The scale is derived exclusively from observed historical prediction
    # error. A weak persistence prior handles empty or nearly tied histories.
    temperature=np.maximum(np.median(risk,axis=0),.01**power)
    logits=-eta*(risk-risk.min(0))/temperature[None]
    logits[0]+=.1
    p=np.exp(logits.clip(-80,0));p/=p.sum(0)
    if power==2:
        result=(p*bank).sum(0)
    else:
        order=np.argsort(bank,axis=0)
        cumulative=np.cumsum(np.take_along_axis(p,order,axis=0),axis=0)
        where=(cumulative>=.5).argmax(0)
        sorted_values=np.take_along_axis(bank,order,axis=0)
        result=np.take_along_axis(sorted_values,where[None],axis=0)[0]
    return np.where(valid.any(-1),result,bank[0]).astype(np.float32)


def predictions(ds,settings):
    # Compute the expensive historical expert errors once per batch, then use
    # the same components for every validation setting and both estimands.
    result={(tau,eta,power):[] for tau,eta in settings for power in [1,2]}
    yy=[];mm=[]
    for start in range(0,len(ds),24):
        rows=[ds[i] for i in range(start,min(start+24,len(ds)))]
        x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
        bank,names,e,ages,valid=components(x,m,ds.scale)
        for key in result:
            tau,eta,power=key;result[key].append(combine(bank,e,ages,valid,tau,eta,power))
        yy.extend(r[3] for r in rows);mm.extend(r[4] for r in rows)
    return {k:np.concatenate(v) for k,v in result.items()},np.array(yy),np.array(mm)


def run():
    freeze();start=time.perf_counter();va,te=MemoryWindows(1),MemoryWindows(3)
    settings=[(tau,eta) for tau in [10.,30.,120.] for eta in [1.,5.,20.]]
    pv,yv,mv=predictions(va,settings);choices={};validation=[]
    val_report={k:metrics(p,yv,mv,va.scale) for k,p in pv.items()}
    for group in TARGETS:
        for statistic,power,score in [('median',1,'normalized_mae'),('mean',2,'normalized_rmse')]:
            candidates=[(k,r['modalities'][group][score]) for k,r in val_report.items() if k[-1]==power]
            selected=min(candidates,key=lambda v:v[1])[0]
            choices[(group,statistic)]=selected
            validation.append(dict(group=group,statistic=statistic,tau=selected[0],eta=selected[1],
                score=float(val_report[selected]['modalities'][group][score])))
    chosen_settings=sorted({key[:2] for key in choices.values()})
    pt,yt,mt=predictions(te,chosen_settings)
    output={k:np.zeros_like(yt) for k in ['median','mean']}
    for (group,statistic),key in choices.items():output[statistic][...,TARGETS[group]]=pt[key][...,TARGETS[group]]
    report={k:metrics(p,yt,mt,te.scale) for k,p in output.items()}
    np.savez_compressed(MEM/'online_predictions.npz',**output,target=yt,mask=mt,ends=te.ends)
    write_json(MEM/'online.json',dict(results=report,validation=validation,
        elapsed_seconds=time.perf_counter()-start,history=300,horizon=3,
        method='causal temporal-grain expert-risk adaptation',
        adaptation='past observations inside input only, same 3-second horizon; no future target feedback',
        dataset_sha256=sha256(ART/'dataset/observations.npz')))
    print({k:v['modalities'] for k,v in report.items()},flush=True)
    return report


if __name__=='__main__':run()
