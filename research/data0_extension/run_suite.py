
"""Validation-only tuning and fixed test suite, preserving every result."""
from pathlib import Path
import json,time,sys,concurrent.futures,os
from common import *
from threadpoolctl import threadpool_limits
from replay import run
def job(args):
 scene,seed,k,policy,ablation,overrides,trace=args
 with threadpool_limits(1):return run(scene,seed,k,policy,ablation,trace,overrides)
def execute(jobs,path,workers=3):
 out=[];start=time.perf_counter();donekeys=set()
 if path.exists():
  previous=read(path);out=previous.get('results',[]);donekeys={(r['scene_id'],r['seed'],r['k'],r['policy'],r['ablation'],json.dumps(r.get('config',{}),sort_keys=True)) for r in out}
 def key(j):
  sid,seed,k,policy,ab,override,trace=j
  if ab in ['no_active','no_active_no_fusion']:policy='RoundRobin'
  return (sid,seed,k,policy,ab,json.dumps(override or {},sort_keys=True))
 jobs_remaining=[j for j in jobs if key(j) not in donekeys]
 # Resume only missing jobs; completed experiments remain unchanged.
 with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
  futures={pool.submit(job,j):j for j in jobs_remaining}
  for future in concurrent.futures.as_completed(futures):
   j=futures[future];r=future.result();r['config']=j[5] or {};out.append(r)
   write(path,dict(results=out,completed=len(out),planned=len(jobs),elapsed_seconds=time.perf_counter()-start))
   if len(out)%10==0 or len(out)==len(jobs):print(path.stem,len(out),'/',len(jobs),'sec',round(time.perf_counter()-start,1),flush=True)
 return out
def tune():
 jobs=[]
 for tau in [2.,3.,5.]:
  for w in [.1,.3,1.]:
   for row in scenes('validation'):jobs.append((row['scene_id'],11,6,'Full','none',dict(tau=tau,knowledge_weight=w),False))
 out=execute(jobs,RESULTS/'validation_grid.json')
 candidates=[]
 for tau in [2.,3.,5.]:
  for w in [.1,.3,1.]:
   rows=[r for r in out if r['config']==dict(tau=tau,knowledge_weight=w)]
   score=float(np.mean([r['normalized_mae']+.25*(1-r['physical_retention'])+.05*(1-r['fault_f1']) for r in rows]))
   candidates.append(dict(tau=tau,knowledge_weight=w,validation_objective=score))
 best=min(candidates,key=lambda r:r['validation_objective'])
 write(RESULTS/'selected_config.json',dict(**best,rank=8,selection='six validation trajectories only; nMAE + .25 physical false-rejection + .05 fault (1-F1)',candidates=candidates))
 print('SELECTED',best,flush=True)
def test():
 jobs=[]
 for row in scenes('test'):
  sid=row['scene_id']
  for seed in [11,23,37]:
   for pol in ['RoundRobin','Random','Variance','CooperativeV2','Information','Full']:
    jobs.append((sid,seed,6,pol,'none',None,sid==26 and seed==11))
   for ab in ['no_quality','no_fusion','no_codec','single_scale','no_graph','frozen_knowledge','no_active_no_fusion']:
    jobs.append((sid,seed,6,'Full',ab,None,sid==26 and seed==11))
   jobs.append((sid,seed,12,'Full','none',None,False))
  for k in [3,9]:
   for pol in ['RoundRobin','Random','Full']:jobs.append((sid,11,k,pol,'none',None,False))
 out=execute(jobs,RESULTS/'replay_results.json')
 write(RESULTS/'test_protocol.json',dict(independent_scenes=10,model_seeds=[11,23,37],minutes_per_scene=5760,warmup_excluded=24,main_budget=6,sensitivity_budgets=[3,9],jobs=len(jobs),ground_truth_usage='after the causal replay only',source='synthetic proxy',selection_frozen=read(RESULTS/'selected_config.json')))
if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 if sys.argv[-1]=='tune':tune()
 elif sys.argv[-1]=='test':test()
 else:raise SystemExit('Specify tune or test')
