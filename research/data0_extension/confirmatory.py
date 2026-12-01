"""Freeze refinement, generate untouched trajectories, run final independent confirmation."""
from common import *
import hashlib,subprocess,sys
from run_suite import execute

def main():
 freeze=RESULTS/'confirmatory_protocol.json'
 if not freeze.exists():
  files=[ROOT/'research/data0_extension/replay.py']+[RESULTS/f'model_{s}.npz' for s in [11,23,37]]+[RESULTS/f'fusion_weight_{s}.json' for s in [11,23,37]]
  write(freeze,dict(stage='frozen before generating new holdout observations',new_seeds=[900001+i*7919 for i in range(10)],new_scene_ids=list(range(36,46)),prior_test_role='development evaluation after diagnosis; all outcomes retained',hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},comparison='same budget and latent physical responses; weights and algorithm settings are frozen; no selection using final holdout'))
 for file,sha in read(freeze)['hashes'].items():assert hashlib.sha256((ROOT/file).read_bytes()).hexdigest()==sha
 manifest=DATA/'confirmatory/manifest.json'
 if not manifest.exists():subprocess.run([sys.executable,str(ROOT/'research/data0_extension/generate.py'),'--confirmatory'],check=True)
 extra=read(manifest)['scenes'];combined=read(DATA/'manifest.json');combined['scenes']=[r for r in combined['scenes'] if r['scene_id']<36]
 for row in extra:combined['scenes'].append(dict(row,file='confirmatory/'+row['file']))
 combined.update(additional_scenes=46,total_scene_minutes=46*5760,potential_node_minutes=46*5760*15,additional_valid_scalar_values=sum(r['valid_values'] for r in combined['scenes']),split_roles=dict(train=20,validation=6,development_test=10,confirmatory_test=10))
 write(DATA/'manifest.json',combined)
 events=[r for r in read(DATA/'events.json') if r['scene_id']<36]+read(DATA/'confirmatory/events.json')
 write(DATA/'events.json',events)
 jobs=[]
 for row in extra:
  sid=row['scene_id']
  for seed in [11,23,37]:
   cfg=dict(fusion_weight=read(RESULTS/f'fusion_weight_{seed}.json')['weight'],trace_prefix='confirmatory_trace')
   for policy in ['RoundRobin','Random','Information','Full']:jobs.append((sid,seed,6,policy,'none',cfg,sid==36 and seed==11))
   for ab in ['no_quality','frozen_knowledge','single_scale','no_graph','no_codec','no_fusion','no_active_no_fusion']:jobs.append((sid,seed,6,'Full',ab,cfg,sid==36 and seed==11))
   jobs.append((sid,seed,12,'Full','none',cfg,False))
  for k in [3,9]:
   for pol in ['RoundRobin','Random','Full']:jobs.append((sid,11,k,pol,'none',dict(fusion_weight=read(RESULTS/'fusion_weight_11.json')['weight'],trace_prefix='confirmatory_trace'),False))
 # Child processes re-import common after manifest update.
 execute(jobs,RESULTS/'confirmatory_results.json')

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
