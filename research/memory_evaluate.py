"""Evaluate refitted baselines without touching the original research results."""
from __future__ import annotations

import numpy as np
import torch

from .common import TARGETS,read_json,write_json,sha256
from .memory_study import MEM,MemoryWindows,freeze
from .evaluate import neural_predictions,metrics,baseline_predictions
from .train import load_model,seed_all
from .optimize import acceptance


def run():
    freeze();seed_all(123);va,te=MemoryWindows(1),MemoryWindows(3)
    result=dict(read_json(MEM/'classical.json')['results']);validation={};means=[];vals=[]
    names=['active_seed11','active_seed23','active_seed37','gru_seed11',
           'ablation_no_graph','ablation_no_quality','ablation_no_quantize']
    pending=[]
    paths=[]
    for name in names:
        path=MEM/'training/models'/name/'best.pt'
        if not (path.parent/'run.json').exists():pending.append(name)
        else:paths.append(path)
    for path in paths:
        name=path.parent.name;model=load_model(path)
        p,_,_,elapsed=neural_predictions(model,te,'cpu',batch=24)
        pv,_,_,_=neural_predictions(model,va,'cpu',batch=24)
        y=np.array([te[i][3] for i in range(len(te))]);m=np.array([te[i][4] for i in range(len(te))])
        yv=np.array([va[i][3] for i in range(len(va))]);mv=np.array([va[i][4] for i in range(len(va))])
        result[name]=metrics(p,y,m,te.scale);validation[name]=metrics(pv,yv,mv,va.scale)
        np.savez_compressed(MEM/f'{name}_predictions.npz',mean=p,target=y,mask=m,ends=te.ends)
        if name.startswith('active_seed'):means.append(p);vals.append(pv)
        print('evaluated',name,result[name]['macro_normalized_mae'],flush=True)
    if means:
        p=np.mean(means,axis=0);pv=np.mean(vals,axis=0)
        result['ensemble_raw']=metrics(p,y,m,te.scale)
        bp,yv,mv=baseline_predictions(va);bt,y,m=baseline_predictions(te)
        blend=np.ones((15,20),np.float32);choice={}
        for group,cs in TARGETS.items():
            scores=[]
            for a in [0.,.25,.5,.75,1.]:
                pp=bp['persistence']+a*(pv-bp['persistence'])
                score=metrics(pp,yv,mv,va.scale)['modalities'][group]['normalized_mae']
                scores.append((a,score))
            alpha=min(scores,key=lambda r:r[1])[0];blend[:,cs]=alpha;choice[group]=alpha
        blended=bt['persistence']+blend*(p-bt['persistence'])
        result['ensemble_validation_blend']=metrics(blended,y,m,te.scale)
    candidate_reports={}
    for name in ['candidate','distribution','online','riskguard','robust','local_ar']:
        path=MEM/f'{name}.json'
        if not path.exists():continue
        c=read_json(path);r=c.get('results')
        median=c['metrics'] if r is None else r['median']
        mean=c['metrics'] if r is None else r['mean']
        rows=[]
        for group in TARGETS:
            for score in ['normalized_mae','normalized_rmse']:
                base_name,base=min(((k,v['modalities'][group][score]) for k,v in result.items()),key=lambda r:r[1])
                value=(median if score=='normalized_mae' else mean)['modalities'][group][score]
                row=acceptance(f'{group}.{score}',base,value,comparable=not pending)
                row['baseline_name']=base_name;rows.append(row)
        candidate_reports[name]=dict(acceptance=rows,wins=sum(r['win'] for r in rows),
            required=5,achieved=not pending and sum(r['win'] for r in rows)>=5)
    write_json(MEM/'evaluation.json',dict(results=result,validation=validation,
        candidates=candidate_reports,pending_baselines=pending,baseline_training_complete=not pending,
        input_history_seconds=300,targets_and_masks_unchanged=True,
        checkpoints={p.parent.name:sha256(p) for p in paths}))
    return candidate_reports


if __name__=='__main__':print(run(),flush=True)
