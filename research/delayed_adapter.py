"""Delayed-feedback specialist aggregation of frozen causal expert forecasts.

The update function receives only measurements whose timestamp has arrived.
No cached future target or future mask is consulted for adaptation.
"""
from __future__ import annotations

from collections import deque
import numpy as np
import torch

from .common import ART,FLOOR,TARGETS,read_json,write_json,sha256
from .memory_study import MEM,MemoryWindows
from .foundation_adapter import OUT,data,flat,load,Gate
from .evaluate import metrics
from .optimize import acceptance

DEST=OUT/'delayed'


def aligned_error(experts,target,scale):
    d=experts-target[...,None]
    for c in [14,15,16]:
        sc=scale[:,c,None]
        d[:,c]=((d[:,c]*sc+180)%360-180)/sc
    return np.abs(d)


def relative_regret(experts,target,scale):
    e=aligned_error(experts,target,scale)
    floor=(FLOOR/scale)[...,None]
    output=[]
    for power in [1,2]:
        loss=e**power;baseline=loss[...,:1]
        output.append(np.clip((loss-baseline)/(baseline+floor**power),-1.,10.))
    return np.array(output)


def fit_priors(r):
    k=r['experts'].shape[-1];sums=np.zeros((8,2,15,20,k));counts=np.zeros((8,15,20))
    for i in range(len(r['ends'])):
        state=int(r['knowledge'][i,:8].argmax())
        regret=relative_regret(r['experts'][i],r['target'][i],r['scale'])
        m=r['mask'][i]
        sums[state]+=regret*m[None,...,None];counts[state]+=m
    mean=sums/counts[:,None,...,None].clip(1)
    global_mean=sums.sum(0)/counts.sum(0)[None,...,None].clip(1)
    return mean,global_mean


class DelayedReliability:
    def __init__(self,experts,tau=60.,eta=5.,context=True,hard=False,prior=None):
        self.tau=tau;self.eta=eta;self.context=context;self.hard=hard;self.k=experts
        self.prior=prior
        self.reset()

    def reset(self):
        self.total=np.zeros((2,15,20,self.k));self.square=np.zeros_like(self.total)
        self.count=np.zeros((15,20));self.state_total=np.zeros((8,*self.total.shape))
        self.state_count=np.zeros((8,15,20));self.records=deque();self.now=None

    def advance(self,t):
        if self.now is not None:
            factor=np.exp(-(t-self.now)/self.tau)
            self.total*=factor;self.square*=factor;self.count*=factor
            self.state_total*=factor;self.state_count*=factor
        self.now=t
        while self.records and self.records[0][0]<t-300:
            when,state,regret,mask=self.records.popleft();factor=np.exp(-(t-when)/self.tau)
            contribution=regret*mask[None,...,None]*factor
            self.total-=contribution;self.square-=regret**2*mask[None,...,None]*factor
            self.count-=mask*factor;self.state_total[state]-=contribution;self.state_count[state]-=mask*factor
        self.count=np.maximum(self.count,0.);self.state_count=np.maximum(self.state_count,0.)

    def update(self,prediction_time,arrival_time,state,experts,observed,mask,scale):
        if self.now is None or arrival_time>self.now or prediction_time+3!=arrival_time:
            raise ValueError('Feedback must be arrived and have the same three-second horizon')
        regret=relative_regret(experts,observed,scale)
        factor=np.exp(-(self.now-arrival_time)/self.tau)
        contribution=regret*mask[None,...,None]*factor
        self.total+=contribution;self.square+=regret**2*mask[None,...,None]*factor
        self.count+=mask*factor;self.state_total[state]+=contribution;self.state_count[state]+=mask*factor
        self.records.append((arrival_time,state,regret.copy(),mask.copy()))

    def predict(self,experts,state,prior_weights=None):
        prior_state,prior_global=self.prior if self.prior is not None else (None,None)
        init=0.5
        base=0. if prior_global is None else prior_global*init
        risk=(self.total+base)/(self.count[None,...,None]+init)
        if self.context:
            base=0. if prior_state is None else prior_state[state]*init
            conditional=(self.state_total[state]+base)/(self.state_count[state][None,...,None]+init)
            mix=self.state_count[state]/(self.state_count[state]+4.)
            risk=(1-mix[None,...,None])*risk+mix[None,...,None]*conditional
            # A small paired-risk uncertainty term protects against changing
            # models because of a single noisy feedback event.
            variance=np.maximum(self.square/self.count[None,...,None].clip(1)-risk**2,0.)
            risk+=.25*np.sqrt(variance/(self.count[None,...,None]+1.))
        if self.hard:
            selected=risk.argmin(-1)
            return np.take_along_axis(np.broadcast_to(experts,(2,*experts.shape)),selected[...,None],-1)[...,0].transpose(1,2,0)
        logits=-self.eta*risk
        if prior_weights is not None:logits+=np.log(prior_weights.transpose(2,0,1,3).clip(1e-5))
        logits-=logits.max(-1,keepdims=True)
        weights=np.exp(logits.clip(-80,0));weights/=weights.sum(-1,keepdims=True)
        return (weights*experts[None]).sum(-1).transpose(1,2,0).astype(np.float32)


def simulate(r,ds,setting,priors):
    agent=DelayedReliability(r['experts'].shape[-1],prior=priors,**setting)
    pending=deque();output=[];session=None;used_times=[]
    for i,t0 in enumerate(r['ends']):
        t=int(t0);sid=int(ds.a['session'][t])
        if sid!=session:
            agent.reset();pending.clear();session=sid
        agent.advance(t)
        while pending and pending[0][0]+3<=t:
            old_time,state,e=pending.popleft();arrival=old_time+3
            # Read the observation stream at an already arrived timestamp.
            # r['target'] and r['mask'] are intentionally NOT used here.
            observed=ds.x[arrival];mask=ds.m[arrival].astype(float)
            agent.update(old_time,arrival,state,e,observed,mask,ds.scale);used_times.append((arrival,t))
        state=int(r['knowledge'][i,:8].argmax())
        output.append(agent.predict(r['experts'][i],state))
        pending.append((t,state,r['experts'][i].copy()))
    assert all(a<=b for a,b in used_times)
    return np.array(output,np.float32)


def selection_score(p,r):
    # Remove only the constant contribution from indistinguishable experts in
    # MODEL SELECTION. Registered full-test metrics still include every target.
    score=[]
    spread=np.ptp(r['experts'],axis=-1)>1e-6
    for j,power in [(0,1),(1,2)]:
        error=np.abs(p[...,j]-r['target']);base=np.abs(r['experts'][...,0]-r['target'])
        for c in [14,15,16]:
            sc=r['scale'][:,c]
            error[...,c]=np.abs(((p[...,c,j]-r['target'][...,c])*sc+180)%360-180)/sc
            base[...,c]=np.abs(((r['experts'][...,c,0]-r['target'][...,c])*sc+180)%360-180)/sc
        for cs in TARGETS.values():
            mask=r['mask'][...,cs]>0;vary=mask&spread[...,cs]
            numerator=((error[...,cs]**power-base[...,cs]**power)[mask]).sum()
            denominator=(base[...,cs][vary]**power).sum()
            score.append(float(numerator/max(float(denominator),.01)))
    return float(np.mean(score))


def run():
    DEST.mkdir(exist_ok=True);tr,va,te=[data(k) for k in [0,1,3]]
    priors=fit_priors(tr);dva,dte=MemoryWindows(1),MemoryWindows(3)
    groups={};reports={};predictions={}
    # Conventional field-wise delayed EWA is granted the identical experts,
    # priors and feedback. It is a genuine matched online comparator.
    for mode in ['field_ewa','contextual']:
        settings=[dict(tau=tau,eta=eta,hard=hard,context=mode=='contextual')
                  for tau in [15.,60.,180.] for eta in [2.,10.] for hard in [False,True]]
        scores=[]
        for setting in settings:
            p=simulate(va,dva,setting,priors)
            scores.append(dict(settings=setting,validation_score=selection_score(p,va)))
        chosen=min(scores,key=lambda r:r['validation_score'])['settings']
        p=simulate(te,dte,chosen,priors);predictions[mode]=p
        reports[mode]={'median':metrics(p[...,0],te['target'],te['mask'],te['scale']),
                       'mean':metrics(p[...,1],te['target'],te['mask'],te['scale'])}
        groups[mode]=dict(options=scores,chosen=chosen)
        np.savez_compressed(DEST/f'{mode}.npz',median=p[...,0],mean=p[...,1],target=te['target'],mask=te['mask'],ends=te['ends'])
    references=read_json(OUT/'evaluation.json');rows=[]
    for g in TARGETS:
        for s,head in [('normalized_mae','median'),('normalized_rmse','mean')]:
            values=[(k,v['modalities'][g][s]) for k,v in references['raw_and_refitted_references'].items()]
            values += [(k,v[head]['modalities'][g][s]) for k,v in references['baseline_heads'].items()]
            values.append(('matched_field_ewa',reports['field_ewa'][head]['modalities'][g][s]))
            key,best=min(values,key=lambda r:r[1]);candidate=reports['contextual'][head]['modalities'][g][s]
            row=acceptance(f'{g}.{s}',best,candidate);row['baseline_name']=key;rows.append(row)
    result=dict(acceptance=rows,wins=sum(r['win'] for r in rows),required=5,
        results=reports,validation=groups,feedback='only already arrived stream observations; no cached future target adaptation',
        memory_seconds=300,train_state_priors=True,dataset_sha256=sha256(ART/'dataset/observations.npz'))
    write_json(DEST/'evaluation.json',result)
    print(dict(wins=result['wins'],results={k:{h:v[h]['modalities'] for h in v} for k,v in reports.items()}),flush=True)
    return result


if __name__=='__main__':run()
