"""Causal long-memory replay and train-only counterfactual sensing value."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import numpy as np

from .common import ART,TARGETS,read_json,write_json,sha256
from .dataset import Windows
from .memory_study import MEM,MemoryWindows,freeze
from .memory_online import components
from .memory_riskguard import guard
from .evaluate import metrics
from .replay import RevealingReplay,training_prior,select_nodes
from .optimize import acceptance


def predictor(x,m,scale):
    selected=read_json(MEM/'riskguard.json')['validation']
    output=[]
    for start in range(0,len(x),24):
        xx=x[start:start+24];mm=m[start:start+24]
        bank,names,e,age,valid=components(xx,mm,scale)
        result=np.zeros_like(bank[0]);cache={}
        for r in selected:
            if r['statistic']!='median':continue
            key=r['tau'],r['confidence_z']
            if key not in cache:cache[key]=guard(bank,e,age,valid,xx,mm,scale,*key,power=1)
            result[...,TARGETS[r['group']]]=cache[key][...,TARGETS[r['group']]]
        output.append(result)
    return np.concatenate(output)


def logged_packets(ds):
    counts=np.zeros((len(ds.x),15),np.int32)
    uptime=np.full((len(ds.x),15),-1,np.int64);sequence=np.full_like(uptime,-1)
    for session in ds.meta['sessions']:
        a,b=session['frame_start'],session['frame_end'];start=ds.a['time'][a]-1
        path=ART/'snapshot'/(session['session']+'.csv')
        with path.open(encoding='utf-8-sig',newline='') as f:
            for line,row in enumerate(csv.DictReader(f),2):
                try:
                    node=int(row['node_id'])-1
                    t=int(dt.datetime.fromisoformat(row['pc_time_iso']).timestamp()-start)+a
                    if not 0<=node<15 or not a<=t<b:continue
                    counts[t,node]+=1
                    if line==ds.a['line'][t,node]:
                        uptime[t,node]=int(row['sample_uptime_ms']);sequence[t,node]=int(row['sequence'])
                except (ValueError,KeyError,TypeError):continue
    return counts,uptime,sequence


def train_value():
    freeze();ds=MemoryWindows(0,step=3)
    rows=[ds[i] for i in range(len(ds))]
    x=np.array([r[0] for r in rows]);m=np.array([r[1] for r in rows])
    y=np.array([r[3] for r in rows]);ym=np.array([r[4] for r in rows])
    gaps=[0,1,2,4,8,16,32,64];losses=[]
    for gap in gaps:
        mm=m.copy()
        if gap:mm[:,-gap:]=0
        p=predictor(x,mm,ds.scale);error=np.abs(p-y)
        error[...,14:17]=np.abs(((p[...,14:17]-y[...,14:17])*ds.scale[...,14:17]+180)%360-180)/ds.scale[...,14:17]
        loss=np.zeros((15,3))
        for j,cs in enumerate(TARGETS.values()):
            for n in range(15):
                valid=ym[:,n,cs]>0
                if valid.any():loss[n,j]=error[:,n,cs][valid].mean()
        losses.append(loss)
        print('sensing utility trained gap',gap,flush=True)
    losses=np.array(losses)
    # Query value is learned from observed predictive regret, rather than raw
    # variance that could simply reward a noisy sensor. Enforce nondecreasing
    # uncertainty with missing-history duration to reduce sampling variance.
    regret=np.maximum.accumulate(np.maximum(losses-losses[:1],0.),axis=0)
    norm=np.maximum(losses[0].sum(0),.01)
    regret/=norm[None,None,:]
    result=dict(gaps=gaps,losses=losses.tolist(),regret=regret.tolist(),
        training_windows=len(ds),fit_split='train only, every third frozen train endpoint',
        predictor_sha256=sha256(MEM/'riskguard.json'),monotone_missing_history_risk=True)
    write_json(MEM/'sensing_value.json',result)
    return result


def replay_windows(ds,policy,budget,prior,packet_data,value,settings=None,seed=42):
    settings=settings or {};rng=np.random.default_rng(seed)
    counts,uptime,sequence=packet_data
    requested=set(ds.ends.tolist());xs=[];ms=[];ys=[];masks=[];ends=[];logs=[]
    supported=np.flatnonzero(prior[2]);k=max(1,int(np.ceil(len(supported)*budget)))
    for sid in np.unique(ds.a['session'][ds.ends]):
        frame_ends=ds.ends[ds.a['session'][ds.ends]==sid]
        start=ds.meta['sessions'][int(sid)]['partition_boundaries'][ds.split]
        finish=int(frame_ends.max());sl=slice(start,finish+1)
        env=RevealingReplay(ds.x[sl],ds.m[sl],counts[sl],history=300)
        observed_up=np.full(15,-1,np.int64);observed_seq=np.full(15,-1,np.int64)
        warm_packets=0;warm_attempts=0;last_seen=np.full(15,-1000,int)
        for local,t in enumerate(range(start,finish+1)):
            vx,vm=env.visible_history()
            if local<32 or policy=='full':action=supported
            elif policy=='counterfactual_value':
                age=np.minimum(local-1-last_seen,300)
                weights=np.array(settings.get('weights',[1.,1.,1.]))
                # Fresh observation's expected benefit, learned from train
                # targets only. No unrevealed measurement or epoch is consulted.
                scores=np.zeros(15)
                table=np.array(value['regret']);gaps=np.array(value['gaps'])
                for n in supported:
                    risk=np.array([np.interp(age[n]+1,gaps,table[:,n,j]) for j in range(3)])
                    scores[n]=risk@weights
                scores+=settings.get('coverage',.001)*age
                if settings.get('availability',False):
                    # Estimate reporting rhythm only from already revealed mask.
                    for n in supported:
                        at=np.flatnonzero(vm[:,n].any(-1))
                        if len(at)>=4:
                            interval=max(1.,float(np.median(np.diff(at[-8:]))))
                            phase=(age[n]+1)%interval
                            scores[n]*=.2+.8*np.exp(-min(phase,interval-phase)**2/2.)
                scores[~prior[2]]=-np.inf;action=np.argsort(scores)[-k:]
            else:action=select_nodes(policy,local,vx,vm,budget,prior,rng,settings)
            # The action exists before measurement counters or values can be
            # inspected. Reset memory only on a reboot detectable from counters
            # that this policy actually received, never from the hidden epoch map.
            env.advance(action)
            for n in action:
                up=uptime[t,n];seq=sequence[t,n]
                if up<0:continue
                reboot=observed_up[n]-up>5000 and seq<=4 and observed_seq[n]>8
                wrap=observed_up[n]>0xF0000000 and up<0x10000000
                if reboot or wrap:
                    env.x[:local,n]=0;env.m[:local,n]=0
                observed_up[n]=up;observed_seq[n]=seq
                if env.m[local,n].any():last_seen[n]=local
            if local<32:warm_packets=env.received;warm_attempts=env.attempts
            if t in requested:
                hx,hm=env.visible_history();pad=300-len(hx)
                xs.append(np.pad(hx,((pad,0),(0,0),(0,0))))
                ms.append(np.pad(hm.astype(np.float32),((pad,0),(0,0),(0,0))))
                ys.append(ds.x[t+ds.horizon]);masks.append(ds.m[t+ds.horizon]);ends.append(t)
        logs.append(dict(session_id=int(sid),received_packets=env.received-warm_packets,
            query_attempts=env.attempts-warm_attempts,full_packets=int(counts[sl][32:,supported].sum()),
            common_warmup_packets=warm_packets))
    return np.array(xs),np.array(ms),np.array(ys),np.array(masks),np.array(ends),logs


def run():
    freeze();tr,va,te=[MemoryWindows(k) for k in [0,1,3]]
    prior=training_prior(tr);value=read_json(MEM/'sensing_value.json')
    packets=logged_packets(te);validation=[];results=[];rows=[]
    for budget in [.5,.7]:
        scores=[]
        options=[dict(weights=w,coverage=.001,availability=a)
                 for w in [[1,1,1],[1,3,3],[3,1,1]] for a in [False,True]]
        vp=logged_packets(va)
        full=replay_windows(va,'full',1.,prior,vp,value)
        ref=metrics(predictor(full[0],full[1],va.scale),full[2],full[3],va.scale)
        for setting in options:
            x,m,y,ym,ends,costs=replay_windows(va,'counterfactual_value',budget,prior,vp,value,setting)
            report=metrics(predictor(x,m,va.scale),y,ym,va.scale)
            score=np.mean([report['modalities'][g]['normalized_mae']/max(ref['modalities'][g]['normalized_mae'],.01) for g in TARGETS])
            scores.append(dict(settings=setting,validation_score=float(score)))
        selected=min(scores,key=lambda r:r['validation_score'])['settings']
        information_grid=[]
        for coverage in [0.,.03,.1]:
            x,m,y,ym,ends,costs=replay_windows(va,'information_gain',budget,prior,vp,value,dict(coverage_bonus=coverage))
            report=metrics(predictor(x,m,va.scale),y,ym,va.scale)
            score=np.mean([report['modalities'][g]['normalized_mae']/max(ref['modalities'][g]['normalized_mae'],.01) for g in TARGETS])
            information_grid.append(dict(coverage_bonus=coverage,validation_score=float(score)))
        information_selected=min(information_grid,key=lambda r:r['validation_score'])['coverage_bonus']
        validation.append(dict(budget=budget,options=scores,selected=selected,
            information_gain_grid=information_grid,information_gain_selected=information_selected))
        compared=[]
        for policy in ['random','round_robin','change','rule_proxy','information_gain','counterfactual_value']:
            for seed in ([41,42,43] if policy=='random' else [42]):
                settings=selected if policy=='counterfactual_value' else dict(coverage_bonus=information_selected)
                x,m,y,ym,ends,costs=replay_windows(te,policy,budget,prior,packets,value,settings,seed)
                report=metrics(predictor(x,m,te.scale),y,ym,te.scale)
                item=dict(policy=policy,budget=budget,seed=seed,metrics=report,costs=costs,
                    query_attempts=sum(r['query_attempts'] for r in costs),
                    received_packets=sum(r['received_packets'] for r in costs))
                compared.append(item)
                print('memory replay',budget,policy,seed,report['macro_normalized_mae'],flush=True)
        candidate=compared[-1]
        for group in TARGETS:
            baseline=min(compared[:-1],key=lambda r:r['metrics']['modalities'][group]['normalized_mae'])
            row=acceptance(f'budget_{budget}.{group}.normalized_mae',
                baseline['metrics']['modalities'][group]['normalized_mae'],candidate['metrics']['modalities'][group]['normalized_mae'],
                comparable=(baseline['query_attempts']==candidate['query_attempts'] and
                            candidate['received_packets']<=baseline['received_packets']))
            row.update(baseline_policy=baseline['policy'],baseline_seed=baseline['seed'],
                query_attempts=candidate['query_attempts'],baseline_packets=baseline['received_packets'],candidate_packets=candidate['received_packets'])
            rows.append(row)
        results.extend(compared)
    write_json(MEM/'active.json',dict(acceptance=rows,results=results,validation=validation,
        history=300,predictor='same risk-guarded temporal expert model for every policy',
        cost='identical query attempts; candidate cannot spend more raw packets than the strongest-error comparator for a win',
        reset='only counters revealed after selecting that node; hidden epoch map never consulted',
        predictor_sha256=sha256(MEM/'riskguard.json'),value_sha256=sha256(MEM/'sensing_value.json')))
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('task',choices=['fit-value','replay']);args=p.parse_args()
    print(train_value() if args.task=='fit-value' else run(),flush=True)
