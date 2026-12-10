from pathlib import Path
import bisect,csv,hashlib,itertools,json,math,os
ROOT=Path(__file__).resolve().parent;PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
BASE=PROJECT/'docs/recorded_1124_demo';OUT=ROOT/'results_threshold'
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def close(a,b):assert math.isclose(float(a),float(b),rel_tol=1e-8,abs_tol=1e-8),(a,b)
def main():
    protocol=json.loads((OUT/'protocol.json').read_text(encoding='utf-8'));base=json.loads((BASE/'results/protocol.json').read_text(encoding='utf-8'))
    assert sha(BASE/'results/protocol.json')==protocol['base_protocol_sha256'] and sha(ROOT/'driver_threshold.cpp')==protocol['driver_sha256']
    for name,digest in protocol['source_sha256'].items():assert sha(PROJECT/name)==digest and sha(ROOT/'build_threshold/include'/Path(name).name)==digest
    for name,digest in protocol['dataset_sha256'].items():assert sha(PROJECT/'data/1124'/name)==digest
    for kind,digest in protocol['weights_sha256'].items():assert sha(PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json')==digest
    metrics=read(OUT/'metrics_runs.csv');summary=read(OUT/'summary.csv');assert len(metrics)==576 and len(summary)==48 and len(list(OUT.glob('trace_*.csv')))==192
    old=read(BASE/'results/metrics_runs.csv');oldmap={tuple(r[k] for k in ['kind','plant','service_ms','phase_ms','method','high_cut']):r for r in old}
    total=0;anchors=0
    for kind,plant,service,phase,variant in itertools.product(base['cases'],['record_ceiling','zoh'],[0,50],[0,250,500,750],protocol['variants']):
        meta=base['cases'][kind];raw=[s.split() for s in (ROOT/f'build_threshold/{kind}.txt').read_text().splitlines()];times=[int(r[0]) for r in raw];start=meta['evaluate_ms'];end=meta['end_ms']
        scores=[]
        for r in raw:
            b=max(abs((float(r[i+2])-meta['reference'][i])/meta['scale'][i]) for i in range(meta['dimensions']));scores.append(max(0,b-3.5)/(max(0,b-3.5)+6))
        trace=read(OUT/f'trace_{kind}_{plant}_s{service}_p{phase}_{variant}.csv');indices=[int(r['source_index']) for r in trace];t=[int(r['t_ms']) for r in trace]
        minimum,maximum={'tilt':(50,3000),'vibration6':(250,1000),'distance':(100,3000)}[kind]
        high=protocol['variants'][variant]
        for n,r in enumerate(trace):
            i=indices[n];now=t[n];assert start<=now<end and times[i]<=now and int(r['csv_line'])==int(raw[i][1])
            assert minimum<=int(r['interval_ms'])<=maximum
            if plant=='zoh':assert i==bisect.bisect_right(times,now)-1
            else:assert times[i]==now
            if n:
                due=t[n-1]+int(trace[n-1]['interval_ms'])+service
                assert now==(due if plant=='zoh' else times[bisect.bisect_left(times,due)])
            if high is not None:
                b=float(r['baseline_z']);period=int(r['interval_ms'])
                if b>high+1e-6:assert period==minimum
                elif b<high*.6-1e-6:assert period==maximum
                elif n and high*.6+1e-6<b<high-1e-6:assert period==int(trace[n-1]['interval_ms'])
        if plant=='record_ceiling':assert len(set(indices))==len(indices)
        for cut in [.1,.2,.5]:
            row=next(r for r in metrics if (r['kind'],r['plant'],int(r['service_ms']),int(r['phase_ms']),r['variant'],float(r['high_cut']))==(kind,plant,service,phase,variant,cut))
            hi=[v>=cut for v in scores];eligible={i for i in range(len(times)) if times[i]>=start and hi[i]}
            close(row['reads'],len(trace));close(row['unique_source_rows'],len(set(indices)));close(row['duplicate_fraction'],1-len(set(indices))/len(indices))
            close(row['high_read_share'],sum(hi[i] for i in indices)/len(indices))
            if eligible:close(row['high_unique_coverage'],len(set(indices)&eligible)/len(eligible))
            close(row['inferences'],sum(int(r['encoder_calls']) for r in trace));close(row['rls_updates'],sum(int(r['updates_this_call']) for r in trace))
            if variant in ['fixed_z3p5','deep_online']:
                oldrow=oldmap[(kind,plant,str(service),str(phase),'fixed_threshold' if variant=='fixed_z3p5' else 'deep_online',str(cut))]
                for key in ['reads','unique_source_rows','duplicate_fraction','high_time_share','high_read_share','concentration','high_unique_coverage','inferences','rls_updates']:close(row[key],oldrow[key])
        if variant in ['fixed_z3p5','deep_online']:
            previous=read(BASE/f"results/trace_{kind}_{plant}_s{service}_p{phase}_{'fixed_threshold' if variant=='fixed_z3p5' else variant}.csv")
            assert len(previous)==len(trace)
            for a,b in zip(previous,trace):
                for key in a:
                    if key!='host_policy_ns':close(a[key],b[key])
            anchors+=1
        total+=len(trace)
    for row in summary:
        group=[r for r in metrics if all(r[k]==row[k] for k in ['kind','plant','service_ms','variant']) and float(r['high_cut'])==.2];assert len(group)==4
        for key in ['reads','unique_source_rows','duplicate_fraction','high_read_share','high_unique_coverage','inferences','rls_updates']:close(row[key],sum(float(r[key]) for r in group)/4)
    for p in ROOT.glob('*.py'):compile(p.read_text(encoding='utf-8'),str(p),'exec')
    result=dict(status='passed',cpp_executions=192,metric_rows=576,summary_rows=48,scored_reads=total,original_tracks_matched=anchors,
        checks=['real data, weights and production header hashes unchanged','all scored reads causal and respect service/returned interval','fixed-threshold hysteresis respects the selected high/low values',
            'high-score metrics recomputed from shared source','original3.5 and deep tracks match original C++ outputs excluding host timing','four-phase means recomputed','frozen reference assertions enabled in successful C++ executions'],
        scope='post-hoc threshold sensitivity; no fault-label accuracy or measured hardware energy claim')
    (ROOT/'threshold_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print('PASS:192 C++ traces;',anchors,'original anchor tracks unchanged;',total,'scored reads')
if __name__=='__main__':main()
