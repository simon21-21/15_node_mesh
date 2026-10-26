"""Predict transitions of fixed state prototypes from causal window trajectories."""
from __future__ import annotations

import joblib
import shutil
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, ExtraTreesClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, log_loss
from threadpoolctl import threadpool_limits

from .common import ART, MODALITIES, write_json, read_json
from .dataset import Windows
from .knowledge import summaries
from .evaluate import last_observed
from .optimize import DEST, acceptance


def summary(x,m):
    last=last_observed(x,m); old=last_observed(x[:len(x)//2],m[:len(x)//2]); out=[]
    for cs in MODALITIES.values():
        obs=m[...,cs]>0; vals=x[...,cs][obs]; v=vals if len(vals) else np.zeros(1)
        change=(last[...,cs]-old[...,cs])[m[...,cs].any(0)]
        out.extend([float(np.median(v)),float(np.percentile(v,75)-np.percentile(v,25)),
                    float(change.mean()) if len(change) else 0.,float(obs.mean())])
    return np.array(out)


def features(ds,prototypes,center,scale):
    raw,_,refs=summaries(ds); z=((raw-center)/scale).clip(-10,10)
    distance=((z[:,None,:]-prototypes[None,:,:])**2).sum(-1)
    states=distance.argmin(-1); result=[]; pairs=[]; targets=[]; current=[]
    dwell=0; prev=-1
    for i in range(len(ds)):
        contiguous=i>0 and ds.ends[i]-ds.ends[i-1]==ds.meta['stride'] and refs[i]['session_id']==refs[i-1]['session_id']
        dwell=dwell+1 if contiguous and states[i]==prev else 1
        prev=int(states[i]); history=[]
        for lag in [1,2,4,8]:
            j=i-lag
            available=j>=0 and ds.ends[i]-ds.ends[j]==lag*ds.meta['stride'] and refs[j]['session_id']==refs[i]['session_id']
            history.extend(z[j].tolist() if available else z[i].tolist())
        x,m,*_=ds[i]; last=last_observed(x,m)
        projections=[]
        for mode in ['repeat_mask','all_observed','no_new_observation']:
            hm=m[-3:] if mode=='repeat_mask' else np.broadcast_to(m.any(0),(3,15,20)).copy()
            if mode=='no_new_observation': hm=np.zeros_like(hm)
            hx=np.broadcast_to(last,(3,15,20))
            simulated=summary(np.concatenate([x[3:],hx]),np.concatenate([m[3:],hm]))
            sz=((simulated-center)/scale).clip(-10,10)
            projections.extend(sz.tolist())
            projections.extend(((sz[None]-prototypes)**2).sum(-1).tolist())
        result.append(np.r_[z[i],distance[i],np.eye(len(prototypes))[states[i]],
                             min(dwell,60)/60,history,projections])
        if i+1<len(ds) and ds.ends[i+1]-ds.ends[i]==ds.meta['stride'] and refs[i]['session_id']==refs[i+1]['session_id']:
            pairs.append(i);targets.append(states[i+1]);current.append(states[i])
    return np.array(result)[pairs],np.array(targets),np.array(current),np.array(pairs)


def run():
    if (DEST/'knowledge.json').exists() and not (DEST/'knowledge_first_iteration.json').exists():
        shutil.copyfile(DEST/'knowledge.json',DEST/'knowledge_first_iteration.json')
    with np.load(DEST/'baseline/knowledge/state_model.npz') as a:
        proto,center,scale,transition=[a[k] for k in ['prototypes','center','scale','transition']]
    data=[features(Windows(k),proto,center,scale) for k in [0,1,3]]
    tr,va,te=data
    candidates=[]; fitted=[]
    # Persistence/Markov remain in the selection pool so a learned model is not
    # promoted solely because it is more complex.
    for name in ['persistence','markov']:
        p=va[2] if name=='persistence' else transition[va[2]].argmax(-1)
        candidates.append(dict(name=name,validation_accuracy=float(accuracy_score(va[1],p))))
        fitted.append(None)
    for mode in range(3):
        offset=20+len(proto)*2+1+80+mode*(20+len(proto))+20
        for margin in [0.,.1,.25,.5,1.,2.]:
            d=va[0][:,offset:offset+len(proto)]
            ordered=np.sort(d,axis=1)
            confident=(ordered[:,1]-ordered[:,0])>=margin
            p=np.where(confident,d.argmin(1),va[2])
            candidates.append(dict(name=f'projected_{mode}_margin_{margin}',
                validation_accuracy=float(accuracy_score(va[1],p))))
            fitted.append(dict(offset=offset,margin=margin))
    with threadpool_limits(2):
        models=[('hgb_10',HistGradientBoostingClassifier(max_iter=100,max_leaf_nodes=10,
                    min_samples_leaf=15,l2_regularization=10,learning_rate=.06,random_state=92,early_stopping=False)),
                ('hgb_20',HistGradientBoostingClassifier(max_iter=160,max_leaf_nodes=20,
                    min_samples_leaf=10,l2_regularization=5,learning_rate=.05,random_state=92,early_stopping=False)),
                ('extra_trees',ExtraTreesClassifier(n_estimators=240,min_samples_leaf=3,
                    max_features=.7,n_jobs=2,random_state=92)),
                ('logistic',LogisticRegression(C=.1,max_iter=1000))]
        for name,model in models:
            model.fit(tr[0],tr[1]); p=model.predict(va[0])
            candidates.append(dict(name=name,validation_accuracy=float(accuracy_score(va[1],p))))
            fitted.append(model)
        chosen=int(np.argmax([r['validation_accuracy'] for r in candidates])); model=fitted[chosen]
        name=candidates[chosen]['name']
        if isinstance(model,dict):
            d=te[0][:,model['offset']:model['offset']+len(proto)]; ordered=np.sort(d,axis=1)
            prediction=np.where(ordered[:,1]-ordered[:,0]>=model['margin'],d.argmin(1),te[2])
        else:
            prediction=(te[2] if name=='persistence' else transition[te[2]].argmax(-1)) if model is None else model.predict(te[0])
    result=float(accuracy_score(te[1],prediction))
    old=read_json(DEST/'baseline/knowledge/summary.json')
    baseline=max(old['persistence_state_accuracy'],old['markov_prediction_accuracy'])
    # Check the frozen-pair baseline reproduces, before comparing the new model.
    assert abs(float(accuracy_score(te[1],te[2]))-old['persistence_state_accuracy'])<1e-12
    row=acceptance('next_frozen_state_accuracy',baseline,result,higher=True)
    joblib.dump(dict(model=model,name=name,prototypes=proto,center=center,scale=scale),DEST/'knowledge.joblib')
    np.savez_compressed(DEST/'knowledge_predictions.npz',target=te[1],prediction=prediction,
                        current_state=te[2],pairs=te[3])
    write_json(DEST/'knowledge.json',dict(acceptance=[row],candidates=candidates,selected=name,
        test_accuracy=result,balanced_accuracy=float(balanced_accuracy_score(te[1],prediction)),
        states_frozen=True,pairs=len(te[1]),physical_or_causal_labels=False,
        method='trajectory and dwell-time conditioned prediction of fixed state grains',
        limitations='No new independent field truth; predictive associations remain noncausal'))
    return row
