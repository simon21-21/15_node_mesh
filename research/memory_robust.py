"""Robust local linear grains with evidence-gated momentum and gap control."""
from __future__ import annotations

import numpy as np
from .common import ART,FLOOR,TARGETS,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze
from .memory_forecast import compact_events,masked_quantile
from .memory_riskguard import block_regret
from .evaluate import metrics


def bank(x,m,scale):
    value,clock,present=compact_events(x,m,scale)
    last=value[...,-1];end=x.shape[1]-1;out=[last];names=['persistence']
    floor=.5*FLOOR[None,None,:]/scale[None]
    for k in [5,8,16]:
        v=value[...,-k:];t=clock[...,-k:];ok=present[...,-k:]
        # Median pairwise slopes initialize a robust regression without a
        # single extreme sensor report determining its direction.
        dt=t[...,None,:]-t[...,:,None]
        pair=ok[...,None,:]&ok[...,:,None]&(dt>0)
        slopes=(v[...,None,:]-v[...,:,None])/np.where(dt!=0,dt,1)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',RuntimeWarning)
            slope=np.nan_to_num(np.nanmedian(np.where(pair,slopes,np.nan),axis=(-1,-2)))
        intercept=masked_quantile(v-slope[...,None]*t,ok,.5)
        weight=ok.astype(np.float64)
        for _ in range(3):
            residual=v-intercept[...,None]-slope[...,None]*t
            noise=np.maximum(1.4826*masked_quantile(np.abs(residual),ok,.5),floor)
            weight=ok/(1+(residual/noise[...,None])**2/3.)
            count=weight.sum(-1).clip(1e-8)
            tm=(t*weight).sum(-1)/count;vm=(v*weight).sum(-1)/count
            dt0=t-tm[...,None]
            ss=(dt0**2*weight).sum(-1)
            slope=(dt0*(v-vm[...,None])*weight).sum(-1)/ss.clip(1.)
            intercept=vm-slope*tm
        n=ok.sum(-1);residual=v-intercept[...,None]-slope[...,None]*t
        noise=np.maximum(1.4826*masked_quantile(np.abs(residual),ok,.5),floor)
        evidence=np.abs(slope)*np.sqrt(ss)/noise
        age=end-clock[...,-1]
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',RuntimeWarning)
            interval=np.nan_to_num(np.nanmedian(np.where(ok[...,1:]&ok[...,:-1],np.diff(t),np.nan),axis=-1),nan=1.)
        fresh=age<=np.maximum(3*interval,3.)
        fit=intercept+slope*(end+3)
        # A fixed 0.75 damping limits extrapolation error at direction changes.
        future=last+.75*(fit-last)
        level=masked_quantile(v,ok,.5)
        for confidence in [2.,4.]:
            trending=(evidence>=confidence)&(n>=5)&fresh
            for smoothing in [0.,.5]:
                stable=last+smoothing*(level-last)
                prediction=np.where(trending,future,stable)
                out.append(prediction.astype(np.float32));names.append(f'robust_{k}_z{confidence}_smooth{smoothing}')
    return np.array(out,np.float32),names


def predictions(ds):
    output=[];ys=[];masks=[]
    for start in range(0,len(ds),32):
        rows=[ds[i] for i in range(start,min(start+32,len(ds)))]
        x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
        p,names=bank(x,m,ds.scale);output.append(p)
        ys.extend(r[3] for r in rows);masks.extend(r[4] for r in rows)
    return np.concatenate(output,axis=1),names,np.array(ys),np.array(masks)


def run():
    freeze();va,te=MemoryWindows(1),MemoryWindows(3)
    pv,names,yv,mv=predictions(va);pt,_,yt,mt=predictions(te)
    choices={};selection=[];outputs={s:np.zeros_like(yt) for s in ['median','mean']}
    for group,cs in TARGETS.items():
        for statistic,power in [('median',1),('mean',2)]:
            scores=[block_regret(p,pv[0],yv,mv,va.scale,cs,power) for p in pv]
            selected=int(np.argmin(scores));choices[group,statistic]=selected
            outputs[statistic][...,cs]=pt[selected][...,cs]
            selection.append(dict(group=group,statistic=statistic,selected=names[selected],index=selected,
                validation_block_regret=float(scores[selected]),scores={n:s for n,s in zip(names,scores)}))
    results={s:metrics(p,yt,mt,te.scale) for s,p in outputs.items()}
    np.savez_compressed(MEM/'robust_predictions.npz',**outputs,target=yt,mask=mt,ends=te.ends)
    write_json(MEM/'robust.json',dict(results=results,validation=selection,
        method='evidence-gated robust local linear temporal grains',
        fitting='local fit on revealed input only; fixed 0.75 momentum damping; validation block-regret selection',
        dataset_sha256=sha256(ART/'dataset/observations.npz')))
    print({k:v['modalities'] for k,v in results.items()},flush=True)
    return results


if __name__=='__main__':run()
