"""Paired causal risk tests and bounded extrapolation for temporal experts."""
from __future__ import annotations

import numpy as np
from .common import ART,TARGETS,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze
from .memory_online import components
from .memory_forecast import compact_events,masked_quantile
from .evaluate import metrics


def guard(bank,error,ages,valid,x,m,scale,tau,z,power):
    w=np.exp(-ages/tau)*valid
    denom=w.sum(-1).clip(1e-8)
    loss=np.minimum(error,1e5)**power
    gain=loss[0][None]-loss
    average=(gain*w[None]).sum(-1)/denom[None]
    variance=((gain-average[...,None])**2*w[None]).sum(-1)/denom[None]
    effective=denom**2/(w**2).sum(-1).clip(1e-8)
    lower=average-z*np.sqrt(variance/effective.clip(1)[None])
    lower[0]=0.
    choice=lower.argmax(0)
    prediction=np.take_along_axis(bank,choice[None],axis=0)[0]
    value,clock,present=compact_events(x,m,scale)
    use=present&(np.cumsum(present[...,::-1],axis=-1)[...,::-1]<=8)
    q1=masked_quantile(value,use,.25);q3=masked_quantile(value,use,.75)
    spread=q3-q1
    # The range is derived from the last eight observed values. A history gap
    # cannot multiply a poorly supported slope into an arbitrary prediction.
    lower_bound=np.minimum(q1-2*spread,bank[0])
    upper_bound=np.maximum(q3+2*spread,bank[0])
    prediction=np.clip(prediction,lower_bound,upper_bound)
    return np.where((effective>=3)&valid.any(-1),prediction,bank[0]).astype(np.float32)


def predictions(ds,settings):
    output={(tau,z,power):[] for tau,z in settings for power in [1,2]};ys=[];masks=[];last=[]
    for start in range(0,len(ds),24):
        rows=[ds[i] for i in range(start,min(start+24,len(ds)))]
        x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
        bank,names,e,ages,valid=components(x,m,ds.scale)
        for tau,z,power in output:
            output[tau,z,power].append(guard(bank,e,ages,valid,x,m,ds.scale,tau,z,power))
        ys.extend(r[3] for r in rows);masks.extend(r[4] for r in rows);last.append(bank[0])
    return {k:np.concatenate(v) for k,v in output.items()},np.array(ys),np.array(masks),np.concatenate(last)


def block_regret(pred,base,target,mask,scale,cs,power,block=30):
    e=pred[...,cs]-target[...,cs];b=base[...,cs]-target[...,cs]
    for c in [14,15,16]:
        if c in cs:
            j=cs.index(c);sc=scale[:,c]
            e[...,j]=((e[...,j]*sc+180)%360-180)/sc
            b[...,j]=((b[...,j]*sc+180)%360-180)/sc
    regrets=[]
    for start in range(0,len(pred),block):
        sl=slice(start,start+block);valid=mask[sl][...,cs]>0
        if not valid.any():continue
        candidate=(np.abs(e[sl][valid])**power).mean()
        baseline=(np.abs(b[sl][valid])**power).mean()
        regrets.append((candidate-baseline)/max(float(baseline),.01**power))
    return float(np.mean(regrets))


def run():
    freeze();va,te=MemoryWindows(1),MemoryWindows(3)
    settings=[(tau,z) for z in [1.,2.,0.] for tau in [30.,10.,120.]]
    pv,yv,mv,last=predictions(va,settings);selection=[];choices={}
    for group,cs in TARGETS.items():
        for statistic,power in [('median',1),('mean',2)]:
            scores=[(k,block_regret(p,last,yv,mv,va.scale,cs,power)) for k,p in pv.items() if k[-1]==power]
            key,score=min(scores,key=lambda r:r[1]);choices[group,statistic]=key
            selection.append(dict(group=group,statistic=statistic,tau=key[0],confidence_z=key[1],validation_block_regret=score))
    settings=sorted({key[:2] for key in choices.values()})
    pt,yt,mt,_=predictions(te,settings);output={k:np.zeros_like(yt) for k in ['median','mean']}
    for (group,statistic),key in choices.items():output[statistic][...,TARGETS[group]]=pt[key][...,TARGETS[group]]
    report={k:metrics(p,yt,mt,te.scale) for k,p in output.items()}
    np.savez_compressed(MEM/'riskguard_predictions.npz',**output,target=yt,mask=mt,ends=te.ends)
    write_json(MEM/'riskguard.json',dict(results=report,validation=selection,
        method='paired historical risk lower bound plus local extrapolation control',
        selection='mean paired relative regret across ALL validation blocks; no test-label selection',
        forecast_median_and_mean_explicit=True,dataset_sha256=sha256(ART/'dataset/observations.npz')))
    print({k:v['modalities'] for k,v in report.items()},flush=True)
    return report


if __name__=='__main__':run()
