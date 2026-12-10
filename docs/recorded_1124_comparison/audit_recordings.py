from pathlib import Path
import csv,json,hashlib,math,os,collections
import numpy as np
ROOT=Path(__file__).resolve().parent
PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
DATA=PROJECT/'data/1124';OUT=ROOT/'results'
FIELDS=['vel_x_mm_s','vel_y_mm_s','vel_z_mm_s','disp_x_um','disp_y_um','disp_z_um','freq_x_hz','freq_y_hz','freq_z_hz','distance_mm','roll_deg','pitch_deg']
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return [dict(r,__line__=i+2) for i,r in enumerate(csv.DictReader(f))]
def number(r,k):
    try:return float(r[k])
    except (ValueError,KeyError):return float('nan')
def stats(values):
    a=np.asarray(values,float);a=a[np.isfinite(a)]
    if not len(a):return {}
    return dict(min=float(a.min()),median=float(np.median(a)),max=float(a.max()),q05=float(np.quantile(a,.05)),q95=float(np.quantile(a,.95)),unique=len(np.unique(a)),zeros=int(np.sum(a==0)),sentinel_2p31=int(np.sum(a==2147483648.)))
def groups():
    for path in sorted(DATA.glob('*.csv')):
        rows=read(path);by=collections.defaultdict(list)
        for r in rows:by[int(r['node_id'])].append(r)
        for node,records in sorted(by.items()):
            boots=[[]]
            for r in records:
                if boots[-1] and number(r,'sample_uptime_ms')<number(boots[-1][-1],'sample_uptime_ms'):boots.append([])
                boots[-1].append(r)
            for boot,part in enumerate(boots):yield path,node,boot,part
def main():
    OUT.mkdir(parents=True,exist_ok=True);summary=[];blocks=[]
    for path,node,boot,part in groups():
        t=np.array([number(r,'sample_uptime_ms')/1000 for r in part]);dt=np.diff(t)
        identity=dict(file=path.name,node=node,boot=boot,rows=len(part),start_pc=part[0]['pc_time_iso'],end_pc=part[-1]['pc_time_iso'],
            first_sequence=int(part[0]['sequence']),last_sequence=int(part[-1]['sequence']),first_csv_line=part[0]['__line__'],last_csv_line=part[-1]['__line__'],
            first_uptime_s=float(t[0]),last_uptime_s=float(t[-1]),duration_s=float(t[-1]-t[0]),median_dt_s=float(np.median(dt)) if len(dt) else None,
            duplicate_timestamps=int(np.sum(dt==0)),gaps_gt10s=int(np.sum(dt>10)),valid_masks=dict(collections.Counter(r['valid_mask'] for r in part)),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        identity['features']={f:stats([number(r,f) for r in part]) for f in FIELDS}
        identity['first64_features']={f:stats([number(r,f) for r in part[:64]]) for f in FIELDS}
        summary.append(identity)
        for start in range(0,len(part),60):
            block=part[start:start+60]
            blocks.append(dict(file=path.name,node=node,boot=boot,start_index=start,end_index=start+len(block)-1,
                start_t_s=number(block[0],'sample_uptime_ms')/1000,end_t_s=number(block[-1],'sample_uptime_ms')/1000,
                **{f:stats([number(r,f) for r in block]) for f in FIELDS}))
        print(path.name,'node',node,'boot',boot,'n',len(part),'seconds',round(t[-1]-t[0],1),'masks',identity['valid_masks'])
        for f in ['vel_x_mm_s','vel_y_mm_s','freq_x_hz','freq_z_hz','distance_mm','roll_deg','pitch_deg']:
            s=identity['features'][f];a=identity['first64_features'][f]
            print(' ',f,'all',s.get('min'),s.get('median'),s.get('max'),'unique',s.get('unique'),'first64',a.get('min'),a.get('median'),a.get('max'))
    (OUT/'audit.json').write_text(json.dumps(dict(sessions=summary),ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    (OUT/'minute_blocks.json').write_text(json.dumps(blocks,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
if __name__=='__main__':main()
