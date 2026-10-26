"""Common causal long-memory protocol; frozen targets and untouched v1 results.

All methods receive the same 300-second maximum history. Missing history is
zero padded and masked, never invented; partition, session and reboot resets
apply before any estimator can access the observations.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path
import numpy as np

from .common import ART,read_json,write_json,sha256
from .dataset import Windows
from .optimize import DEST

MEM=DEST/'memory'


class MemoryWindows(Windows):
    def __init__(self,split,history=300,**kwargs):
        super().__init__(split,**kwargs)
        self.split=split;self.history=history

    def __getitem__(self,index):
        t=int(self.ends[index]);sid=int(self.a['session'][t])
        boundary=self.meta['sessions'][sid]['partition_boundaries'][self.split]
        start=max(t-self.history+1,boundary)
        x=np.zeros((self.history,15,20),np.float32);m=np.zeros_like(x)
        age=np.ones_like(x)
        sl=slice(start,t+1);offset=self.history-(t-start+1)
        xx=self.x[sl].copy();mm=self.m[sl].copy();epochs=self.a['epoch'][sl]
        # Source epochs are inferred causally in the frozen dataset. A new
        # epoch invalidates older memory for this node, even if a modality was
        # missing in the newest packet.
        for n in range(15):
            seen=np.flatnonzero(epochs[:,n]>=0)
            if len(seen):mm[:,n]&=(epochs[:,n]==epochs[seen[-1],n])[:,None]
        xx[~mm]=0.
        x[offset:]=xx;m[offset:]=mm
        age[offset:]=np.minimum(self.age[sl],60)/60.
        return x,m,age,self.x[t+self.horizon].copy(),self.m[t+self.horizon].astype(np.float32),np.int64(t)


def freeze():
    MEM.mkdir(exist_ok=True)
    path=MEM/'contract.json'
    if path.exists():return read_json(path)
    original=read_json(DEST/'contract.json')
    result=dict(version=2,history=300,horizon=3,dataset_sha256=original['dataset_sha256'],
        metrics={k:original['metrics'][k] for k in ['forecast','active']},
        required_wins={k:original['required_wins'][k] for k in ['forecast','active']},
        rationale='32-second windows discard available earlier measurements after long modality gaps',
        selection='train fitting; validation selection; calibration interval fitting; repeated test is development only',
        invariants=['same endpoints, future targets, masks and scaling as original benchmark',
            'every baseline and candidate receives identical causal memory budget',
            'reset at raw partition start, session start and observed source epoch',
            'pad missing history with masked zeros; never read future measurements',
            'active replay only retains observations actually revealed by that policy',
            'keep original 32-second benchmark and failures unchanged'],
        baseline_training='original architectures refitted with the same epochs, seeds, optimization and input information',
        no_physical_ground_truth_added=True)
    write_json(path,result)
    # The unchanged training routine binds models to this immutable byte copy.
    dest=MEM/'training/dataset';dest.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(ART/'dataset/observations.npz',dest/'observations.npz')
    assert sha256(dest/'observations.npz')==original['dataset_sha256']
    return result


def train(kind,name,seed,epochs,graph=True,quality=True,quantize=True):
    freeze()
    from . import train as original
    original.Windows=MemoryWindows
    original.ART=MEM/'training'
    return str(original.train(name=name,kind=kind,seed=seed,epochs=epochs,batch=32,device='cpu',
        graph=graph,quality=quality,quantize=quantize))


def classical():
    freeze()
    from .evaluate import baseline_predictions,fit_ridge,metrics
    from threadpoolctl import threadpool_limits
    tr,va,te=[MemoryWindows(k) for k in [0,1,3]]
    with threadpool_limits(2):
        candidates=[];models=[]
        for alpha in [10.,1000.]:
            model=fit_ridge(tr,alpha);pred,y,m=baseline_predictions(va,model)
            score=metrics(pred['ridge'],y,m,va.scale)
            candidates.append(dict(alpha=alpha,validation_mae=score['macro_normalized_mae']))
            models.append(model)
        selected=int(np.argmin([r['validation_mae'] for r in candidates]))
        pred,y,m=baseline_predictions(te,models[selected])
        result={k:metrics(v,y,m,te.scale) for k,v in pred.items()}
    np.savez_compressed(MEM/'classical_predictions.npz',**pred,target=y,mask=m,ends=te.ends)
    write_json(MEM/'classical.json',dict(results=result,ridge_validation=candidates,
        selected_ridge=selected,history=te.history,windows=len(te),same_target_hash=sha256(ART/'dataset/observations.npz')))
    return {k:v['modalities'] for k,v in result.items()}


def main():
    p=argparse.ArgumentParser(__doc__)
    p.add_argument('task',choices=['freeze','classical','train'])
    p.add_argument('--kind',choices=['active','gru'],default='active')
    p.add_argument('--name',default='active_seed11');p.add_argument('--seed',type=int,default=11)
    p.add_argument('--epochs',type=int,default=35)
    p.add_argument('--no-graph',action='store_true');p.add_argument('--no-quality',action='store_true')
    p.add_argument('--no-quantize',action='store_true')
    args=p.parse_args()
    if args.task=='train':result=train(args.kind,args.name,args.seed,args.epochs,
        graph=not args.no_graph,quality=not args.no_quality,quantize=not args.no_quantize)
    elif args.task=='classical':result=classical()
    else:result=freeze()
    print(result,flush=True)


if __name__=='__main__':main()
