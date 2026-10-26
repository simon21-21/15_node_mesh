"""Sequence-consistency quality model on the unchanged synthetic protocol."""
from __future__ import annotations

import warnings
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .common import write_json, read_json
from .dataset import Windows
from .processing import inject_fault
from .quality import temporal_features, unpack, _scores
from .optimize import DEST, acceptance

KINDS=['clean','spike','drift','stuck','time_shift']


def features(x,m):
    base=temporal_features(x,m)
    z=np.where(m>0,x,np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        med=np.nanmedian(z,axis=1)
        scale=np.maximum(np.nanmedian(np.abs(z-med[:,None]),axis=1),.05)
        standardized=(z-med[:,None])/scale[:,None]
        parts=[base]
        # Preserve sequence shape and missingness, rather than just point values.
        parts += [np.moveaxis(np.nan_to_num(standardized),1,-1),np.moveaxis(m,1,-1)]
        stats=[]
        for width in [2,4,8,16]:
            tail=z[:,-width:]; valid=m[:,-width:]
            diff=np.diff(tail,axis=1)
            stats += [np.nanstd(tail,axis=1)/scale,
                      (np.nanmax(tail,axis=1)-np.nanmin(tail,axis=1))/scale,
                      np.nanmean(np.abs(diff),axis=1)/scale,
                      np.nanmean(diff==0,axis=1),valid.mean(1)]
        # A shifted segment often repeats an earlier segment. Missing source data
        # stay in the legacy protocol, and are separately audited below.
        for lag in [1,2,4,8,16]:
            diff=z[:,lag:]-z[:,:-lag]
            stats += [np.nanmean(np.abs(diff),axis=1)/scale,
                      np.nanmean(np.abs(diff)<1e-6,axis=1),
                      np.nanmedian(diff,axis=1)/scale]
        repeat=z[:,16:24]-z[:,8:16]
        stats += [np.nanmean(np.abs(repeat),axis=1)/scale,
                  np.nanmean(np.abs(repeat)<1e-6,axis=1),
                  np.broadcast_to(np.arange(20)[None,None,:],med.shape)/20,
                  np.broadcast_to(np.arange(15)[None,:,None],med.shape)/15]
        parts.append(np.stack(stats,-1))
    return np.nan_to_num(np.concatenate(parts,-1),nan=0.,posinf=1e4,neginf=-1e4).clip(-1e4,1e4).astype(np.float32)


def examples(ds,seed,subsample=False):
    rng=np.random.default_rng(seed); x,m=unpack(ds); output=[]; audit={}
    for kind in KINDS:
        if kind=='clean': xx,mm,labels=x,m,np.zeros_like(m)
        else: xx,mm,labels=inject_fault(x,m,kind,rng)
        f=features(xx,mm); valid=mm[:,-1]>0; valid[...,19]=False
        y=labels[:,-1].astype(bool)
        changed=np.any((xx!=x)&(m>0),axis=1)
        labelled=y.sum()
        audit[kind]=dict(labelled_positive=int(labelled),
            unchanged_observation_positives=int((y&~changed).sum()),
            identifiability_ceiling='observationally identical injections cannot be uniquely detected')
        if subsample: valid &= y|(rng.uniform(size=y.shape)<.08)
        output.append((kind,f[valid],y[valid].astype(int)))
    return output,audit


def run():
    with threadpool_limits(2):
        train=[]
        for seed in [771,1771,2771]:
            ex,_=examples(Windows(0),seed,True); train.extend(ex)
        cal,_=examples(Windows(2),772)
        test,audit=examples(Windows(3),773)
        x=np.concatenate([r[1] for r in train]); y=np.concatenate([r[2] for r in train])
        vx=np.concatenate([r[1] for r in cal]); vy=np.concatenate([r[2] for r in cal])
        candidates=[]; fitted=[]
        for leaves,weight in [(15,'balanced'),(31,'balanced'),(31,None)]:
            model=HistGradientBoostingClassifier(max_iter=220,max_leaf_nodes=leaves,
                learning_rate=.06,l2_regularization=10.,min_samples_leaf=35,
                class_weight=weight,random_state=771,early_stopping=False)
            model.fit(x,y); fitted.append(model)
            probs=[model.predict_proba(r[1])[:,1] for r in cal]
            grid=[]
            for t in [.2,.35,.5,.65,.75,.85,.9,.93,.95,.97,.98,.99,.995,.999]:
                scores=[_scores(r[2],p,t)['f1'] for r,p in zip(cal[1:],probs[1:])]
                grid.append((float(np.mean(scores)),t))
            score,threshold=max(grid)
            candidates.append(dict(leaves=leaves,class_weight=weight,
                calibration_macro_fault_f1=score,threshold=threshold))
        chosen=int(np.argmax([r['calibration_macro_fault_f1'] for r in candidates]))
        model=fitted[chosen]; threshold=candidates[chosen]['threshold']
        results={}
        for kind,xx,yy in test:
            p=model.predict_proba(xx)[:,1]; results[kind]=_scores(yy,p,threshold)
            if kind=='clean': results[kind]['flag_rate']=float((p>threshold).mean())
        baseline=read_json(DEST/'baseline/processing/faults.json')['results']; rows=[]
        for kind in KINDS[1:]:
            for s in ['precision','recall','f1','auc']:
                row=acceptance(f'{kind}.{s}',baseline[kind][s],results[kind][s],higher=True)
                row['maximum_possible_relative_improvement']=1/baseline[kind][s]-1 if baseline[kind][s] else None
                rows.append(row)
        rows.append(acceptance('clean.flag_rate',baseline['clean']['flag_rate'],results['clean']['flag_rate']))
        joblib.dump(dict(model=model,threshold=threshold),DEST/'quality.joblib')
        write_json(DEST/'quality.json',dict(acceptance=rows,results=results,audit=audit,
            candidates=candidates,selected=chosen,training_channels=len(y),
            protocol='unchanged legacy seeds and injection; repeated original test is development evaluation',
            actual_fault_labels=False,automatic_action='retain_and_review'))
    return rows
