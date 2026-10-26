"""Task-balanced causal packet selection at fixed query budgets."""
from __future__ import annotations

import joblib
import numpy as np
from threadpoolctl import threadpool_limits

from . import replay
from .common import TARGETS, write_json,sha256
from .dataset import Windows
from .evaluate import last_observed,metrics
from .optimize import DEST, acceptance
from .optimize_forecast import expert_features


def predict(x,m,bundle):
    version=bundle.get('expert_version',2 if any(n.startswith('local_linear_') for n in bundle['names']) else 1)
    banks,names,f,scale=expert_features(x,m,include_trend=version>=2)
    needed={i-len(names) for i in bundle['choice'] if i>=len(names)}
    outputs={}
    for i in needed:
        correction=bundle['models'][i].predict(f.reshape(-1,f.shape[-1])).reshape(f.shape[:-1])
        outputs[len(names)+i]=banks[0]+correction*scale
    result=np.empty_like(banks[0])
    for c,i in enumerate(bundle['choice']):
        result[...,c]=(banks[i] if i<len(names) else outputs[i])[...,c]
    return result


def task_prior(ds):
    risk=np.zeros((15,3)); valid=ds.a['partition']==0
    pair=ds.m[1:]&ds.m[:-1]&valid[1:,None,None]&valid[:-1,None,None]
    delta=np.abs(np.diff(ds.x,axis=0))
    for g,cs in enumerate(TARGETS.values()):
        for n in range(15):
            use=pair[:,n,cs]; values=delta[:,n,cs][use]
            risk[n,g]=float(np.mean(values)) if len(values) else 0.
        risk[:,g]/=max(risk[:,g].sum(),1e-9)
    return risk


def run(bundle_path=None):
    tr,va,te=[Windows(k) for k in [0,1,3]]
    prior=replay.training_prior(tr); risk=task_prior(tr)
    from pathlib import Path
    bundle_path=Path(bundle_path) if bundle_path else DEST/'forecast.joblib'
    bundle=joblib.load(bundle_path); bundle_hash=sha256(bundle_path); original=replay.select_nodes
    def select(policy,t,x,m,budget,prior,rng,settings=None):
        if policy!='task_aware': return original(policy,t,x,m,budget,prior,rng,settings)
        supported=np.flatnonzero(prior[2]); k=max(1,int(np.ceil(len(supported)*budget)))
        if not len(x): return supported[:k]
        clock=np.arange(len(m))[:,None]
        age=len(m)-1-np.where(m.any(-1),clock,-60).max(0)
        weights=np.array(settings['weights'])
        utility=(risk@weights)*(age+1.)
        # A coverage floor prevents a low-variance but supported sensor being
        # permanently starved. All ages come only from revealed observations.
        utility+=settings.get('coverage',.03)*age
        utility[~prior[2]]=-np.inf
        return np.argsort(utility)[-k:]
    replay.select_nodes=select
    validation=[]; results=[]; acceptance_rows=[]
    try:
        with threadpool_limits(2):
            for budget in [.5,.7]:
                options=[dict(weights=w,coverage=c) for w in [[1,1,1],[3,1,1],[1,3,3],[1,10,10]] for c in [.01,.1]]
                full=replay.build_policy_windows(va,'full',1.,prior)
                ref=metrics(predict(full[0],full[1],bundle),full[2],full[3],va.scale)
                scored=[]
                for setting in options:
                    x,m,y,ym,ends,costs=replay.build_policy_windows(va,'task_aware',budget,prior,settings=setting)
                    score=metrics(predict(x,m,bundle),y,ym,va.scale)
                    objective=float(np.mean([score['modalities'][g]['normalized_mae']/max(ref['modalities'][g]['normalized_mae'],1e-9) for g in TARGETS]))
                    scored.append(dict(settings=setting,validation_relative_macro_mae=objective))
                chosen=min(scored,key=lambda r:r['validation_relative_macro_mae'])['settings']
                validation.append(dict(budget=budget,options=scored,chosen=chosen))
                compared=[]
                for policy in ['random','round_robin','change','rule_proxy','information_gain','task_aware']:
                    for seed in ([41,42,43] if policy=='random' else [42]):
                        settings=chosen if policy=='task_aware' else dict(coverage_bonus=.03)
                        x,m,y,ym,ends,costs=replay.build_policy_windows(te,policy,budget,prior,seed=seed,settings=settings)
                        score=metrics(predict(x,m,bundle),y,ym,te.scale)
                        compared.append(dict(policy=policy,seed=seed,budget=budget,metrics=score,costs=costs,
                            attempts=sum(r['query_attempts'] for r in costs),
                            packets=sum(r['received_packets'] for r in costs)))
                        print('active',budget,policy,seed,score['macro_normalized_mae'],flush=True)
                candidate=next(r for r in compared if r['policy']=='task_aware')
                for g in TARGETS:
                    baselines=[r for r in compared if r['policy']!='task_aware' and r['attempts']==candidate['attempts']]
                    best=min(baselines,key=lambda r:r['metrics']['modalities'][g]['normalized_mae'])
                    row=acceptance(f'budget_{budget}.{g}.normalized_mae',
                        best['metrics']['modalities'][g]['normalized_mae'],candidate['metrics']['modalities'][g]['normalized_mae'])
                    row.update(baseline_policy=best['policy'],baseline_seed=best['seed'],
                        equal_query_budget=True,baseline_packets=best['packets'],candidate_packets=candidate['packets'])
                    acceptance_rows.append(row)
                results.extend(compared)
    finally:
        replay.select_nodes=original
    write_json(DEST/'active.json',dict(acceptance=acceptance_rows,results=results,validation=validation,
        predictor='same validation-selected scale-equivariant expert model for ALL policies',
        cost='equal query attempts; raw accepted/duplicate/rejected packet costs also reported separately',
        train_risk=risk.tolist(),no_future_access=True,no_physical_spatial_interpretation=True,
        predictor_bundle=str(bundle_path),predictor_sha256=bundle_hash,
        expert_version=bundle.get('expert_version',1)))
    return acceptance_rows
