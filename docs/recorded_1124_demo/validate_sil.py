"""Validate controller SIL artifacts; energy unit fixtures are not measurements."""
from pathlib import Path
import bisect, csv, hashlib, itertools, json, math, os, subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parent
PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
OUT=ROOT/'results'
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def close(a,b):assert math.isclose(float(a),float(b),rel_tol=1e-8,abs_tol=1e-8),(a,b)
def main():
    protocol=json.loads((OUT/'protocol.json').read_text(encoding='utf-8'))
    for name,digest in protocol['source_sha256'].items():
        source=PROJECT/name
        assert sha(source)==digest
        assert sha(ROOT/'build/include'/source.name)==digest
    for name,digest in protocol['dataset_sha256'].items():assert sha(PROJECT/'data/1124'/name)==digest
    for kind,digest in protocol['weights_sha256'].items():assert sha(PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json')==digest
    assert sha(ROOT/'driver.cpp')==protocol['driver_sha256']
    assert '-UNDEBUG' in (ROOT/'run_sil.py').read_text(encoding='utf-8')
    assert 'assert(model.reference(j)==p->reference[j])' in (ROOT/'driver.cpp').read_text(encoding='utf-8')
    metrics=read(OUT/'metrics_runs.csv');summary=read(OUT/'summary.csv')
    assert len(metrics)==288 and len(summary)==24 and len(list(OUT.glob('trace_*.csv')))==96
    splits=json.loads((PROJECT/'docs/recorded_1124_comparison/results/actual_splits.json').read_text(encoding='utf-8'))
    total=0
    for kind,plant,service,phase,method in itertools.product(protocol['weights_sha256'],protocol['plants'],protocol['service_ms'],protocol['phases_ms'],protocol['methods']):
        source=[line.split() for line in (ROOT/f'build/{kind}.txt').read_text().splitlines()]
        times=[int(r[0]) for r in source]
        bundle=json.loads((PROJECT/f'docs/recorded_1124_comparison/models/{kind}_deep_seed17.json').read_text(encoding='utf-8'))
        dim=len(bundle['reference'])
        z=[max(abs((float(row[j+2])-bundle['reference'][j])/bundle['scale'][j]) for j in range(dim)) for row in source]
        scores=[max(0,b-3.5)/(max(0,b-3.5)+6) for b in z]
        split=next(s for s in splits if s['kind']==kind)
        start=times[split['test_score_start']-split['test_context_start']];end=times[-1]+1000
        trace=read(OUT/f'trace_{kind}_{plant}_s{service}_p{phase}_{method}.csv')
        visited=[int(r['source_index']) for r in trace];t=[int(r['t_ms']) for r in trace]
        low,high={'tilt':(50,3000),'vibration6':(250,1000),'distance':(100,3000)}[kind]
        for n,r in enumerate(trace):
            i=visited[n];now=t[n];assert start<=now<end and times[i]<=now
            assert int(r['csv_line'])==int(source[i][1])
            assert low<=int(r['interval_ms'])<=high
            assert int(r['encoder_calls'])==(1 if method=='deep_online' else 0)
            if plant=='zoh':assert i==bisect.bisect_right(times,now)-1
            else:assert now==times[i]
            if n:
                due=t[n-1]+int(trace[n-1]['interval_ms'])+service
                assert now==(due if plant=='zoh' else times[bisect.bisect_left(times,due)])
                assert int(r['updates'])-int(trace[n-1]['updates'])==int(r['updates_this_call'])
        if plant=='record_ceiling':assert len(visited)==len(set(visited))
        for cut in protocol['high_score_thresholds']:
            m=next(r for r in metrics if (r['kind'],r['plant'],int(r['service_ms']),int(r['phase_ms']),r['method'],float(r['high_cut']))==(kind,plant,service,phase,method,cut))
            hi=[s>=cut for s in scores];eligible={i for i in range(len(times)) if times[i]>=start and hi[i]}
            close(m['reads'],len(trace));close(m['unique_source_rows'],len(set(visited)))
            close(m['duration_s'],(end-start)/1000)
            close(m['duplicate_fraction'],1-len(set(visited))/len(trace))
            close(m['high_read_share'],sum(hi[i] for i in visited)/len(trace))
            if eligible:close(m['high_unique_coverage'],len(set(visited)&eligible)/len(eligible))
            high_ms=sum(max(0,min(times[i+1] if i+1<len(times) else end,end)-max(times[i],start)) for i in range(len(times)) if hi[i])
            close(m['high_time_share'],high_ms/(end-start))
            close(m['inferences'],sum(int(r['encoder_calls']) for r in trace))
            close(m['rls_updates'],sum(int(r['updates_this_call']) for r in trace))
        total+=len(trace)
    for row in summary:
        group=[m for m in metrics if all(m[k]==row[k] for k in ['kind','plant','service_ms','method']) and float(m['high_cut'])==.2]
        assert len(group)==4
        for key in row:
            if key in ['kind','plant','service_ms','method']:continue
            values=[float(m[key]) for m in group if m[key]!='']
            if values:close(row[key],sum(values)/len(values))
    with tempfile.TemporaryDirectory(prefix='sil_energy_unit_') as temp:
        temp=Path(temp)
        rejected=subprocess.run([sys.executable,str(ROOT/'estimate_energy.py'),'--parameters',str(OUT/'energy_parameters.template.json'),'--output',str(temp/'unknown.csv')],capture_output=True,text=True)
        assert rejected.returncode!=0 and 'Need measured non-negative parameter' in rejected.stderr and not (temp/'unknown.csv').exists()
        # Arbitrary numbers for formula unit verification ONLY; not published as energy evidence.
        params={'read_energy_uJ':2,'inference_energy_uJ':3,'rls_update_energy_uJ':5,'base_power_mW':7,'tx_energy_uJ':11,'report_period_s':2}
        (temp/'unit.json').write_text(json.dumps(params),encoding='utf-8')
        subprocess.run([sys.executable,str(ROOT/'estimate_energy.py'),'--parameters',str(temp/'unit.json'),'--output',str(temp/'unit.csv')],check=True,capture_output=True)
        for r in read(temp/'unit.csv'):
            n=math.ceil(float(r['duration_s'])/2)
            close(r['estimated_energy_uJ'],float(r['reads'])*2+float(r['inferences'])*3+float(r['rls_updates'])*5+float(r['duration_s'])*7000+n*11)
    for p in ROOT.glob('*.py'):compile(p.read_text(encoding='utf-8'),str(p),'exec')
    result=json.loads((ROOT/'validation.json').read_text(encoding='utf-8'))
    assert sha(PROJECT/'docs/recorded_1124_comparison/results/actual_splits.json')==protocol['splits_sha256']
    historical=read(PROJECT/'docs/sil_1124_comparison/results/metrics_runs.csv')
    identity=['kind','plant','service_ms','phase_ms','method','high_cut']
    lookup={tuple(r[k] for k in identity):r for r in historical}
    for row in metrics:
        previous=lookup[tuple(row[k] for k in identity)]
        for key,value in row.items():
            if key in identity or key=='host_policy_ms':continue
            if value=='':assert previous[key]==''
            else:close(value,previous[key])
    result.update(status='passed',verified_trace_files=96,verified_scored_reads=total,summary_rows=24,
        artifact_checks=['source, dataset, weights and driver SHA256 match protocol','all scored reads causal and latest/next eligible source','all scored schedules respect returned interval and service time','high-score shares and source coverage recomputed from inputs','inference and RLS counts match traces','four-phase summary means recomputed','unknown energy parameters rejected; energy formula unit test passed','Python sources compile'])
    (ROOT/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    result['artifact_checks'].append('all deterministic metrics match original recorded SIL for the same two policies; host timing excluded')
    (ROOT/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('PASS: 96 traces,',total,'scored reads, 288 metrics, 24 summaries; identical deterministic original-SIL metrics')
if __name__=='__main__':main()
