"""Causal local switching among level and trend experts.

Experts are scored against already observed values inside the context window;
no test target is used for adaptation.
"""
from __future__ import annotations

import shutil
import numpy as np
from .common import TARGETS,write_json,read_json
from .dataset import Windows
from .evaluate import metrics
from .optimize import DEST,acceptance
from .optimize_forecast import unpack


def predict(x,m,alpha,beta,adapt):
    shape=x.shape[0],x.shape[2],x.shape[3]
    level=np.zeros(shape);slope=np.zeros(shape);seen=np.zeros(shape,bool)
    lasttime=np.zeros(shape); loss0=np.zeros(shape); loss1=np.zeros(shape)
    for t in range(x.shape[1]):
        valid=m[:,t]>0; dt=np.maximum(t-lasttime,1)
        y=x[:,t]; diff=y-level
        err0=np.abs(diff);err1=np.abs(diff-slope*dt)
        loss0=np.where(valid,.8*loss0+.2*err0,loss0)
        loss1=np.where(valid,.8*loss1+.2*err1,loss1)
        gain=alpha
        estimate=level+slope*dt
        innovation=y-estimate
        newlevel=estimate+gain*innovation
        newslope=(1-beta)*slope+beta*(newlevel-level)/dt
        newlevel=np.where(seen,newlevel,y);newslope=np.where(seen,newslope,0.)
        level=np.where(valid,newlevel,level);slope=np.where(valid,newslope,slope)
        lasttime=np.where(valid,t,lasttime);seen|=valid
    weight=np.clip((loss0-loss1)/(loss0+.05),0,1) if adapt else 1.
    result=level+slope*(34-lasttime)*weight
    return np.where(seen,result,0.).astype(np.float32)


def run():
    va,te=Windows(1),Windows(3);v=unpack(va);t=unpack(te)
    with np.load(DEST/'forecast_predictions.npz') as a:base=a['mean']
    reference=read_json(DEST/'baseline/evaluation/metrics.json')['results']
    # The temporal experts are selected on validation MAE, identically to the
    # original optimized bank. Select configurations without test comparisons.
    options=[]
    for alpha in [.25,.5,.8,1.]:
        for beta in [.1,.3,.7]:
            for adapt in [False,True]:
                pv=predict(v[0],v[1],alpha,beta,adapt)
                score=metrics(pv,v[2],v[3],va.scale)
                options.append(dict(alpha=alpha,beta=beta,adapt=adapt,metrics=score))
    # Keep the already selected point forecast as a reference; adding an expert
    # only promotes it if it wins the validation comparison for that modality.
    import joblib
    from .optimize_active import predict as bank_predict
    bundle=joblib.load(DEST/'forecast.joblib');bv=bank_predict(v[0],v[1],bundle)
    val_base=metrics(bv,v[2],v[3],va.scale)
    output=base.copy();choices={}
    for group,cs in TARGETS.items():
        best=min(options,key=lambda r:r['metrics']['modalities'][group]['normalized_mae'])
        if best['metrics']['modalities'][group]['normalized_mae']<val_base['modalities'][group]['normalized_mae']:
            p=predict(t[0],t[1],best['alpha'],best['beta'],best['adapt'])
            output[...,cs]=p[...,cs];choices[group]={k:best[k] for k in ['alpha','beta','adapt']}
        else:choices[group]='original_validation_selected_bank'
    result=metrics(output,t[2],t[3],te.scale);rows=[]
    for group in TARGETS:
        for s in ['normalized_mae','normalized_rmse']:
            candidates=[(k,r['modalities'][group][s]) for k,r in reference.items() if 'modalities' in r]
            k,b=min(candidates,key=lambda z:z[1]);row=acceptance(f'{group}.{s}',b,result['modalities'][group][s])
            row['baseline_name']=k;rows.append(row)
    if not (DEST/'forecast_second_iteration.json').exists():shutil.copyfile(DEST/'forecast.json',DEST/'forecast_second_iteration.json')
    write_json(DEST/'forecast.json',dict(acceptance=rows,metrics=result,choices=choices,validation=options,
        method='within-context causal error-weighted level/trend experts',test_labels_used_for_selection=False))
    np.savez_compressed(DEST/'forecast_online_predictions.npz',mean=output,target=t[2],mask=t[3],ends=te.ends)
    return rows


if __name__=='__main__':print(run(),flush=True)
