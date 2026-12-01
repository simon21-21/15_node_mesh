r"""Read-only audit of historical sessions and Dataset0; no source mutation.
Run: research\.venv\Scripts\python.exe reports\data_report_20261027\analyze.py
"""
from pathlib import Path
import sys,csv,gzip,json,hashlib,datetime as dt,collections,math,time
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
sys.stdout.reconfigure(encoding='utf-8')
from research.common import FIELDS,KINDS,BITS,CAPABILITY,LO,HI
from research.dataset import semantic_check,load_session
def jread(p):return json.loads((ROOT/p).read_text(encoding='utf-8-sig'))
def write(name,o):
 (OUT/name).write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False,default=lambda x:x.item() if hasattr(x,'item') else str(x)),encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def stats(a):
 a=np.asarray(a,dtype=float);a=a[np.isfinite(a)]
 if not len(a):return dict(n=0)
 q=np.percentile(a,[0,1,5,25,50,75,95,99,100])
 return dict(n=len(a),mean=float(a.mean()),sd=float(a.std()),**dict(zip(['min','p01','p05','q25','median','q75','p95','p99','max'],map(float,q))))
def savecsv(name,rows):
 if not rows:return
 with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
sources=[*sorted((ROOT/'data').glob('sensor_mesh*.csv')),*sorted((ROOT/'data').glob('*_session.json'))]
sources+=list((ROOT/'cave_monitor/data/Dataset0').glob('*'))
sources += [ROOT/p for p in ['tools/risk_analyzer.py','tools/risk_config.json','include/AppConfig.h','include/Protocol.h','src/SensorDrivers.cpp','NODE_MAP.csv','research/dataset.py','research/common.py','research/artifacts/dataset/manifest.json','research/artifacts/dataset/observations.npz','cave_monitor/scripts/generate_dataset0.py','cave_monitor/scripts/dataset0_model.py','cave_monitor/scripts/prepare_dataset0.py','cave_monitor/dist/assets/Dataset0/spatial.json','cave_monitor/dist/assets/map-meta.json','cave_monitor/dist/assets/site-constraints.json','cave_monitor/dist/app.js','cave_monitor/dist/assets/coverage-inspections.json']]
before={str(p.relative_to(ROOT)):sha(p) for p in sources if p.is_file()}
sessions=[];cellcounts=np.zeros((15,20),int);expectedcounts=np.zeros_like(cellcounts);rawnodes=collections.Counter()
all_reasons=collections.Counter();eligible=[];historical=0
for p in sorted((ROOT/'data').glob('sensor_mesh*.csv')):
 if '_labeled' in p.name:continue
 meta=p.with_name(p.stem+'_session.json');m=json.loads(meta.read_text(encoding='utf-8-sig')) if meta.exists() else {}
 counts=collections.Counter();reasons=collections.Counter();nodes=collections.Counter();dates=[];intervals=collections.Counter()
 with p.open(encoding='utf-8-sig',newline='') as f:
  reader=csv.DictReader(f);columns=reader.fieldnames
  for r in reader:
   counts['rows']+=1;v,mask,rs=semantic_check(r);reasons.update(rs);nodes[r.get('node_id','?')]+=1
   dates.append(dt.datetime.fromisoformat(r['pc_time_iso']).timestamp())
   intervals[r.get('report_interval_ms','unrecorded')]+=1
   if mask is not None:
    counts['any_valid_row']+=bool(mask.any())
    n=int(r['node_id'])-1
    cellcounts[n]+=mask;expectedcounts[n]+=CAPABILITY[n]
 info=dict(session=p.stem,filename=p.name,rows=counts['rows'],any_valid_row=counts['any_valid_row'],columns=len(columns),node_counts=dict(nodes),duration_s=max(dates)-min(dates),start=dt.datetime.fromtimestamp(min(dates),dt.timezone(dt.timedelta(hours=8))).isoformat(),end=dt.datetime.fromtimestamp(max(dates),dt.timezone(dt.timedelta(hours=8))).isoformat(),eligible=m.get('protocol_version')==4 and m.get('demo') is False,protocol=m.get('protocol_version','unknown'),demo=m.get('demo','unknown'),reasons=dict(reasons),report_interval_ms=dict(intervals),sha256=before[str(p.relative_to(ROOT))])
 sessions.append(info);historical+=counts['rows'];rawnodes.update(nodes);all_reasons.update(reasons)
 if info['eligible']:eligible.append(info)
print('Historical inventory',historical,len(sessions),flush=True)
v4=np.zeros((15,20),int);vcap=np.zeros_like(v4);clean_values=[];clean_masks=[];clean_nodes=[];clean_times=[];epochstats=[];sample_periods=[];receive_periods=[];advertised=[];nodeperiods={n:[] for n in range(1,16)};node_receives={n:[] for n in range(1,16)}
for info in eligible:
 snapshot=ROOT/'research/artifacts/snapshot'/info['filename']
 assert sha(snapshot)==info['sha256'],'snapshot differs from live source'
 rows,quarantine,counts,bases=load_session(info);info['recomputed_counts']=counts;info['retained_unique_rows']=len(rows);info['rows_any_valid_after_dedup']=sum(r[-1].any() for r in rows)
 previous={}
 for r in rows:
  t,n,ep,up,seq,line,interval,v,mask=r
  v4[n-1]+=mask;vcap[n-1]+=CAPABILITY[n-1]
  clean_values.append(v);clean_masks.append(mask);clean_nodes.append(n);clean_times.append(t);advertised.append(interval)
  key=(n,ep)
  if key in previous:
   ot,ou=previous[key]
   if up>ou:
    period=(up-ou)/1000;arrival=t-ot;sample_periods.append(period);receive_periods.append(arrival);nodeperiods[n].append(period);node_receives[n].append(arrival)
  previous[key]=(t,up)
 epochstats.append(dict(session=info['session'],counts=counts,quarantine_entries=len(quarantine),retained=len(rows)))
x=np.stack(clean_values);mask=np.stack(clean_masks);ns=np.array(clean_nodes);times=np.array(clean_times)
real_stats={f:stats(x[:,i][mask[:,i]]) for i,f in enumerate(FIELDS)}
real_hist={}
for f in ['vel_x_mm_s','sensor_temp_c','ambient_temp_c','relative_humidity_pct','distance_mm','roll_deg','acc_z_g']:
 c=FIELDS.index(f);v=x[:,c][mask[:,c]];edge=np.linspace(np.min(v),np.max(v)+1e-8,81);h,_=np.histogram(v,edge);real_hist[f]={'edges':edge.tolist(),'counts':h.tolist()}
v4nodes=[]
for n in range(1,16):
 pick=ns==n;v4nodes.append(dict(node_id=n,raw_rows=sum(i['node_counts'].get(str(n),0) for i in eligible),unique_rows=int(pick.sum()),valid_vibration=int((pick&mask[:,0]).sum()),sample_period=stats(nodeperiods[n]),receive_period=stats(node_receives[n])))
labelinfo=[]
for p in sorted((ROOT/'data').glob('*_labeled.csv')):
 counters={k:collections.Counter() for k in ['sample_quality','is_unique_sample','training_eligible','score_band','risk_level','risk_types']}
 scores=[];scores_unique=[];reasons=collections.Counter();nrows=0
 with p.open(encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f):
   nrows+=1
   for k,c in counters.items():c[r.get(k,'')]+=1
   try:
    s=float(r['risk_score']);scores.append(s)
    if r['is_unique_sample']=='1':scores_unique.append(s)
   except ValueError:pass
   try:reasons.update(json.loads(r['risk_reasons']))
   except (ValueError,TypeError):pass
 labelinfo.append(dict(filename=p.name,rows=nrows,counters={k:dict(v) for k,v in counters.items()},scores=stats(scores),scores_unique=stats(scores_unique),reasons=dict(reasons)))
# Small cleaned view is a report derivative; no raw source changes.
np.savez_compressed(OUT/'real_clean_view.npz',values=x,mask=mask,nodes=ns,time=times,valid_counts=v4,expected_counts=vcap,sample_periods=np.array(sample_periods),receive_periods=np.array(receive_periods),advertised=np.array(advertised))
droot=ROOT/'cave_monitor/data/Dataset0'
dman=jread('cave_monitor/data/Dataset0/manifest.json')
# Full-stream exact histograms / quantiles, not a display-checkpoint approximation.
fieldmap={'velocity_x_mm_s':8,'relative_distance_mm':11,'roll_deg':12,'ambient_temp_c':13,'humidity_pct':14}
vectors={k:[] for k in fieldmap};d_counts=np.zeros((4,15),int);d_valid=np.zeros_like(d_counts);gear=np.zeros((4,15,4),int);gears={.5:0,1.:1,3.:2,30.:3};states=np.zeros((4,3),int);fixedstates=np.zeros_like(states)
risk_record=np.zeros((4,3),int);risk_time=np.zeros((4,3),float);fixed_time=np.zeros(4);obsvalid_n=0;erows=0
reasons=collections.Counter();risks=[];risktimes=[];riskids=[];drifts={4:[0.,0.,0],13:[0.,0.,0]}
start=time.time();rrows=0
with gzip.open(droot/'observations.csv.gz','rt',encoding='utf-8',newline='') as rf,gzip.open(droot/'ground_truth.csv.gz','rt',encoding='utf-8',newline='') as gf,gzip.open(droot/'estimates.csv.gz','rt',encoding='utf-8',newline='') as ef:
 r=csv.reader(rf);g=csv.reader(gf);e=csv.reader(ef);next(r);next(g);next(e);current=next(e,None)
 for row,truth in zip(r,g,strict=True):
  rrows+=1;assert row[0]==truth[0]
  t=float(row[1]);day=min(3,int(t//86400));n=int(row[2]);ok=row[7]=='1';interval=float(row[6])
  d_counts[day,n-1]+=1;d_valid[day,n-1]+=ok;gear[day,n-1,gears[interval]]+=1;states[day,int(truth[6])]+=1
  if n in dman['fixed_ids']:fixedstates[day,int(truth[6])]+=1
  if ok:
   obsvalid_n+=1
   for key,col in fieldmap.items():
    if row[col]:vectors[key].append(float(row[col]))
   if n in dman['fixed_ids']:
    assert current is not None and current[0]==row[0]
    risk=float(current[2]);band=0 if risk<.45 else 1 if risk<.8 else 2
    risk_record[day,band]+=1;risk_time[day,band]+=interval;fixed_time[day]+=interval;erows+=1;reasons[current[9]]+=1
    # 5-minute trace used for exact count references only; features carry full evolution.
    if n in drifts:
     raw=float(row[12] or row[11] or 0);latent=float(truth[4]);bias=float(current[4]);drifts[n][0]+=abs(raw-latent);drifts[n][1]+=abs(raw-bias-latent);drifts[n][2]+=1
    current=next(e,None)
  if rrows%500000==0:print('Dataset0 audit',rrows,round(time.time()-start,1),'s',flush=True)
 assert current is None
d_stats={k:stats(v) for k,v in vectors.items()};d_hist={}
for k,v in vectors.items():
 edge=np.linspace(min(v),max(v)+1e-8,81);h,_=np.histogram(v,edge);d_hist[k]=dict(edges=edge.tolist(),counts=h.tolist())
del vectors
feature_rows=list(csv.DictReader(gzip.open(droot/'features_60s.csv.gz','rt',encoding='utf-8')))
feat=np.full((4*1440,12,8),np.nan);fi={n:i for i,n in enumerate(dman['fixed_ids'])}
for r in feature_rows:
 idx=int(float(r['start_s'])/60);n=int(r['node_id']);feat[idx,fi[n]]=[float(r[k]) if r[k] else np.nan for k in ['velocity_mean_mm_s','velocity_max_mm_s','aux_mean','aux_corrected_mean','mean_interval_s','valid_fraction','target_max_state','records']]
split_counts=collections.Counter(r['split'] for r in feature_rows);split_states={s:dict(collections.Counter(r['target_max_state'] for r in feature_rows if r['split']==s)) for s in split_counts}
np.savez_compressed(OUT/'dataset0_view.npz',features=feat,day_node_counts=d_counts,valid=d_valid,gears=gear,truth_states=states,fixed_truth_states=fixedstates,risk_record=risk_record,risk_time=risk_time)
assert historical==68891 and sum(i['rows'] for i in eligible)==50077
assert rrows==dman['rows'] and rrows-obsvalid_n==dman['invalid_rows']
all_same={p:sha(ROOT/p)==h for p,h in before.items()};assert all(all_same.values()),'Source modified'
analysis=dict(schema=1,created='2026-10-27',historical=dict(total_rows=historical,sessions=sessions,eligible_rows=sum(i['rows'] for i in eligible),eligible_sessions=len(eligible),legacy_rows=sum(i['rows'] for i in sessions if not i['eligible']),all_node_counts=dict(rawnodes),reasons=dict(all_reasons),unique_rows=len(x),valid_channel_stats=real_stats,histograms=real_hist,period_stats=stats(sample_periods),receive_period_stats=stats(receive_periods),nodes=v4nodes,processing=epochstats,labels=labelinfo,valid_counts=v4.tolist(),expected_counts=vcap.tolist()),dataset0=dict(rows=rrows,valid_rows=obsvalid_n,estimates_rows=erows,stats=d_stats,histograms=d_hist,counts=d_counts.tolist(),valid=d_valid.tolist(),gears=gear.tolist(),truth_states=states.tolist(),fixed_truth_states=fixedstates.tolist(),risk_record=risk_record.tolist(),risk_time=risk_time.tolist(),weighted_exposure_s=fixed_time.tolist(),splits=dict(split_counts),split_states=split_states,reasons=dict(reasons),drift_recomputed={str(n):dict(n=v[2],raw_mae=v[0]/v[2],corrected_mae=v[1]/v[2]) for n,v in drifts.items()},manifest=dman),integrity=dict(source_files=len(before),all_unchanged=all(all_same.values()),hashes=before))
write('audit_summary.json',analysis)
savecsv('historical_sessions.csv',[{k:r[k] for k in ['filename','rows','columns','duration_s','start','end','protocol','demo','eligible','sha256']} for r in sessions])
savecsv('channel_statistics.csv',[dict(source='verified_V4_unique',field=f,**s) for f,s in real_stats.items()]+[dict(source='Dataset0_valid',field=f,**s) for f,s in d_stats.items()])
savecsv('sampling_period_statistics.csv',[dict(node_id=r['node_id'],unique_rows=r['unique_rows'],**r['sample_period']) for r in v4nodes])
savecsv('dataset0_day_distribution.csv',[dict(day=d+1,node_id=n+1,records=int(d_counts[d,n]),valid=int(d_valid[d,n]),gear_05s=int(gear[d,n,0]),gear_1s=int(gear[d,n,1]),gear_3s=int(gear[d,n,2]),gear_30s=int(gear[d,n,3])) for d in range(4) for n in range(15)])
print(json.dumps(dict(historical_rows=historical,v4_rows=50077,v4_unique=len(x),dataset0_rows=rrows,invalid=rrows-obsvalid_n,feature_windows=len(feature_rows),source_files=len(before),all_sources_unchanged=True),ensure_ascii=False),flush=True)

