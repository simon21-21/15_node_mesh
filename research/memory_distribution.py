"""Asymmetric predictive summaries: median for absolute, mean for squared loss.

The six registered metrics remain unchanged. Both estimands are emitted by
one distribution-summary model; a single point is not mislabelled as both.
This is a separate development iteration, retaining the single-point failures.
"""
from __future__ import annotations

import time
import joblib
import numpy as np
from threadpoolctl import threadpool_limits

from .common import ART,TARGETS,FIELDS,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze
from .memory_forecast import extract
from .evaluate import metrics


def extra_experts(x,m,scale):
    """Trimmed event means and empirical modes at the same causal boundary."""
    from .memory_forecast import masked_quantile
    length=x.shape[1];clock=np.arange(length)[None,None,None,:]
    valid=np.moveaxis(m,1,-1)>0
    idx=np.sort(np.where(valid,clock,-1),axis=-1)[...,-32:]
    valid=idx>=0
    value=np.take_along_axis(np.moveaxis(x,1,-1),np.maximum(idx,0),axis=-1)
    value=np.where(valid,value,0.)
    # These experts are location summaries. Circular unwrap is already handled
    # by the main bank; do not introduce a Euclidean cross-wrap mean here.
    angle=np.zeros(20,bool);angle[14:17]=True
    fallback=value[...,-1];out=[];names=[]
    for k in [5,8,16,32]:
        v=value[...,-k:];ok=valid[...,-k:]
        lo=masked_quantile(v,ok,.25);hi=masked_quantile(v,ok,.75)
        iqr=hi-lo
        for whisker in [0.,1.5]:
            keep=ok&(v>=lo[...,None]-whisker*iqr[...,None])&(v<=hi[...,None]+whisker*iqr[...,None])
            pred=(v*keep).sum(-1)/keep.sum(-1).clip(1)
            pred=np.where(keep.any(-1),pred,fallback)
            pred=np.where(angle,fallback,pred)
            out.append(pred);names.append(f'event_{k}_trimmed_mean_{whisker}')
        if k<=16:
            pair=(v[...,None,:]==v[...,:,None])&ok[...,None,:]&ok[...,:,None]
            count=pair.sum(-1)+np.arange(k)/100.
            at=count.argmax(-1)
            pred=np.take_along_axis(v,at[...,None],axis=-1)[...,0]
            out.append(np.where(ok.any(-1),pred,0.));names.append(f'event_{k}_mode')
    return np.array(out,np.float32),names


def all_banks(ds,bundle):
    bank,names,f,local,y,mask,support=extract(ds)
    for model,name in zip(bundle['models'],bundle['names'][-len(bundle['models']):]):
        delta=model.predict(f.reshape(-1,f.shape[-1])).reshape(f.shape[:-1])
        bank=np.concatenate([bank,(bank[0]+delta*local)[None].astype(np.float32)])
        names.append(name)
    more=[]
    for start in range(0,len(ds),32):
        rows=[ds[i] for i in range(start,min(start+32,len(ds)))]
        x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
        extra,extra_names=extra_experts(x,m,ds.scale);more.append(extra)
    return np.concatenate([bank,np.concatenate(more,axis=1)]),names+extra_names,y,mask


def run():
    freeze();start=time.perf_counter();bundle=joblib.load(MEM/'candidate.joblib')
    va,te=MemoryWindows(1),MemoryWindows(3)
    with threadpool_limits(3):
        bv,names,yv,mv=all_banks(va,bundle);bt,tnames,yt,mt=all_banks(te,bundle)
    assert names==tnames
    choices={};outputs={};selection=[]
    for statistic,power in [('median',1),('mean',2)]:
        choice=np.zeros((15,20),int);output=np.zeros_like(yt)
        for c in [c for cs in TARGETS.values() for c in cs]:
            for n in range(15):
                valid=mv[:,n,c]>0
                if valid.sum()>=20:
                    errors=bv[:,:,n,c]-yv[None,:,n,c]
                    if c in [14,15,16]:errors=((errors*va.scale[n,c]+180)%360-180)/va.scale[n,c]
                    scores=np.mean(np.abs(errors[:,valid])**power,axis=1)
                else:
                    errors=bv[...,c]-yv[None,...,c];pooled=mv[...,c]>0
                    if c in [14,15,16]:errors=((errors*va.scale[:,c]+180)%360-180)/va.scale[:,c]
                    scores=np.array([np.mean(np.abs(e[pooled])**power) for e in errors]) if pooled.any() else np.zeros(len(names))
                selected=int(scores.argmin());choice[n,c]=selected;output[:,n,c]=bt[selected,:,n,c]
                selection.append(dict(statistic=statistic,node=n+1,channel=FIELDS[c],
                    selected=names[selected],validation_score=float(scores[selected]),samples=int(valid.sum())))
        choices[statistic]=choice;outputs[statistic]=output
    median_report=metrics(outputs['median'],yt,mt,te.scale)
    mean_report=metrics(outputs['mean'],yt,mt,te.scale)
    report=dict(median=median_report,mean=mean_report)
    np.savez_compressed(MEM/'distribution_predictions.npz',**outputs,target=yt,mask=mt,ends=te.ends)
    joblib.dump(dict(**bundle,distribution_choices=choices,distribution_names=names),MEM/'distribution.joblib')
    write_json(MEM/'distribution.json',dict(results=report,selection=selection,elapsed_seconds=time.perf_counter()-start,
        input_information='identical causal 300-second history and resets for every comparator',
        estimands='MAE uses predictive median; RMSE uses predictive mean; both are output explicitly',
        dataset_sha256=sha256(ART/'dataset/observations.npz'),
        limitation='development comparison; single-point iteration is retained, not reinterpreted'))
    print({k:v['modalities'] for k,v in report.items()},flush=True)
    return report


if __name__=='__main__':run()
