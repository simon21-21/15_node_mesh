"""Evidence for failure causes without deleting difficult evaluation targets."""
from __future__ import annotations

import numpy as np
from .common import ART, TARGETS, FIELDS, write_json, read_json
from .dataset import Windows
from .evaluate import last_observed
from .optimize import DEST


def run():
    ds=Windows(3); targets=[]; masks=[]; lasts=[]; histories=[]
    for i in range(len(ds)):
        x,m,age,y,ym,end=ds[i]
        targets.append(y); masks.append(ym); lasts.append(last_observed(x,m)); histories.append(m.any(0))
    y,mask,last,history=map(np.array,[targets,masks,lasts,histories]); mask=mask.astype(bool)
    error=np.abs(last-y)
    error[...,14:17]=np.abs((error[...,14:17]*ds.scale[...,14:17]+180)%360-180)/ds.scale[...,14:17]
    groups={}
    for group,cs in TARGETS.items():
        e=error[...,cs][mask[...,cs]]; order=np.sort(e)[::-1]; k=max(1,int(np.ceil(.01*len(e))))
        loc=np.argwhere(mask[...,cs]); rank=np.argsort(e)[-8:][::-1]; evidence=[]
        for j in rank:
            b,n,ci=loc[j]; c=cs[ci]; end=int(ds.ends[b]); t=end+ds.horizon
            evidence.append(dict(node_id=int(n+1),channel=FIELDS[c],end_frame=end,
                target_frame=t,session_id=int(ds.a['session'][t]),source_line=int(ds.a['line'][t,n]),
                last_normalized=float(last[b,n,c]),target_normalized=float(y[b,n,c]),
                absolute_error=float(error[b,n,c]),has_history=bool(history[b,n,c])))
        unsupported=mask[...,cs]&~history[...,cs]
        groups[group]=dict(observations=len(e),top_one_percent_absolute_error_fraction=float(order[:k].sum()/max(e.sum(),1e-10)),
            top_one_percent_squared_error_fraction=float((order[:k]**2).sum()/max((e**2).sum(),1e-10)),
            target_without_input_history=int(unsupported.sum()),
            absolute_error_without_history_fraction=float(error[...,cs][unsupported].sum()/max(e.sum(),1e-10)),
            examples=evidence)
    phases={}
    for p in range(4):
        d=Windows(p); valid=d.a['partition']==p
        phases[str(p)]=dict(frames=int(valid.sum()),observed_frames=int(d.m[valid].any((1,2)).sum()),
            samples=int(d.m[valid].sum()),windows=len(d),
            absolute_normalized_observation_p99=float(np.quantile(np.abs(d.x[valid][d.m[valid]]),.99)))
    quality=read_json(DEST/'quality.json') if (DEST/'quality.json').exists() else None
    report=dict(groups=groups,phases=phases,
        quality_identifiability=quality['audit'] if quality else None,
        interpretation='Error concentration and missing history are evidence of difficulty, not proof of an irreducible lower bound. No target removed.',
        observed_failure_causes=['original unbounded last-value skip bypasses quality',
            'small training IQR plus occasional extreme observations dominate normalized squared error',
            'legacy shift injection can be observationally identical to clean inputs',
            'grain index overhead exceeded entropy savings in the original encoder',
            'transition-classifier validation accuracy below persistence; reject promotion'])
    write_json(DEST/'diagnostics.json',report)
    return report
