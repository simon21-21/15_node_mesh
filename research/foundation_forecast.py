"""Local Chronos-2-Small comparator; no sensor-data upload or future covariates."""
from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

# Scope model caches and optional telemetry settings to this research process.
from .common import ART,ROOT,TARGETS,CAPABILITY,write_json,read_json,sha256
FOUND=ART/'foundation'
os.environ['HF_HOME']=str(FOUND/'hf-cache')
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['HF_HUB_DISABLE_XET']='1'
os.environ['TOKENIZERS_PARALLELISM']='false'
MODEL_ID='autogluon/chronos-2-small'
MODEL_PATH=FOUND/'models/chronos-2-small'


def download():
    from huggingface_hub import HfApi,snapshot_download
    info=HfApi(token=False).model_info(MODEL_ID)
    path=snapshot_download(MODEL_ID,revision=info.sha,token=False,local_dir=MODEL_PATH,
        allow_patterns=['config.json','model.safetensors'],max_workers=2)
    files={p.name:sha256(p) for p in Path(path).glob('*') if p.is_file()}
    write_json(FOUND/'provenance.json',dict(model_id=MODEL_ID,revision=info.sha,files=files,
        source='https://huggingface.co/autogluon/chronos-2-small',
        implementation='https://github.com/amazon-science/chronos-forecasting',
        sensor_data_uploaded=False,weights_format='safetensors',remote_python_code=False))
    return dict(path=str(path),files=files)


def load():
    import torch
    from chronos import Chronos2Pipeline
    torch.set_num_threads(4)
    return Chronos2Pipeline.from_pretrained(str(MODEL_PATH),device_map='cpu',
        dtype=torch.float32,local_files_only=True)


def inputs(x,m,scale):
    """One multivariate task per prediction time; never mix times in a group."""
    import numpy as np
    import torch
    values=[];indices=[]
    for n in range(15):
        for c in range(20):
            if not CAPABILITY[n,c] or not m[:,n,c].any():continue
            valid=m[:,n,c]>0;series=np.full(len(x),np.nan,np.float32)
            v=x[:,n,c][valid]
            if c in [14,15,16]:
                v=np.unwrap(v*scale[n,c]*np.pi/180)*180/np.pi/scale[n,c]
                v+=x[:,n,c][valid][-1]-v[-1]
            series[valid]=v;values.append(series);indices.append((n,c))
    return torch.tensor(np.array(values,dtype=np.float32).reshape(-1,len(x))),indices


def probe():
    import numpy as np
    import torch
    model=load();start=time.perf_counter()
    time_axis=torch.arange(300,dtype=torch.float32)
    series=torch.stack([torch.sin(time_axis/20),torch.cos(time_axis/17)])
    q,mean=model.predict_quantiles([series],prediction_length=3,context_length=300,
        quantile_levels=[.1,.5,.9],batch_size=128,cross_learning=False)
    unrelated=torch.stack([series[0]*1000+500,series[1]*1000-500,time_axis])
    paired,_=model.predict_quantiles([series,unrelated],prediction_length=3,
        context_length=300,quantile_levels=[.1,.5,.9],batch_size=128,cross_learning=False)
    difference=float(torch.max(torch.abs(q[0]-paired[0])))
    assert torch.allclose(q[0],paired[0],atol=1e-4,rtol=1e-5)
    assert torch.equal(mean[0],q[0][...,1])
    report=dict(quantile_shape=list(q[0].shape),point_shape=list(mean[0].shape),
        seconds=time.perf_counter()-start,torch=torch.__version__,device='cpu',
        finite=bool(torch.isfinite(q[0]).all()),point=mean[0].tolist(),
        point_statistic='median',cross_window_batch_difference=difference,
        multivariate_group_sizes=[2,3],library_point_equals_q50=True)
    write_json(FOUND/'probe.json',report)
    return report


def evaluate(splits=(1,3)):
    import numpy as np
    from .memory_study import MemoryWindows
    from .evaluate import metrics
    model=load();result={};start=time.perf_counter();provenance=read_json(FOUND/'provenance.json')
    if (FOUND/'evaluation.json').exists():
        previous=read_json(FOUND/'evaluation.json')
        if (previous['model_provenance']==provenance and
            previous['dataset_sha256']==sha256(ART/'dataset/observations.npz')):
            result=previous['results']
    for split in splits:
        ds=MemoryWindows(split);point=[];median=[];targets=[];masks=[];cold=[]
        for first in range(0,len(ds),8):
            rows=[ds[i] for i in range(first,min(first+8,len(ds)))]
            tasks=[];locations=[];lookup={}
            for j,row in enumerate(rows):
                task,loc=inputs(row[0],row[1],ds.scale);locations.append(loc)
                if loc:
                    lookup[j]=len(tasks);tasks.append(task)
                else:cold.append(int(row[-1]))
            if tasks:
                qs,means=model.predict_quantiles(tasks,prediction_length=3,context_length=300,
                    quantile_levels=[.1,.5,.9],batch_size=256,cross_learning=False)
            for j,(row,loc) in enumerate(zip(rows,locations)):
                p=np.zeros((15,20),np.float32);med=p.copy()
                if loc:
                    q,mean=qs[lookup[j]],means[lookup[j]]
                    for v,(n,c) in enumerate(loc):
                        p[n,c]=float(mean[v,-1]);med[n,c]=float(q[v,-1,1])
                point.append(p);median.append(med);targets.append(row[3]);masks.append(row[4])
            if first%80==0:print('Chronos local inference',split,first,len(ds),flush=True)
        point,median,y,m=map(np.array,[point,median,targets,masks])
        report=dict(point=metrics(point,y,m,ds.scale),median=metrics(median,y,m,ds.scale))
        result[str(split)]=report
        np.savez_compressed(FOUND/f'chronos_split{split}.npz',point=point,median=median,target=y,mask=m,ends=ds.ends)
        write_json(FOUND/'evaluation.json',dict(results=result,seconds=time.perf_counter()-start,
            dataset_sha256=sha256(ART/'dataset/observations.npz'),context=300,horizon=3,
            cross_learning_across_windows=False,no_future_covariates=True,
            library_point_statistic='median; packaged pipeline returns q0.5 under its mean variable name',
            completely_empty_context_endpoints=cold,empty_context_fallback='train normalized center, same as persistence; targets retained',
            sensor_data_uploaded=False,pretraining='public external corpus; local zero-shot comparator',
            completed_split=int(split),execution_splits=list(splits),
            model_provenance=provenance))
    return {k:v['median']['modalities'] for k,v in result.items()}


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('task',choices=['download','probe','evaluate'])
    p.add_argument('--split',type=int,choices=[0,1,2,3],help='explicitly cache one frozen partition; preserve completed others')
    args=p.parse_args()
    print(evaluate(splits=[args.split]) if args.task=='evaluate' and args.split is not None else globals()[args.task](),flush=True)
