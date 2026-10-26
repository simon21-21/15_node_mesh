"""Nested chronological validation of local dynamics inside revealed memory."""
from __future__ import annotations

import numpy as np
from .common import ART,FLOOR,TARGETS,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze
from .evaluate import metrics


def sequence_pairs(x,m,scale):
    b,length,n,c=x.shape;x=np.where(m>0,x,0.).copy()
    for i in range(b):
        for node in range(n):
            for channel in [14,15,16]:
                at=np.flatnonzero(m[i,:,node,channel])
                if len(at):
                    v=x[i,at,node,channel]
                    u=np.unwrap(v*scale[node,channel]*np.pi/180)*180/np.pi/scale[node,channel]
                    x[i,at,node,channel]=u+(v[-1]-u[-1])
    # Causal carry values are features; original target masks remain untouched.
    clock=np.arange(length)[None,:,None,None]
    idx=np.maximum.accumulate(np.where(m>0,clock,-1),axis=1)
    filled=np.take_along_axis(x,np.maximum(idx,0),axis=1)
    filled=np.where(idx>=0,filled,0.)
    value=np.moveaxis(x,1,-1);mask=np.moveaxis(m,1,-1)>0
    last=np.moveaxis(filled,1,-1);index=np.moveaxis(idx,1,-1)
    # For an observed historical target at t, features stop at t-3. Repeated
    # source rows or future endpoint labels never appear in these regressions.
    target_clock=np.sort(np.where(mask,np.arange(length),-1),axis=-1)[...,-40:]
    valid=target_clock>=9
    target_clock=np.maximum(target_clock,9)
    def take(offset):return np.take_along_axis(last,target_clock-offset,axis=-1)
    anchor=take(3);older=take(6);oldest=take(9)
    # Each historical feature must use its OWN past-only reference, otherwise
    # a current-window median would leak later input observations into the
    # inner chronological validation, despite not leaking the final target.
    reference=np.zeros_like(x);r=np.zeros((b,n,c),np.float32);seen=np.zeros_like(r,bool)
    for t in range(length):
        observed=m[:,t]>0
        update=np.where(seen,.875*r+.125*x[:,t],x[:,t])
        r=np.where(observed,update,r);seen|=observed;reference[:,t]=r
    reference=np.moveaxis(reference,1,-1)
    prior_reference=np.take_along_axis(reference,target_clock-3,axis=-1)
    features=np.stack([anchor-older,older-oldest,anchor-prior_reference,np.ones_like(anchor)],-1)
    target=np.take_along_axis(value,target_clock,axis=-1)-anchor
    prior_time=np.take_along_axis(index,target_clock-3,axis=-1)
    valid &= (prior_time>=0)&(target_clock-3-prior_time<=64)
    newest=np.stack([last[...,-1]-last[...,-4],last[...,-4]-last[...,-7],
                     last[...,-1]-reference[...,-1],np.ones_like(reference[...,-1])],-1)
    return features.astype(np.float64),target.astype(np.float64),valid,newest.astype(np.float64),last[...,-1]


def fit(features,target,valid,regularization,robust,noise_floor):
    count=valid.sum(-1).clip(1)
    # Scale each feature locally. The intercept has a deliberately stronger
    # prior toward zero drift, rather than fitting an unconditional future jump.
    std=np.sqrt((features[...,:3]**2*valid[...,None]).sum(-2)/count[...,None])
    std=np.maximum(std,noise_floor[...,None]);std=np.concatenate([std,np.ones_like(std[...,:1])],-1)
    f=features/std[...,None,:];w=valid.astype(float)
    theta=np.zeros((*count.shape,4))
    for _ in range(3 if robust else 1):
        gram=np.einsum('...ki,...kj,...k->...ij',f,f,w)
        rhs=np.einsum('...ki,...k,...k->...i',f,target,w)
        penalty=np.array([1.,1.,1.,4.])*regularization
        gram+=np.eye(4)*penalty
        theta=np.linalg.solve(gram,rhs[...,None])[...,0]
        if robust:
            residual=target-np.einsum('...ki,...i->...k',f,theta)
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore',RuntimeWarning)
                s=np.nan_to_num(np.nanmedian(np.where(valid,np.abs(residual),np.nan),axis=-1))
            s=np.maximum(1.4826*s,noise_floor)
            w=valid/(1+(residual/s[...,None])**2/3.)
    return theta/std


def predict(x,m,scale):
    f,y,valid,newest,last=sequence_pairs(x,m,scale)
    noise=np.broadcast_to(.5*FLOOR[None,None,:]/scale[None],last.shape)
    # Last eight known targets form an inner chronological validation set.
    rank=np.cumsum(valid[...,::-1],axis=-1)[...,::-1]
    train=valid&(rank>8);hold=valid&(rank<=8)
    predictions=[];losses={1:[],2:[]};settings=[]
    for lam in [1.,5.,20.]:
        for robust in [False,True]:
            theta=fit(f,y,train,lam,robust,noise)
            residual=np.einsum('...ki,...i->...k',f,theta)-y
            for power in [1,2]:
                loss=(np.abs(residual)**power*hold).sum(-1)/hold.sum(-1).clip(1)
                losses[power].append(loss)
            full=fit(f,y,valid,lam,robust,noise)
            delta=np.einsum('...i,...i->...',newest,full)
            # An extrapolation is not supported merely because a local ridge
            # happened to fit earlier errors. Bound it by observed innovation
            # scale, retaining every future target in evaluation.
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore',RuntimeWarning)
                radius=np.nan_to_num(np.nanquantile(np.where(valid,np.abs(y),np.nan),.75,axis=-1))
            limit=3*np.maximum(radius,noise)
            delta=np.clip(delta,-limit,limit)
            predictions.append((last+delta).astype(np.float32));settings.append((lam,robust))
    bank=np.array(predictions);outputs={}
    for power in [1,2]:
        loss=np.array(losses[power]);selected=loss.argmin(0)
        best=np.take_along_axis(loss,selected[None],axis=0)[0]
        baseline=(np.abs(y)**power*hold).sum(-1)/hold.sum(-1).clip(1)
        enough=(train.sum(-1)>=8)&(hold.sum(-1)>=5)
        # This safeguard is an algorithmic decision based on past inner
        # validation, not a decision based on the future test score.
        improve=best<baseline*.97
        p=np.take_along_axis(bank,selected[None],axis=0)[0]
        outputs[power]=np.where(enough&improve,p,last).astype(np.float32)
    return outputs


def run():
    freeze();ds=MemoryWindows(3);outputs={1:[],2:[]};ys=[];masks=[]
    # Hyperparameters are selected by the inner chronological holdout, so the
    # method can adapt at each prediction time without future-label feedback.
    for start in range(0,len(ds),24):
        rows=[ds[i] for i in range(start,min(start+24,len(ds)))]
        x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
        p=predict(x,m,ds.scale)
        for key in outputs:outputs[key].append(p[key])
        ys.extend(r[3] for r in rows);masks.extend(r[4] for r in rows)
    y=np.array(ys);mask=np.array(masks)
    output={'median':np.concatenate(outputs[1]),'mean':np.concatenate(outputs[2])}
    result={k:metrics(p,y,mask,ds.scale) for k,p in output.items()}
    np.savez_compressed(MEM/'local_ar_predictions.npz',**output,target=y,mask=mask,ends=ds.ends)
    write_json(MEM/'local_ar.json',dict(results=result,
        method='nested causal local autoregression with robust residual fitting',
        inner_validation='last 8 observed input targets, each predicted from t-3 or earlier',
        hyperparameters=[[lam,r] for lam in [1.,5.,20.] for r in [False,True]],
        future_target_feedback=False,selection_safeguard=.03,
        dataset_sha256=sha256(ART/'dataset/observations.npz')))
    print({k:v['modalities'] for k,v in result.items()},flush=True)
    return result


if __name__=='__main__':run()
