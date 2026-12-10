"""Explicitly synthetic teaching demo. Does not relabel any real recording."""
from pathlib import Path
import csv, hashlib, importlib.util, json, os, sys
import numpy as np
ROOT=Path(__file__).resolve().parent
PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
OUT=ROOT/'results_v2'
spec=importlib.util.spec_from_file_location('synthetic_benchmark',PROJECT/'docs/deep_model_comparison/run_comparison.py')
bench=importlib.util.module_from_spec(spec);spec.loader.exec_module(bench)
METHODS={'fixed_threshold':'固定阈值','deep':'深度学习'}
SEEDS=[201,202,203,204,205]
def write(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def save(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    OUT.mkdir(exist_ok=True,parents=True)
    model_path=PROJECT/'docs/deep_model_comparison/results/synthetic_s1_deep.json'
    bundle=json.loads(model_path.read_text(encoding='utf-8'))
    assert bundle['synthetic'] and not bundle['deployment_approved'] and bundle['sensor']==1
    ref=np.array(bundle['reference']);scale=np.array(bundle['scale'])
    bundles={'deep':bundle,'persistence_scale':[1.]}
    configs={}
    selection_path=PROJECT/'docs/deep_model_comparison/results/selected_configs.json'
    selection=json.loads(selection_path.read_text(encoding='utf-8'))
    # Reuse the earlier independent synthetic validation selection; no new test-result tuning.
    for schedule in ['common','adaptive']:
        configs[schedule]={name:selection[f'1:{schedule}:{key}']['config'] for name,key in [('fixed_threshold','fixed_hysteresis'),('deep','deep_frozen')]}
    protocol=dict(purpose='SYNTHETIC TEACHING DEMO ONLY, NOT REAL RECORDING ANNOTATION OR PERFORMANCE EVIDENCE',
        synthetic=True,sensor='simulated distance measurement results, millimetres',model='existing synthetic distance TCN; no retraining or deployment',
        training_seeds=[11,12],normal_model_validation_seed=21,independent_synthetic_threshold_validation_seeds=[31,32],test_seeds=SEEDS,
        labels='known scripted injection intervals from existing generator; created before predictions; do not depend on any detector output',
        scenarios=['level','temporal'],all_scenarios_and_all_seeds_reported=True,configs=configs,
        parameter_selection='existing independent synthetic validation mean F1 across both suites; not selected to force a test winner',
        schedules={'common':'all methods read each 1s','adaptive':'each method chooses 0.1-3s virtual result-read period'},
        limits=['Artificial anomaly intervals are not physical fault truth.','Timing/energy of hardware, internal SR and LoRa are not modeled.',
            'Scenario families were designed previously and have known results; new seeds are illustrative, not independent external validation.',
            'Real recordings have one physical anomaly type per file according to the user; synthetic scenarios do not annotate those files.'],
        immutable_reference=bundle['reference'],immutable_scale=bundle['scale'],
        source_sha256={str(p.relative_to(PROJECT)):sha(p) for p in [model_path,selection_path,PROJECT/'docs/deep_model_comparison/run_comparison.py',PROJECT/'tools/deep_monitor.py']})
    write(OUT/'protocol.json',protocol)
    # Freeze complete generated data and injection labels BEFORE running test predictions.
    datasets={};events=[];identities=[]
    for suite in bench.SUITES:
        for seed in SEEDS:
            data=bench.signal(1,seed,suite);datasets[suite,seed]=data
            t,x,y,ev=data
            for e in ev:events.append(dict(scenario=suite,seed=seed,label_source='scripted_injection',synthetic=True,**e))
            rows=[dict(t_s=float(a),distance_mm=float(b[0]),injected_anomaly=int(c),synthetic_teaching_only=1,label_source='scripted_injection') for a,b,c in zip(t,x,y)]
            path=OUT/f'condition_{suite}_s{seed}.csv';save(path,rows);identities.append(dict(file=path.name,sha256=sha(path)))
    write(OUT/'injected_events.json',events);write(OUT/'frozen_labels_manifest.json',identities)
    metrics=[]
    mapping={'fixed_threshold':'fixed_hysteresis','deep':'deep_frozen'}
    for schedule in ['common','adaptive']:
        for suite in bench.SUITES:
            for seed in SEEDS:
                data=datasets[suite,seed]
                for method in METHODS:
                    trace=bench.replay(1,data,bundles,mapping[method],configs[schedule][method],schedule)
                    m=bench.metrics(data,trace)
                    metrics.append(dict(scenario=suite,schedule=schedule,seed=seed,method=method,synthetic=True,
                        **{k:v for k,v in m.items() if k!='event_details'}))
                    save(OUT/f'trace_{suite}_{schedule}_s{seed}_{method}.csv',trace)
                print('completed',schedule,suite,seed,flush=True)
    summary=[]
    for schedule in ['common','adaptive']:
        for suite in bench.SUITES:
            for method in METHODS:
                group=[r for r in metrics if (r['scenario'],r['schedule'],r['method'])==(suite,schedule,method)]
                summary.append(dict(scenario=suite,schedule=schedule,method=method,**bench.average(group),
                    f1_min=min(r['f1'] for r in group),f1_max=max(r['f1'] for r in group)))
    save(OUT/'metrics_runs.csv',metrics);save(OUT/'summary.csv',summary)
    for item in identities:assert sha(OUT/item['file'])==item['sha256']
    for p,digest in protocol['source_sha256'].items():assert sha(PROJECT/p)==digest
    print('COMPLETE',len(metrics),'runs; labels frozen before testing, unchanged')
if __name__=='__main__':main()
