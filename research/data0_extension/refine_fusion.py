"""Validation-fitted local/global complementary readout. Version 1 results are retained."""
from common import *
from replay import run
from run_suite import execute
from threadpoolctl import threadpool_limits
import sys

def main():
 weights={}
 for seed in [11,23,37]:
  path=RESULTS/f'fusion_weight_{seed}.json'
  if path.exists():weights[seed]=read(path)['weight'];continue
  gg=[];ll=[];tt=[]
  for row in scenes('validation'):
   sid=row['scene_id']
   with threadpool_limits(1):run(sid,seed,6,'Full','none',True,dict(trace_prefix='validation_pair'))
   with np.load(RESULTS/f'validation_pair_{sid}_{seed}_6_Full_none.npz') as a:
    gg.append(a['prediction']);ll.append(a['local_prediction']);tt.append(a['reference'])
  g=np.concatenate(gg);l=np.concatenate(ll);truth=np.concatenate(tt)
  # Minimize validation squared error separately for each physical response.
  d=g-l;res=truth-l;lam=np.clip(np.sum(d*res,axis=0)/np.maximum(np.sum(d*d,axis=0),1e-12),0,1)
  weights[seed]=lam.tolist()
  write(path,dict(weight=weights[seed],global_validation=metrics(g,truth),local_validation=metrics(l,truth),hybrid_validation=metrics(l+lam*d,truth),selection='six validation scenes only; bounded convex MSE minimizer; weights frozen before refinement test',reason='rank-eight global subspace loses local response information; residual local experts restore installed-sensor constraints'))
  print('WEIGHT',seed,float(lam.mean()),flush=True)
 jobs=[]
 for row in scenes('test'):
  sid=row['scene_id']
  for seed in [11,23,37]:
   cfg=dict(fusion_weight=weights[seed],trace_prefix='refined_trace')
   for policy in ['RoundRobin','Random','Information','Full']:
    jobs.append((sid,seed,6,policy,'none',cfg,sid==26 and seed==11))
   for ab in ['no_quality','frozen_knowledge']:
    jobs.append((sid,seed,6,'Full',ab,cfg,sid==26 and seed==11))
   jobs.append((sid,seed,12,'Full','none',cfg,False))
  for k in [3,9]:
   for policy in ['RoundRobin','Random','Full']:
    jobs.append((sid,11,k,policy,'none',dict(fusion_weight=weights[11],trace_prefix='refined_trace'),False))
 execute(jobs,RESULTS/'refined_results.json')
 write(RESULTS/'refinement_protocol.json',dict(version='readout-v2',test_scenes=10,jobs=len(jobs),reason='diagnosed after version-1 test: rank-eight reconstruction suppresses local responses',selection='weights fitted on validation only; version-1 outcomes preserved; test reused for development so this is development confirmation, not a fresh blind final test',weights=weights))

if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8');main()
