"""Repair missing event-sidecar metrics without changing actions or response estimates."""
from common import *
from run_suite import job
import concurrent.futures,sys

def main():
 path=RESULTS/'confirmatory_results.json';d=read(path);indices=[i for i,r in enumerate(d['results']) if r['event_total']==0]
 if not indices:print('No missing event metadata');return
 write(RESULTS/'confirmatory_before_event_sidecar_fix.json',d)
 jobs=[(d['results'][i]['scene_id'],d['results'][i]['seed'],d['results'][i]['k'],d['results'][i]['policy'],d['results'][i]['ablation'],d['results'][i]['config'],False) for i in indices]
 with concurrent.futures.ProcessPoolExecutor(max_workers=3) as pool:out=list(pool.map(job,jobs))
 for i,new in zip(indices,out):
  old=d['results'][i];assert abs(new['normalized_mae']-old['normalized_mae'])<1e-12
  for key in ['event_observation_recall','event_observed','event_total','first_observation_delay_s']:old[key]=new[key]
 write(path,d);write(RESULTS/'event_sidecar_fix.json',dict(affected_rows=indices,count=len(indices),reason='first jobs evaluated before holdout event sidecar was merged; no policy, observation or model changed',verification='same frozen replay, normalized MAE identical to 1e-12; only event coverage and delay fields replaced'))
 print('REPAIRED EVENT SIDECAR',len(indices),flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
