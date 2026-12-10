"""Post-hoc parameter sensitivity on actual recorded inputs; no forced test winner."""
from pathlib import Path
import csv,hashlib,itertools,json,os,shutil,subprocess,sys
import numpy as np
ROOT=Path(__file__).resolve().parent;PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
BASE=PROJECT/'docs/recorded_1124_demo';OUT=ROOT/'results_threshold';BUILD=ROOT/'build_threshold'
sys.path.insert(0,str(PROJECT/'docs/recorded_1124_comparison'))
import experiment_1124 as recorded
THRESHOLDS=[3.5,4.,4.5]
VARIANTS={'fixed_z3p5':3.5,'fixed_z4':4.,'fixed_z4p5':4.5,'deep_online':None}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def save(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def main():
    OUT.mkdir(exist_ok=True);BUILD.mkdir(exist_ok=True);inc=BUILD/'include';inc.mkdir(exist_ok=True)
    base=json.loads((BASE/'results/protocol.json').read_text(encoding='utf-8'))
    for p,d in base['source_sha256'].items():assert sha(PROJECT/p)==d
    for p,d in base['dataset_sha256'].items():assert sha(PROJECT/'data/1124'/p)==d
    for kind,d in base['weights_sha256'].items():assert sha(PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json')==d
    sources=recorded.load();cases={};header=['#pragma once','#include "MonitorParameters.h"','namespace Learning {']
    for kind,meta in base['cases'].items():
        bundle=json.loads((PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json').read_text(encoding='utf-8'));assert bundle['synthetic'] is False
        sensor=recorded.SPECS[kind]['sensor'];d=meta['dimensions'];records,_=recorded.clean(sources[meta['recording']],kind)
        subset=records[meta['split']['test_context_start']:];path=BUILD/f'{kind}.txt'
        with path.open('w',encoding='utf-8') as f:
            for r in subset:f.write(' '.join([str(round(r['t']*1000)),str(r['line']),*[f'{float(v):.9g}' for v in r['x']],*['0']*(7-d)])+'\n')
        header.append(f'static const MonitorParameters p{sensor}='+recorded.trainer.cpp_initializer(bundle)+';')
        cases[kind]=dict(meta=meta,bundle=bundle,sensor=sensor,records=subset,path=path)
    header+=['inline const MonitorParameters* trainedMonitor(unsigned node,unsigned sensor) { if(node==4 && sensor==0)return &p0;if(node==13 && sensor==1)return &p1;if(node==4 && sensor==2)return &p2;return nullptr;}','static const float persistenceScale[3][7]={{1,1,1,1,1,1,1},{1,1,1,1,1,1,1},{1,1,1,1,1,1,1}};','}']
    for name in ['MonitorParameters.h','LongTermPredictor.h','LearnedSampling.h']:shutil.copy2(PROJECT/'include'/name,inc/name)
    (inc/'TrainedMonitor.h').write_text('\n'.join(header),encoding='utf-8')
    (BUILD/'driver.cpp').write_text((ROOT/'driver_threshold.cpp').read_text(encoding='utf-8').replace('persistenceScale[','Learning::persistenceScale['),encoding='utf-8')
    compiler=os.environ.get('SIL_CXX');assert compiler,'Set SIL_CXX to the host C++17 compiler'
    command=[compiler]+(['c++','-target','x86_64-windows-gnu'] if Path(compiler).stem=='zig' else [])
    executable=BUILD/'threshold.exe';compiled=subprocess.run(command+['-std=c++17','-O2','-UNDEBUG','-I',str(inc),str(BUILD/'driver.cpp'),'-o',str(executable)],capture_output=True,text=True,errors='replace')
    (BUILD/'compile.log').write_text(compiled.stdout+compiled.stderr,encoding='utf-8');assert compiled.returncode==0,compiled.stderr
    protocol=dict(purpose='post-hoc fixed-threshold parameter sensitivity for teaching; no independent performance validation or forced neural superiority',
        fixed_high_z=THRESHOLDS,fixed_low_rule='0.6 * high; original 3.5 / 2.1 retained',deep_model='unchanged actual recorded-data seed17 model with guarded RLS',
        base_protocol_sha256=sha(BASE/'results/protocol.json'),driver_sha256=sha(ROOT/'driver_threshold.cpp'),
        score_regions='unchanged shared g(B)>=0.1/0.2/0.5; no new fault labels',variants=VARIANTS,
        inputs='same recorded segments, split, unique normal reference, time offsets and service times as original recorded SIL',
        thresholds_declared_before_this_run=True,selection_context='values added after seeing earlier real-recording results; sensitivity demonstration only',
        dataset_sha256=base['dataset_sha256'],weights_sha256=base['weights_sha256'],source_sha256=base['source_sha256'])
    write(OUT/'protocol.json',protocol)
    allrows=[];payload_additions={};trace_count=0
    for kind,c in cases.items():
        meta=c['meta'];start=meta['evaluate_ms'];end=meta['end_ms'];times=np.array([round(r['t']*1000) for r in c['records']]);values=np.stack([r['x'] for r in c['records']])
        b=np.max(np.abs((values-np.array(meta['reference']))/np.array(meta['scale'])),axis=1);score=np.maximum(0,b-3.5)/(np.maximum(0,b-3.5)+6)
        additions={str(v).rstrip('0').rstrip('.') if v%1 else str(int(v)):{} for v in THRESHOLDS if v!=3.5}
        for plant,service,phase,variant in itertools.product(['record_ceiling','zoh'],[0,50],[0,250,500,750],VARIANTS):
            high=VARIANTS[variant];method='deep_online' if high is None else 'fixed_threshold';path=OUT/f'trace_{kind}_{plant}_s{service}_p{phase}_{variant}.csv'
            result=subprocess.run([str(executable),str(c['sensor']),str(meta['node']),str(meta['dimensions']),plant,method,str(phase),str(service),str(c['path']),str(path),str(start),str(high or 3.5)],capture_output=True,text=True)
            assert result.returncode==0,result.stderr;trace=read(path);trace_count+=1
            t=np.array([int(r['t_ms']) for r in trace]);idx=np.array([int(r['source_index']) for r in trace]);unique=np.unique(idx)
            assert np.all(np.diff(t)>0) and np.all(times[idx]<=t)
            if plant=='record_ceiling':assert len(unique)==len(idx) and np.array_equal(times[idx],t)
            if high in [4.,4.5]:
                key=str(int(high)) if high%1==0 else str(high)
                additions[key][f'{plant}:{service}:{phase}']=[[(int(r['t_ms'])-start)/1000,int(r['source_index']),float(r['baseline_z']),float(r['risk']),float(r['demand']),int(r['interval_ms']),int(r['updates_this_call']),int(r['encoder_calls'])] for r in trace]
            for cut in [.1,.2,.5]:
                hi=score>=cut;dt=np.maximum(0,np.minimum(np.r_[times[1:],end],end)-np.maximum(times,start));share=float(np.mean(hi[idx]));time_share=float(np.sum(dt[hi])/(end-start));eligible=np.where((times>=start)&hi)[0]
                allrows.append(dict(kind=kind,plant=plant,service_ms=service,phase_ms=phase,variant=variant,high_z=high,low_z=high*.6 if high else None,high_cut=cut,duration_s=(end-start)/1000,
                    reads=len(trace),unique_source_rows=len(unique),duplicate_fraction=1-len(unique)/len(trace),high_time_share=time_share,high_read_share=share,
                    concentration=share/time_share if time_share else None,high_unique_coverage=len(np.intersect1d(unique,eligible))/len(eligible) if len(eligible) else None,
                    inferences=sum(int(r['encoder_calls']) for r in trace),rls_updates=sum(int(r['updates_this_call']) for r in trace)))
        payload_additions[kind]=additions;print('completed threshold cases',kind,flush=True)
    save(OUT/'metrics_runs.csv',allrows);summary=[]
    for kind,plant,service,variant in itertools.product(cases,['record_ceiling','zoh'],[0,50],VARIANTS):
        group=[r for r in allrows if (r['kind'],r['plant'],r['service_ms'],r['variant'],r['high_cut'])==(kind,plant,service,variant,.2)]
        row=dict(kind=kind,plant=plant,service_ms=service,variant=variant,high_z=VARIANTS[variant],low_z=VARIANTS[variant]*.6 if VARIANTS[variant] else None)
        for key in ['duration_s','reads','unique_source_rows','duplicate_fraction','high_time_share','high_read_share','concentration','high_unique_coverage','inferences','rls_updates']:row[key]=float(np.mean([r[key] for r in group]))
        summary.append(row)
    save(OUT/'summary.csv',summary)
    write(OUT/'payload_additions.json',dict(base_protocol_sha256=protocol['base_protocol_sha256'],thresholds=THRESHOLDS,cases=payload_additions))
    print('COMPLETE',trace_count,'C++ runs;',len(allrows),'metric rows;',len(summary),'summary rows')
if __name__=='__main__':main()
