"""Reproducible four-day synthetic register-feature dataset, never field measurements.
Run from any directory: python cave_monitor/scripts/generate_dataset0.py
Standard library only; Node is used for the existing collision-checked Theta* planner.
"""
from pathlib import Path
import argparse,csv,gzip,hashlib,heapq,json,math,random,shutil,subprocess,time
from dataset0_model import Monitor,clip,score,gp_weights
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/Dataset0'; WEB=ROOT/'dist/assets/Dataset0'; DURATION=4*86400; SEED=2601026
REFS={6,9,15}; SENTINELS={1,7,13}

def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
def smooth(t,start,end):
    u=clip((t-start)/(end-start));return u*u*(3-2*u)
def truth(n,t):
    # All phenomena are measured-response simulations, not structural-failure probabilities.
    x,y=n['x'],n['y']; day=t/86400
    base=.08+.007*math.sin(t/13700+x)+.004*math.sin(t/7000+y)
    sources=[(8.47,3.63,1.15,2.1,.58),(8.91,-.99,1.9,3.35,.72),(2.97,1.43,2.65,3.95,.64)]
    v=base
    for sx,sy,a,b,amp in sources:
        envelope=smooth(day,a,b)*(1+.08*math.sin(t/600+sx))
        v+=amp*envelope*math.exp(-((x-sx)**2+(y-sy)**2)/(2*1.8**2))
    # Short independent safe excitation episodes, staggered across days.
    for e in EPISODES:
        if e['start_s']<=t<e['end_s']:
            u=(t-e['start_s'])/(e['end_s']-e['start_s'])
            env=math.sin(math.pi*u)**2 if e['profile']=='pulse' else min(1,u*4)
            v+=e['amplitude']*env*math.exp(-((x-e['x'])**2+(y-e['y'])**2)/2)
    aux=0.
    if n['type']=='inclination' and n['id']==5:aux=.95*smooth(day,1.6,3.7)
    if n['type'] in ('distance','water') and n['id'] in (3,13,14):aux=10*smooth(day,1.7 if n['id']==3 else 2.5,3.8)
    bias=.7*smooth(day,1.15,2.8) if n['id']==4 else 1.0*smooth(day,1.8,3.6) if n['id']==13 else 0.
    temp=19+1.8*math.sin(2*math.pi*t/86400)+.025*x
    humidity=65+4*math.sin(2*math.pi*t/86400+.8)+6*smooth(day,2.4,3.8)*math.exp(-((x-8.9)**2+(y-.5)**2)/5)
    wet=int(n['id'] in (7,13,14) and day>3.1)
    return v,aux,bias,temp,humidity,wet

def episodes():
    r=random.Random(SEED+3); events=[]
    for d in range(4):
        for j in range(6):
            start=d*86400+7200+j*10800+r.randint(0,900)
            events.append(dict(event_id=f'D0-E{len(events)+1:03}',event_family_id=f'day{d+1}-zone{j%3}-level{j%2}',start_s=start,end_s=start+180+r.randint(0,120),x=[-1,8.5,12][j%3],y=[2.5,3.2,-.8][j%3],amplitude=[.07,.12,.22][j%3],profile='pulse' if j%2 else 'step',label_source='synthetic_excitation_schedule',simulated=True))
    return events
EPISODES=episodes()

def main():
    p=argparse.ArgumentParser();p.add_argument('--duration',type=int,default=DURATION);args=p.parse_args()
    duration=args.duration; started=time.time();r=random.Random(SEED)
    meta=json.loads((ROOT/'dist/assets/map-meta.json').read_text(encoding='utf-8'));nodes=meta['nodes']
    fixed=[n for n in nodes if n['id'] not in REFS]; byid={n['id']:n for n in nodes}
    OUT.mkdir(parents=True,exist_ok=True);WEB.mkdir(parents=True,exist_ok=True)
    registry=[dict(**{k:n[k] for k in ('id','name','type','x','y')},hardware_id=f'D0-HW-{n["id"]:02}',placement_id=f'D0-P-{n["id"]:02}',role='validation_only' if n['id'] in REFS else 'fixed',sentinel=n['id'] in SENTINELS,z=n['z']+(0.05 if n['type']=='water' else 1),display_floor_z=n['z'],model='WTVB02',simulated=True) for n in nodes]
    dump(OUT/'nodes.json',registry);dump(OUT/'events.json',EPISODES)
    monitors={n['id']:Monitor() for n in fixed}; latest={}; counts={.5:0,1.:0,3.:0,30.:0}; changes=[]
    # Independent synthetic pilot, disjoint from the four-day deployment.
    pilot=random.Random(SEED+90); calibration=[]
    for j in range(32):
        sx=pilot.uniform(-3,15);sy=pilot.uniform(-1,4);amp=pilot.uniform(.15,.7)
        calibration.append([.08+amp*math.exp(-((n['x']-sx)**2+(n['y']-sy)**2)/(2*1.8**2))+pilot.gauss(0,.008) for n in fixed])
    candidates=[]
    for length in (.7,1.2,1.8,2.6):
        errors=[]
        for j,target in enumerate(fixed):
            keep=[n for k,n in enumerate(fixed) if k!=j];w=gp_weights(keep,[target],length)[0]['weights']
            for row in calibration:
                vals=[v for k,v in enumerate(row) if k!=j];pred=.08+sum(a*(b-.08) for a,b in zip(w,vals));errors.append((pred-row[j])**2)
        candidates.append(dict(length_m=length,rmse=math.sqrt(sum(errors)/len(errors))))
    length=min(candidates,key=lambda v:v['rmse'])['length_m']
    nav=json.loads((ROOT/'dist/assets/navigation.json').read_text(encoding='utf-8'))
    queries=[];step=.205
    for k in range(-15,55):
        for q in range(-40,35):
            x=1.5*step*k;y=math.sqrt(3)*step*(q+k/2)
            ix=int(math.floor((x-nav['origin'][0])/nav['resolution']));iy=int(math.floor((y-nav['origin'][1])/nav['resolution']))
            if 0<=ix<nav['width'] and 0<=iy<nav['height'] and nav['air'][iy*nav['width']+ix]:queries.append(dict(x=x,y=y))
    spatial=dict(method='RBF Gaussian process on synthetic material-response field; fixed nodes only',length_m=length,fit_source='independent synthetic pilot; 32 fields; leave-location-out',candidates=candidates,fixed_ids=[n['id'] for n in fixed],prior_mean=.08,warning_mm_s=.18,high_mm_s=.85,hex_radius_m=step,cells=gp_weights(fixed,queries,length),notice='Vibration register-amplitude estimate only; not structural safety. Unsupported cells remain unknown.')
    dump(WEB/'spatial.json',spatial);dump(OUT/'pilot.json',dict(nodes=[n['id'] for n in fixed],response_mm_s=calibration,selection=candidates))
    nodeexe=shutil.which('node')
    if not nodeexe:raise RuntimeError('Node.js is required to generate recorded collision-checked routes.')
    planner=subprocess.Popen([nodeexe,str(ROOT/'scripts/dataset0_planner.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf-8')
    starts={'uav':dict(x=-2.75,y=2.31,z=-.213),'ugv':dict(x=-2.97,y=-.55,z=-.21)}
    heap=[(0.,n['id']) for n in nodes];heapq.heapify(heap); arrivals=[];feedback=[];missions=[];last_visit={};active=None;frames=[];next_frame=0.;next_plan=0.;rows=0;bad=0;quality=0;drift_errors={4:dict(unit='deg',n=0,raw=0.,corrected=0.),13:dict(unit='mm',n=0,raw=0.,corrected=0.)};sample_savings=0
    rawfields=['sample_id','time_s','node_id','hardware_id','boot_id','placement_id','sample_interval_s','valid','velocity_x_mm_s','velocity_y_mm_s','velocity_z_mm_s','relative_distance_mm','roll_deg','ambient_temp_c','humidity_pct','leak_raw','sensor_model','sample_time_uncertainty_ms']
    truthfields=['sample_id','time_s','node_id','true_velocity_mm_s','true_relative_aux','injected_bias','true_state','label_source']
    with gzip.open(OUT/'observations.csv.gz','wt',encoding='utf-8',newline='',compresslevel=1) as rf,gzip.open(OUT/'ground_truth.csv.gz','wt',encoding='utf-8',newline='',compresslevel=1) as tf,gzip.open(OUT/'estimates.csv.gz','wt',encoding='utf-8',newline='',compresslevel=1) as ef:
        raw=csv.writer(rf);gt=csv.writer(tf);est=csv.writer(ef);raw.writerow(rawfields);gt.writerow(truthfields);est.writerow(['sample_id','node_id','risk_score','raw_score','bias_estimate','posterior_variance','innovation_nis','cusum','next_interval_s','reason'])
        while heap:
            t,i=heapq.heappop(heap)
            if t>=duration:break
            n=byid[i];v,a,b,temp,hum,wet=truth(n,t)
            velocity=max(0,round((v+r.gauss(0,.006))/.01)*.01);obs=a+b+r.gauss(0,.012 if n['type']=='inclination' else .08)
            valid=r.random()>.0015;rows+=1;bad+=not valid
            interval=30. if i in REFS else monitors[i].interval;counts[interval]+=1
            raw.writerow([rows,t,i,f'D0-HW-{i:02}','D0-BOOT-01',f'D0-P-{i:02}',interval,int(valid),f'{velocity:.2f}',f'{velocity*.78:.3f}',f'{velocity*.6:.3f}',f'{obs:.3f}' if n['type'] in ('distance','water') else '',f'{obs:.4f}' if n['type']=='inclination' else '',f'{temp+r.gauss(0,.08):.3f}' if n['type'] in ('environment','temperature') else '',f'{hum+r.gauss(0,.2):.3f}' if n['type'] in ('environment','temperature') else '',wet if n['type'] in ('environment','water') else '', 'WTVB02',20])
            tr=max(score(v,.18,.85),score(abs(a),.15,1.1) if n['type']=='inclination' else score(abs(a),2,14) if n['type'] in ('distance','water') else 0,wet)
            gt.writerow([rows,t,i,f'{v:.5f}',f'{a:.5f}',f'{b:.5f}',0 if tr<.2 else 1 if tr<.6 else 2,'simulator_latent_not_model_input'])
            if i not in REFS and valid:
                m=monitors[i];old=m.interval;state=m.update(t,velocity,obs,n['type']);state['risk']=max(state['risk'],wet);state['node_id']=i;state['wet']=wet;state['temperature']=round(temp,2);state['humidity']=round(hum,2);latest[i]=state
                if wet:m.interval=.5;state['interval']=.5;state['reason']='confirmed wet contact (synthetic)'
                if i in SENTINELS:m.interval=min(1.,m.interval);state['interval']=m.interval
                if old!=m.interval:changes.append(dict(time_s=t,node_id=i,interval_s=m.interval,reason=state['reason']))
                if m.cusum>8 or state['risk']>.45:
                    for j,other in monitors.items():
                        if j!=i and math.hypot(n['x']-byid[j]['x'],n['y']-byid[j]['y'])<2.0:other.neighbor_until=max(other.neighbor_until,t+15)
                est.writerow([rows,i,state['risk'],state['raw_risk'],state['bias'],state['variance'],state['nis'],state['cusum'],m.interval,state['reason']])
                
                if i in drift_errors:
                    d=drift_errors[i];d['n']+=1;d['raw']+=abs(obs-a);d['corrected']+=abs(obs-m.bias-a)
            elif i not in REFS and i in latest:latest[i]['known']=False
            # Arrival references are processed only after a computed route has reached the node.
            while arrivals and arrivals[0][0]<=t:
                at,node_id,robot,mission_id=heapq.heappop(arrivals);target=byid[node_id];sv,sa,sb,st,sh,sw=truth(target,at)
                measured=sa+sb+r.gauss(0,.012 if target['type']=='inclination' else .08)
                ref=sa+r.gauss(0,.02 if target['type']=='inclination' else .12)
                can_ref=target['type'] in ('inclination','distance','water')
                result=monitors[node_id].calibrate(at,measured,ref,.02**2 if target['type']=='inclination' else .12**2,target['type'],.96,0,True) if can_ref else dict(accepted=False,reason='image-only evidence cannot identify vibration bias')
                feedback.append(dict(id=f'D0-F{len(feedback)+1:03}',time_s=round(at,2),nodeId=node_id,robot=robot,mission_id=mission_id,simulated=True,reference_available=can_ref,reference_value=round(ref,5) if can_ref else None,reference_unit='deg' if target['type']=='inclination' else 'mm' if can_ref else None,observation_value=round(measured,5) if can_ref else None,confidence=.96,defect='实验状态异常' if abs(sa)>.2 or sv>.3 or sw else '未确认可见异常',url='assets/inspection-2.jpg',annotation=dict(box=[.13,.25,.26,.32]),**result))
                last_visit[node_id]=at
            if t>=next_plan and len(latest)==len(fixed):
                next_plan=t+300
                eligible=[n for n in fixed if latest[n['id']]['known'] and latest[n['id']]['risk']>=.45 and t-last_visit.get(n['id'],-1e9)>10800]
                if eligible and (active is None or t>active['end_s']):
                    tasknodes=[dict(n,risk=latest[n['id']]['risk'],enabled=n in eligible) for n in fixed]
                    planner.stdin.write(json.dumps(dict(id=len(missions)+1,algorithm='theta',nodes=tasknodes,starts=starts,seed=37))+'\n');planner.stdin.flush();route=json.loads(planner.stdout.readline())
                    if 'error' in route:raise RuntimeError(route['error'])
                    end=t
                    for robot in route['robots']:
                        for visit in robot['visits']:
                            at=t+visit['distance']/(1. if robot['name']=='uav' else .7)+20
                            heapq.heappush(arrivals,(at,visit['id'],robot['name'],route['id']));last_visit[visit['id']]=t
                            end=max(end,at)
                        if robot['path']:starts[robot['name']]=robot['path'][-1]
                    active=dict(id=route['id'],start_s=t,end_s=end,route=route,observed_nodes=[dict(v) for v in latest.values()]);missions.append(active)
            if t>=next_frame:
                snapshot=[]
                for n0 in fixed:
                    state=dict(latest.get(n0['id'],dict(node_id=n0['id'],risk=0,known=False,velocity=.08,interval=3,bias=0,bias_sd=.3,reason='warming up',sample_t=0,corrected=0,aux=0,variance=.001,raw_risk=0,nis=0,cusum=0)))
                    state['known']=state['known'] and t-state['sample_t']<=max(5,state['interval']*2)
                    snapshot.append(state)
                frames.append(dict(time_s=next_frame,nodes=snapshot,mission_id=active['id'] if active else None,feedback_count=len(feedback),rows=rows,invalid=bad,stage=min(3,int(t//86400))))
                next_frame+=300
            heapq.heappush(heap,(t+(30. if i in REFS else monitors[i].interval),i))
            if rows%500000==0:print(f'Generated {rows:,} rows at day {t/86400:.2f}',flush=True)
    planner.stdin.close();planner.wait(timeout=10)
    for d in range(4):dump(WEB/f'day-{d+1}.json',[f for f in frames if d*86400<=f['time_s']<(d+1)*86400])
    dump(WEB/'missions.json',missions);dump(WEB/'feedback.json',feedback);dump(OUT/'sampling_changes.json',changes)
    dump(OUT/'feedback.json',feedback);dump(OUT/'missions.json',missions)
    # Grouped chronological split: deliberately a future-instability stress test, not IID.
    dump(OUT/'splits.json',dict(calibration='pilot.json only',train=dict(start_s=0,end_s=172500),validation=dict(start_s=172800,end_s=258900),test=dict(start_s=259200,end_s=duration),purge_seconds=300,group='whole day / event family / all nodes together',limitations='Four-day synthetic smoke-test; no seasonal or field generalization claim.'))
    sources=[dict(title='Adaptive Sampling for Spatiotemporal Anomaly Monitoring in Wireless Sensor Networks',year=2026,url='https://arxiv.org/abs/2607.15235',status='preprint; conceptual adaptation, not exact reproduction'),dict(title='Sensor Scheduling in Variance Based Event Triggered Estimation with Packet Drops',year=2016,url='https://arxiv.org/abs/1511.04792'),dict(title='Near-Optimal Sensor Placements in Gaussian Processes',year=2008,url='https://www.jmlr.org/papers/v9/krause08a.html')]
    summary=dict(name='Dataset0',schema_version=1,simulated=True,seed=SEED,duration_s=duration,start_utc='2026-10-01T00:00:00Z',rows=rows,invalid_rows=bad,fixed_ids=[n['id'] for n in fixed],validation_ids=sorted(REFS),sentinel_ids=sorted(SENTINELS),interval_counts={str(k):v for k,v in counts.items()},frames=len(frames),frame_interval_s=300,missions=len(missions),feedback_events=len(feedback),accepted_calibrations=sum(f['accepted'] for f in feedback),unit_specific_drift={str(i):dict(unit=v['unit'],n=v['n'],raw_mae=v['raw']/max(1,v['n']),corrected_mae=v['corrected']/max(1,v['n'])) for i,v in drift_errors.items()},method='KF predictive uncertainty + windowed GLR/innovation/CUSUM + sentinel neighborhood wake-up + recovery hold; adapted, not a claimed full SOTA reproduction',calibration='co-located same-modality independent synthetic reference; confidence, age and NIS gated scalar Kalman bias update',spatial=spatial['method'],sources=sources,notice='SYNTHETIC / 非实测；阈值仅为实验状态分级，不是结构安全或坍塌概率。参考图像为既有现场帧，框与核验数值为合成示意。')
    dump(WEB/'manifest.json',summary);dump(WEB/'nodes.json',registry);dump(OUT/'summary.json',summary)
    files=[]
    for f in sorted(OUT.glob('*')):
        if f.is_file() and f.name!='manifest.json':files.append(dict(path=f.name,bytes=f.stat().st_size,sha256=hashlib.file_digest(f.open('rb'),'sha256').hexdigest()))
    dump(OUT/'manifest.json',dict(**summary,files=files))
    print(json.dumps(summary,ensure_ascii=True,indent=2),flush=True);print(f'Completed in {time.time()-started:.1f}s',flush=True)

if __name__=='__main__':main()
