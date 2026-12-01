"""Stream Dataset0 into nonoverlapping 60 s features with explicit future-day splits.
No global normalization is fitted. target_* columns must be excluded from model inputs.
"""
from pathlib import Path
import csv,gzip,json,math
ROOT=Path(__file__).resolve().parents[1]/'data/Dataset0'

def main():
    manifest=json.loads((ROOT/'summary.json').read_text(encoding='utf-8')); fixed=set(manifest['fixed_ids'])
    header=['window_id','start_s','end_s','node_id','split','records','valid_records','valid_fraction','velocity_mean_mm_s','velocity_max_mm_s','velocity_sd_mm_s','aux_mean','aux_corrected_mean','aux_unit','mean_interval_s','target_max_state','target_source']
    bucket={};current=0;windows=0
    def split(t):return 'train' if t<172500 else 'validation' if 172800<=t<258900 else 'test' if t>=259200 else 'purged'
    with gzip.open(ROOT/'observations.csv.gz','rt',encoding='utf-8') as rf,gzip.open(ROOT/'ground_truth.csv.gz','rt',encoding='utf-8') as tf,gzip.open(ROOT/'estimates.csv.gz','rt',encoding='utf-8') as ef,gzip.open(ROOT/'features_60s.csv.gz','wt',encoding='utf-8',newline='',compresslevel=1) as of:
        w=csv.writer(of);w.writerow(header);est=iter(csv.DictReader(ef));e=next(est,None)
        def flush():
            nonlocal windows
            for i,a in sorted(bucket.items()):
                n=a['n'];cnt=a['count'];v=a['v']/max(.001,a['weight']);sd=math.sqrt(max(0,a['v2']/max(.001,a['weight'])-v*v));unit='deg' if i in (4,5) else 'mm' if i in (1,2,3,13,14) else 'unavailable';start=current*60
                w.writerow([f'D0-W{current:05}-N{i:02}',start,start+60,i,split(start),cnt,n,round(a['weight']/max(.001,a['interval']),5),round(v,6) if n else '',a['max'] if n else '',round(sd,6) if n else '',round(a['aux']/max(.001,a['weight']),6) if unit!='unavailable' and n else '',round(a['corrected']/max(.001,a['weight']),6) if unit!='unavailable' and n else '',unit,round(a['interval']/cnt,4),a['target'],'simulated_independent_latent']);windows+=1
        for r,g in zip(csv.DictReader(rf),csv.DictReader(tf),strict=True):
            i=int(r['node_id']);t=float(r['time_s']);minute=int(t//60)
            if minute!=current:flush();bucket={};current=minute
            if i not in fixed:continue
            a=bucket.setdefault(i,dict(n=0,weight=0.,count=0,v=0.,v2=0.,max=0.,aux=0.,corrected=0.,interval=0.,target=0));a['count']+=1;a['interval']+=float(r['sample_interval_s']);a['target']=max(a['target'],int(g['true_state']))
            if r['valid']=='1':
                assert e and e['sample_id']==r['sample_id'];v=float(r['velocity_x_mm_s']);a['n']+=1;weight=float(r['sample_interval_s']);a['weight']+=weight;a['v']+=weight*v;a['v2']+=weight*v*v;a['max']=max(a['max'],v);aux=float(r['roll_deg'] or r['relative_distance_mm'] or 0);a['aux']+=weight*aux;a['corrected']+=weight*(aux-float(e['bias_estimate']));e=next(est,None)
        flush();assert e is None
    schema=dict(windows=windows,window_seconds=60,overlap=False,aggregation='Interval-weighted right-endpoint approximation on irregular samples; boundary quadrature uncertainty <=3 s. Offline features, not high-frequency waveforms.',inputs=[h for h in header if h in ['velocity_mean_mm_s','velocity_max_mm_s','velocity_sd_mm_s','aux_mean','aux_corrected_mean','valid_fraction']],exclude_from_inputs=['target_max_state','target_source','window_id','split','node_id'],normalization='Fit on train split only; retain modality availability and unit masks',task='Window-level experimental state prediction; not raw waveform training',simulated=True)
    (ROOT/'features_schema.json').write_text(json.dumps(schema,indent=2),encoding='utf-8');print(json.dumps(schema,indent=2))
if __name__=='__main__':main()
