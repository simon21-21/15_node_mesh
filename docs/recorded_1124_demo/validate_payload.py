"""Verify offline player data derives from all actual C++ traces, not a synthetic source."""
from pathlib import Path
import csv,hashlib,json,math,re
ROOT=Path(__file__).resolve().parent
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def main():
    data=json.loads((ROOT/'results/demo_payload.json').read_text(encoding='utf-8'))
    protocol=json.loads((ROOT/'results/protocol.json').read_text(encoding='utf-8'))
    html=(ROOT/'demo.html').read_text(encoding='utf-8')
    embedded=json.loads(re.search(r'<script id="payload" type="application/json">([\s\S]*?)</script>',html).group(1))
    assert data==embedded and '__PAYLOAD__' not in html
    assert not re.search(r'<script[^>]+src\s*=|<link[^>]+href\s*=|\bfetch\s*\(',html,re.I)
    count=0
    for kind,c in data['cases'].items():
        meta=protocol['cases'][kind]
        input_path=ROOT/f'build/{kind}.txt'
        if not input_path.exists():input_path=ROOT/f'build_threshold/{kind}.txt'
        inputs=[line.split() for line in input_path.read_text().splitlines()]
        assert len(inputs)==len(c['source']) and c['reference']==meta['reference'] and c['scale']==meta['scale']
        for raw,source in zip(inputs,c['source']):
            assert (int(raw[0])-meta['evaluate_ms'])/1000==source[0] and int(raw[1])==source[1]
            assert [float(v) for v in raw[2:2+meta['dimensions']]]==source[2]
        for key,runs in c['runs'].items():
            plant,service,phase=key.split(':')
            for method,rows in runs.items():
                trace=read(ROOT/f'results/trace_{kind}_{plant}_s{service}_p{phase}_{method}.csv')
                expected=[[(int(r['t_ms'])-meta['evaluate_ms'])/1000,int(r['source_index']),float(r['baseline_z']),float(r['risk']),float(r['demand']),int(r['interval_ms']),int(r['updates_this_call']),int(r['encoder_calls'])] for r in trace]
                assert rows==expected;count+=1
    assert count==96
    extra_count=0
    for kind,c in data['cases'].items():
        for high,runs in c.get('thresholdRuns',{}).items():
            variant='fixed_z4' if high=='4' else 'fixed_z4p5'
            for key,rows in runs.items():
                plant,service,phase=key.split(':');trace=read(ROOT/f'results_threshold/trace_{kind}_{plant}_s{service}_p{phase}_{variant}.csv')
                meta=protocol['cases'][kind]
                expected=[[(int(r['t_ms'])-meta['evaluate_ms'])/1000,int(r['source_index']),float(r['baseline_z']),float(r['risk']),float(r['demand']),int(r['interval_ms']),int(r['updates_this_call']),int(r['encoder_calls'])] for r in trace]
                assert rows==expected;extra_count+=1
    if data.get('thresholds'):assert extra_count==96 and data['defaultThreshold']==4.5
    report=json.loads((ROOT/'player_validation.json').read_text(encoding='utf-8'))
    app=re.search(r'<script id="app">([\s\S]*?)</script>',html).group(1)
    assert hashlib.sha256(app.encode()).hexdigest()==report['app_sha256']
    assert hashlib.sha256((ROOT/'demo.html').read_bytes()).hexdigest()==report['html_sha256']
    report['payload_checks']=[f'embedded JSON exactly matches {count+extra_count} unique C++ traces','source inputs and frozen references match C++ input files','checked JavaScript and HTML hashes match delivered player','offline page has no external scripts/styles or fetch calls']
    (ROOT/'player_validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('PASS: offline payload matches',count+extra_count,'C++ tracks and checked JavaScript/HTML')
if __name__=='__main__':main()
