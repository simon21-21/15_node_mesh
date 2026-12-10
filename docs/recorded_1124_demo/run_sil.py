"""C++ software-in-loop of result polling, not a raw vibration/SR or energy measurement."""
from pathlib import Path
import os,sys,json,csv,subprocess,shutil,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parent;PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
sys.path.insert(0,str(PROJECT/'docs/recorded_1124_comparison'))
import experiment_1124 as recorded
OUT=ROOT/'results';BUILD=ROOT/'build'
METHODS=['fixed_threshold','deep_online']
def write(path,obj):recorded.write_json(path,obj)
def save(path,rows):recorded.save_csv(path,rows)
def main():
 OUT.mkdir(exist_ok=True);BUILD.mkdir(exist_ok=True);inc=BUILD/'include';inc.mkdir(exist_ok=True)
 splits=json.loads((PROJECT/'docs/recorded_1124_comparison/results/actual_splits.json').read_text(encoding='utf-8'));sources=recorded.load()
 bundles={};cases={};header=['#pragma once','#include "MonitorParameters.h"','namespace Learning {']
 persistence=[[1.]*7 for _ in range(3)]
 for s in splits:
  kind=s['kind'];sensor=recorded.SPECS[kind]['sensor'];d=recorded.SPECS[kind]['dimensions']
  bundle=json.loads((PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json').read_text(encoding='utf-8'));bundles[kind]=bundle
  assert bundle['synthetic'] is False and bundle['schema']=='recorded1124_research_v1'
  records,_=recorded.clean(sources[s['recording']],kind);ref=np.array(bundle['reference'],np.float32);scale=np.array(bundle['scale'],np.float32)
  warm=8 if kind=='distance' else 64;val,_=recorded.arrays(records,ref,scale,s['validation_raw'][0],s['validation_raw'][1]+1,warm)
  ps=np.maximum(.25,np.quantile(np.abs(val[2]),.995,axis=0)/3.5);persistence[sensor][:d]=ps.tolist()
  header.append(f'static const MonitorParameters p{sensor}='+recorded.trainer.cpp_initializer(bundle)+';')
  start=s['test_context_start'];evaluate=s['test_score_start'];subset=records[start:]
  path=BUILD/f'{kind}.txt'
  with path.open('w',encoding='utf-8') as f:
   for r in subset:f.write(' '.join([str(round(r['t']*1000)),str(r['line']),*[f'{float(x):.9g}' for x in r['x']],*['0']*(7-d)])+'\n')
  cases[kind]=dict(sensor=sensor,node=bundle['node'],d=d,records=subset,evaluate=round(records[evaluate]['t']*1000),input=path,bundle=bundle)
 header+=['inline const MonitorParameters* trainedMonitor(unsigned node,unsigned sensor) {',
   'if(node==4 && sensor==0)return &p0;if(node==13 && sensor==1)return &p1;if(node==4 && sensor==2)return &p2;return nullptr;','}',
   'static const float persistenceScale[3][7]='+recorded.trainer.cpp_array(persistence)+';','}']
 # Imported C++ only, in isolated test include directory; never production headers.
 for name in ['MonitorParameters.h','LongTermPredictor.h','LearnedSampling.h']:shutil.copy2(PROJECT/'include'/name,inc/name)
 (inc/'TrainedMonitor.h').write_text('\n'.join(header),encoding='utf-8')
 # Driver uses globally qualified calibration constant.
 cpp=(ROOT/'driver.cpp').read_text(encoding='utf-8').replace('persistenceScale[','Learning::persistenceScale[')
 (BUILD/'driver.cpp').write_text(cpp,encoding='utf-8')
 command=os.environ.get('SIL_CXX')
 if not command:raise RuntimeError('Set SIL_CXX to clang++/g++ or zig executable; Zig is detected by name')
 compiler=[command]+(['c++','-target','x86_64-windows-gnu'] if Path(command).stem=='zig' else [])
 exe=BUILD/'sil.exe';compile_=subprocess.run(compiler+['-std=c++17','-O2','-UNDEBUG','-I',str(inc),str(BUILD/'driver.cpp'),'-o',str(exe)],capture_output=True,text=True,errors='replace')
 (BUILD/'compile.log').write_text(compile_.stdout+compile_.stderr,encoding='utf-8');assert compile_.returncode==0,compile_.stderr
 protocol=dict(scope='C++ SIL, actual SamplingModel for deep policy; no hardware energy or SR/bandwidth model',
  inputs='data/1124 recorded held-out segments; trained real-data seed17 weights; no retraining/test-set tuning; two-method demonstration',
  plants={'record_ceiling':'next original observation at/after due; cannot observe faster than source', 'zoh':'virtual sensor holds latest available original observation; repeated reads counted'},
  phases_ms=[0,250,500,750],service_ms=[0,50],methods=METHODS,high_score_thresholds=[.1,.2,.5],
  high_reference='policy-independent g(max|x-reference|/scale); no anomaly labels and no detector-specific high regions',
  energy='symbolic marginal read + inference + RLS costs; fixed continuous sensor power and LoRa cancel only under same fixed configuration',
  source_sha256={str(p.relative_to(PROJECT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [PROJECT/'include/LearnedSampling.h',PROJECT/'include/LongTermPredictor.h',PROJECT/'include/MonitorParameters.h']})
 protocol.update(dataset_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (PROJECT/'data/1124').glob('*.csv')},
   weights_sha256={kind:hashlib.sha256((PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json').read_bytes()).hexdigest() for kind in cases},
   virtual_inference_latency_ms=0,reporting='fixed 1s assumed; no change to network traffic',vibration_variant='6 V/D features, no reliable frequency and no internal SR control',
   driver_sha256=hashlib.sha256((ROOT/'driver.cpp').read_bytes()).hexdigest(),
   fixed_threshold=dict(high_z=3.5,low_z=2.1,source='unchanged original recorded C++ SIL protocol'),
   splits_sha256=hashlib.sha256((PROJECT/'docs/recorded_1124_comparison/results/actual_splits.json').read_bytes()).hexdigest(),
   cases={kind:dict(recording=next(s['recording'] for s in splits if s['kind']==kind),node=c['node'],dimensions=c['d'],
     evaluate_ms=c['evaluate'],end_ms=round(c['records'][-1]['t']*1000)+1000,
     reference=c['bundle']['reference'],scale=c['bundle']['scale'],
     split=next(s for s in splits if s['kind']==kind)) for kind,c in cases.items()},
   real_fault_labels='not assigned; three input channels are not three claimed fault types; one actual anomaly type per real CSV according to user',
   original_protocol_sha256=hashlib.sha256((PROJECT/'docs/sil_1124_comparison/results/protocol.json').read_bytes()).hexdigest())
 write(OUT/'protocol.json',protocol);rows=[]
 for kind,c in cases.items():
  times=np.array([round(r['t']*1000) for r in c['records']]);end=times[-1]+1000;start=c['evaluate'];duration=(end-start)/1000
  values=np.stack([r['x'] for r in c['records']]);b=np.max(np.abs((values-np.array(c['bundle']['reference']))/np.array(c['bundle']['scale'])),axis=1);scores=np.maximum(0,b-3.5)/(np.maximum(0,b-3.5)+6)
  for plant in ['record_ceiling','zoh']:
   for service in [0,50]:
    for phase in [0,250,500,750]:
     for method in METHODS:
      path=OUT/f'trace_{kind}_{plant}_s{service}_p{phase}_{method}.csv'
      result=subprocess.run([str(exe),str(c['sensor']),str(c['node']),str(c['d']),plant,method,str(phase),str(service),str(c['input']),str(path),str(start)],capture_output=True,text=True)
      assert result.returncode==0,result.stderr
      with path.open() as f:trace=list(csv.DictReader(f))
      t=np.array([int(r['t_ms']) for r in trace]);idx=np.array([int(r['source_index']) for r in trace]);unique=np.unique(idx)
      assert len(t)>0 and np.all(np.diff(t)>0)
      assert np.all(times[idx]<=t) # no policy sees future data
      if plant=='record_ceiling':assert len(unique)==len(idx) and np.array_equal(times[idx],t)
      # Every read corresponds to an original source row; ZOH may duplicate it.
      for cut in [.1,.2,.5]:
       hi=scores>=cut;dt=np.maximum(0,np.minimum(np.r_[times[1:],end],end)-np.maximum(times,start))/1000
       high_seconds=float(np.sum(dt[hi]));time_share=high_seconds/duration
       share=float(np.mean(hi[idx]));eligible=(times>=start)&hi
       captured=np.intersect1d(unique,np.where(eligible)[0]);total=int(np.sum(eligible))
       episodes=[];active=False
       for i in np.where(np.r_[True,np.diff(hi.astype(int))!=0])[0]:
        if hi[i] and times[i]<end:
         stop=next((times[j] for j in range(i+1,len(hi)) if not hi[j]),end);a=max(start,times[i])
         if stop>a:episodes.append((a,stop))
       delays=[(t[(t>=a)&(t<z)&hi[idx]][0]-a)/1000 for a,z in episodes if np.any((t>=a)&(t<z)&hi[idx])]
       inference=int(sum(int(r['encoder_calls']) for r in trace));updates=sum(int(r['updates_this_call']) for r in trace)
       rows.append(dict(kind=kind,plant=plant,service_ms=service,phase_ms=phase,method=method,high_cut=cut,duration_s=duration,
        reads=len(trace),unique_source_rows=len(unique),duplicate_fraction=1-len(unique)/len(trace),high_time_share=time_share,high_read_share=share,
        concentration=share/time_share if time_share else None,high_unique_coverage=len(captured)/total if total else None,
        high_episodes=len(episodes),seen_episodes=len(delays),median_reference_delay_s=float(np.median(delays)) if delays else None,
        inferences=inference,rls_updates=updates,mac_proxy=inference*173680,host_policy_ms=sum(int(r['host_policy_ns']) for r in trace)/1e6))
     print('completed',kind,plant,service,phase,flush=True)
 save(OUT/'metrics_runs.csv',rows);summary=[]
 for kind in cases:
  for plant in ['record_ceiling','zoh']:
   for service in [0,50]:
    for method in METHODS:
     group=[r for r in rows if (r['kind'],r['plant'],r['service_ms'],r['method'],r['high_cut'])==(kind,plant,service,method,.2)]
     summary.append(dict(kind=kind,plant=plant,service_ms=service,method=method,**{k:float(np.mean([r[k] for r in group if r[k] is not None])) if any(r[k] is not None for r in group) else None for k in group[0] if k not in ['kind','plant','service_ms','method','phase_ms']}))
 save(OUT/'summary.csv',summary)
 energy=[]
 for r in summary:
  if r['method']=='deep_online':
   for reference in ['fixed_threshold']:
    base=next(a for a in summary if (a['kind'],a['plant'],a['service_ms'],a['method'])==(r['kind'],r['plant'],r['service_ms'],reference))
    saved=base['reads']-r['reads'];ratio=saved/r['inferences'] if r['inferences'] else None
    energy.append(dict(kind=r['kind'],plant=r['plant'],service_ms=r['service_ms'],reference=reference,saved_reads=saved,
      max_inference_energy_over_read_energy_optimistic=ratio,rls_cost_ignored=True))
 save(OUT/'energy_break_even.csv',energy)
 write(ROOT/'validation.json',dict(status='passed',cpp_executions=96,metric_rows=len(rows),checks=['all virtual reads are causal','record_ceiling never duplicates a source row','same frozen references and same source plant per policy','source headers copied byte-for-byte into isolated test build; production not modified'],
  compiler_command=compiler,limits='single sensor at a time; service delay parameter only, no shared RS485 arbitration, physical SR, inference deadline or actual energy model',
  fixed_reference_assertions=True))
 write(OUT/'energy_parameters.template.json',dict(read_energy_uJ=None,inference_energy_uJ=None,rls_update_energy_uJ=None,base_power_mW=None,tx_energy_uJ=None,report_period_s=1,
  formula='E_uJ = reads*read_energy_uJ + inferences*inference_energy_uJ + rls_updates*rls_update_energy_uJ + duration_s*base_power_mW*1000 + transmissions*tx_energy_uJ',note='measure hardware; null is unknown, never interpreted as zero'))
 print('COMPLETE',len(rows),'metric rows',flush=True)
if __name__=='__main__':main()
