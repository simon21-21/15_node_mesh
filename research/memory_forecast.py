"""Causal event-memory grains, circular increments and balanced residual experts."""
from __future__ import annotations

import time
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from .common import ART,FIELDS,TARGETS,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze


def masked_quantile(values,valid,q):
    """Vectorized small-grain quantiles; never treat padded values as data."""
    count=valid.sum(-1)
    ordered=np.sort(np.where(valid,values,np.inf),axis=-1)
    ordered=np.where((count>0)[...,None],ordered,0.)
    rank=(count.clip(1)-1)*q
    lower=np.floor(rank).astype(int);upper=np.ceil(rank).astype(int)
    a=np.take_along_axis(ordered,lower[...,None],axis=-1)[...,0]
    b=np.take_along_axis(ordered,upper[...,None],axis=-1)[...,0]
    return a+(b-a)*(rank-lower)


def compact_events(x,m,physical_scale):
    """Compact genuine observations and keep the circular branch of the last."""
    b,length,n,c=x.shape
    clock=np.arange(length)[None,None,None,:]
    mask=np.moveaxis(m,1,-1)>0
    indices=np.sort(np.where(mask,clock,-1),axis=-1)[...,-32:]
    present=indices>=0
    values=np.take_along_axis(np.moveaxis(x,1,-1),np.maximum(indices,0),axis=-1)
    values=np.where(present,values,0.)
    # Work on the local circular branch ending at the last measured angle.
    for ch in [14,15,16]:
        v=values[:,:,ch];sc=physical_scale[None,:,ch,None]
        delta=np.diff(v,axis=-1)*sc
        valid=present[:,:,ch,1:]&present[:,:,ch,:-1]
        delta=np.where(valid,((delta+180)%360-180)/sc,0.)
        back=np.cumsum(delta[...,::-1],axis=-1)[...,::-1]
        values[:,:,ch,:-1]=np.where(present[:,:,ch,:-1],v[...,-1,None]-back,0.)
    return values,indices,present


def features(x,m,physical_scale):
    """Compact up to 32 real observations per channel, retaining their ages."""
    b,length,n,c=x.shape
    values,indices,present=compact_events(x,m,physical_scale)
    count=present.sum(-1);last=values[...,-1]
    age=np.where(count>0,length-1-indices[...,-1],length)
    # Quantiles use the compact observation sequence, not masked zero padding.
    z=np.where(present,values,np.nan)
    import warnings
    banks=[last];names=['memory_persistence'];stats=[]
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        median=masked_quantile(values,present,.5).astype(np.float32)
        mad=masked_quantile(np.abs(values-median[...,None]),present,.5).astype(np.float32)
        local=np.maximum(mad,.05)
        for k in [3,5,8,16,32]:
            tail=z[...,-k:];tm=indices[...,-k:];valid=present[...,-k:]
            for q in [.25,.5,.75]:
                v=masked_quantile(values[...,-k:],valid,q)
                banks.append(v);names.append(f'event_{k}_q{q}')
                stats.append((v-last)/local)
            mean=np.nan_to_num(np.nanmean(tail,axis=-1));sd=np.nan_to_num(np.nanstd(tail,axis=-1))
            banks.append(mean);names.append(f'event_{k}_mean')
            stats.extend([(mean-last)/local,np.log1p(sd)])
            cnt=valid.sum(-1).clip(1);tmean=(tm*valid).sum(-1)/cnt
            tv=np.where(valid,tail,0.)
            dt=tm-tmean[...,None]
            slope=(dt*(tv-mean[...,None])*valid).sum(-1)/(dt**2*valid).sum(-1).clip(1.)
            future=mean+slope*(length+2-tmean)
            for damping in [.25,.5,1.]:
                banks.append(last+damping*(future-last));names.append(f'event_{k}_trend{damping}')
            stats.append(slope/local)
        # The original 32-second tail is also available, on exactly the same
        # information boundary, so memory need not overwrite a useful short regime.
        for seconds in [8,16,32,64,128,300]:
            use=present&(indices>=length-seconds)
            zz=np.where(use,values,np.nan)
            med=masked_quantile(values,use,.5).astype(np.float32)
            med=np.where(use.any(-1),med,last)
            banks.append(med);names.append(f'time_{seconds}_median')
            stats.append((med-last)/local)
    centered=np.where(present,(values-last[...,None])/local[...,None],0.)
    # At most 32 events, but every event retains its true elapsed time.
    parts=[np.stack(stats,-1),centered,
        np.where(present,(length-1-indices)/length,1.),present.astype(np.float32),
        np.stack([np.sign(last)*np.log1p(np.abs(last)),np.log1p(local),age/length,count/32,
            np.broadcast_to(np.arange(20)[None,None,:],last.shape)/20,
            np.broadcast_to(np.arange(15)[None,:,None],last.shape)/15],-1)]
    # Cross-modality context is statistical, using this node's observed values.
    context=np.sign(last)*np.log1p(np.abs(last))
    parts.append(np.broadcast_to(context[:,:,None,:],(*last.shape,20)))
    f=np.nan_to_num(np.concatenate(parts,-1),nan=0.,posinf=1e4,neginf=-1e4).clip(-1e4,1e4).astype(np.float32)
    return np.array(banks,np.float32),names,f,local.astype(np.float32)


def extract(ds,batch=32):
    banks=[];fs=[];scales=[];ys=[];masks=[];support=[]
    for start in range(0,len(ds),batch):
        rows=[ds[i] for i in range(start,min(start+batch,len(ds)))]
        x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
        bank,names,f,local=features(x,m,ds.scale)
        banks.append(bank);fs.append(f);scales.append(local)
        ys.extend(r[3] for r in rows);masks.extend(r[4] for r in rows);support.append(m.any(1))
    return (np.concatenate(banks,axis=1),names,np.concatenate(fs),np.concatenate(scales),
            np.array(ys),np.array(masks),np.concatenate(support))


def run():
    freeze();start=time.perf_counter()
    ds=[MemoryWindows(k) for k in [0,1,3]]
    packs=[extract(d) for d in ds]
    names=list(packs[0][1]);banks=[p[0] for p in packs];models=[]
    f,local,y,mask,support=packs[0][2:]
    valid=mask.astype(bool)&support
    target_channels=[c for cs in TARGETS.values() for c in cs]
    allowed=np.zeros(20,bool);allowed[target_channels]=True;valid &= allowed
    residual=y-banks[0][0]
    residual[...,14:17]=((residual[...,14:17]*ds[0].scale[...,14:17]+180)%360-180)/ds[0].scale[...,14:17]
    ratio=residual/local
    # Explicit task balance prevents abundant vibration samples from drowning
    # out sparse distance and inclination supervision.
    weight=np.zeros_like(y)
    for cs in TARGETS.values():
        count=valid[...,cs].sum()
        weight[...,cs]=1/max(int(count),1)
    weight*=len(y)*300/3
    with threadpool_limits(3):
        for loss,leaves in [('absolute_error',15),('absolute_error',31),('squared_error',15),('squared_error',31)]:
            power=1 if loss=='absolute_error' else 2
            w=weight*np.minimum(local,np.quantile(local[valid],.95))**power
            w/=max(float(w[valid].mean()),1e-8)
            model=HistGradientBoostingRegressor(loss=loss,max_iter=220,max_leaf_nodes=leaves,
                learning_rate=.05,l2_regularization=10.,min_samples_leaf=50,
                early_stopping=False,random_state=551)
            model.fit(f[valid],ratio[valid],sample_weight=w[valid]);models.append(model)
            for i,p in enumerate(packs):
                ff=p[2];delta=model.predict(ff.reshape(-1,ff.shape[-1])).reshape(ff.shape[:-1])
                pred=banks[i][0]+delta*p[3]
                banks[i]=np.concatenate([banks[i],pred[None].astype(np.float32)])
            names.append(f'balanced_residual_{loss}_{leaves}')
            print('memory expert fitted',names[-1],time.perf_counter()-start,flush=True)
    # A single prediction is evaluated for both MAE and RMSE. Model selection
    # minimizes their relative validation losses, with equal task weighting.
    yv,mv=packs[1][4:6];yt,mt=packs[2][4:6]
    choice=np.zeros((15,20),int);output=np.zeros_like(yt);validation=[]
    for c in target_channels:
        for n in range(15):
            use=mv[:,n,c]>0
            pooled=False
            if use.sum()<20:
                errors=banks[1][...,c]-yv[None,...,c];validc=mv[...,c]>0;pooled=True
                if c in [14,15,16]:errors=((errors*ds[1].scale[:,c]+180)%360-180)/ds[1].scale[:,c]
                scores=np.array([np.abs(e[validc]).mean() for e in errors]) if validc.any() else np.zeros(len(names))
            else:
                errors=banks[1][:,:,n,c]-yv[None,:,n,c]
                if c in [14,15,16]:errors=((errors*ds[1].scale[n,c]+180)%360-180)/ds[1].scale[n,c]
                mae=np.abs(errors[:,use]).mean(1);rmse=np.sqrt((errors[:,use]**2).mean(1))
                scores=.5*mae/max(mae[0],1e-8)+.5*rmse/max(rmse[0],1e-8)
            selected=int(scores.argmin());choice[n,c]=selected
            output[:,n,c]=banks[2][selected,:,n,c]
            validation.append(dict(node=n+1,channel=FIELDS[c],samples=int(use.sum()),pooled=pooled,
                selected=names[selected],score=float(scores[selected])))
    from .evaluate import metrics
    result=metrics(output,yt,mt,ds[2].scale)
    joblib.dump(dict(models=models,choice=choice,names=names,history=300,feature_version=1,
        dataset_sha256=sha256(ART/'dataset/observations.npz')),MEM/'candidate.joblib')
    np.savez_compressed(MEM/'candidate_predictions.npz',mean=output,target=yt,mask=mt,ends=ds[2].ends)
    write_json(MEM/'candidate.json',dict(metrics=result,validation=validation,
        training_seconds=time.perf_counter()-start,threads=3,history=300,
        method='circular causal event-memory grains and task-balanced scale-equivariant residual experts',
        endpoint_count=len(ds[2]),no_target_filtering=True))
    print(result['modalities'],flush=True)
    return result


if __name__=='__main__':run()
