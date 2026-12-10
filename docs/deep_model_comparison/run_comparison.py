"""Frozen-protocol synthetic comparison, adaptive and common-observation schedules.

Never a claim of real sensor accuracy, current consumption or physical faults.
"""
from pathlib import Path
import csv,hashlib,json,math,os,sys,time
import numpy as np
ROOT=Path(__file__).resolve().parent;PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
sys.path.insert(0,str(PROJECT/'tools'))
import deep_monitor as net
import train_monitor as trainer
OUT=ROOT/'results';DT=.05;DURATION=600
SENSORS={0:('振动',7,.25,1.,[.5,.5,.5,5,5,5,20],[.02]*3+[1]*4),
    1:('距离',1,.1,3.,[1000],[1]),2:('倾角',2,.05,3.,[2,-1],[.02,.02])}
METHODS=['fixed_hysteresis','fixed_change','adaptive_persistence','shallow','no_attention','deep_frozen','deep_online']
SUITES=['level','temporal'];SEEDS=[101,102,103,104,105]

def write_json(path,value):trainer.atomic_json(path,value)
def save_csv(path,records):
    with Path(path).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=records[0].keys());writer.writeheader();writer.writerows(records)

def signal(sensor,seed,suite,normal=False):
    d=SENSORS[sensor][1];rng=np.random.default_rng(seed+sensor*10000)
    t=np.arange(int(DURATION/DT))*DT;phase=rng.uniform(-math.pi,math.pi);noise=np.zeros(d);z=[]
    for now in t:
        noise=.85*noise+rng.normal(0,.22 if suite=='level' else .035,d)
        if suite=='level':value=noise+.5*np.sin(now*.13+np.arange(d)*.3)+.15*np.sin(now*.023)
        else:value=noise+2.2*np.sin(now*2*math.pi/12+phase+np.arange(d)*.3)+.2*np.sin(now*2*math.pi/37+np.arange(d)*.2)
        z.append(value)
    z=np.array(z);labels=np.zeros(len(t),bool);events=[]
    if not normal:
        kinds=['step','weak_alternating','ramp','persistent','short','frequency_or_offset'] if suite=='level' else ['phase_jump','faster_pattern','flat_pattern','relation_break','short','in_range_offset']
        for (start,end),kind in zip([(60,80),(120,145),(200,245),(300,340),(400,402),(470,500)],kinds):
            jitter=float(rng.uniform(-3.7,3.7));start+=jitter;end+=jitter
            active=(t>=start)&(t<end);labels|=active;events.append(dict(start=start,end=end,kind=kind))
            amp=float(rng.uniform(.9,1.1))
            if kind=='step':z[active,0]+=6*amp
            elif kind=='weak_alternating':z[active,0]+=2.8*np.where(np.sin((t[active]-start)*math.pi/2)>=0,1,-1)
            elif kind=='ramp':z[active,0]+=7*(t[active]-start)/(end-start)
            elif kind=='persistent':z[active,0]+=4*amp
            elif kind=='short':z[active,0]+=7*amp if suite=='level' else 3*amp
            elif kind=='frequency_or_offset':
                if sensor==0:z[active,6]=380
                else:z[active,0]+=5*amp
            elif kind=='phase_jump':z[active,0]=2.2*np.sin(t[active]*2*math.pi/12+phase+math.pi/2)
            elif kind=='faster_pattern':z[active,0]=2.2*np.sin((t[active]-start)*2*math.pi/3+phase)
            elif kind=='flat_pattern':z[active,0]=.1*rng.normal(size=np.sum(active))
            elif kind=='relation_break':
                if d>1:z[active,1]=-z[active,1]
                else:z[active,0]=2.2*np.sin(t[active]*2*math.pi/4+phase)
            else:z[active,0]+=2*amp
    for a in [33.1,88.4,157.6,270.3,358.7,550.2]:z[(t>=a)&(t<a+.1),0]+=5
    x=np.asarray(SENSORS[sensor][4])+z*np.asarray(SENSORS[sensor][5])
    if sensor==0:x[:,:6]=np.maximum(x[:,:6],0)
    return t,x,labels,events

def normal_points(sensor,seed,suite):
    t,x,_,_=signal(sensor,seed,suite,True);rng=np.random.default_rng(seed+sensor);indices=[];i=0
    minimum,maximum=SENSORS[sensor][2:4]
    while i<len(t):
        indices.append(i);i+=max(1,int(round(rng.uniform(minimum,maximum)/DT)))
    return [(float(t[i]),x[i].astype(np.float32).tolist()) for i in indices]

def train_bundles(sensor):
    d=SENSORS[sensor][1];train_points=[normal_points(sensor,seed,suite) for seed in [11,12] for suite in SUITES]
    val_points=[normal_points(sensor,21,suite) for suite in SUITES]
    values=np.asarray([x for points in train_points for _,x in points],np.float32)
    ref=np.median(values,axis=0);scale=np.maximum(SENSORS[sensor][5],np.median(np.abs(values-ref),axis=0)/.6745).astype(np.float32)
    train=net.pack(train_points,ref,scale,True);validation=net.pack(val_points,ref,scale)
    bundles={}
    for name,attention,blocks in [('deep',True,4),('shallow',False,0),('no_attention',False,4)]:
        started=time.perf_counter();model,history,epochs=trainer.fit_arrays(train,validation,d,epochs=18,lr=.001,attention=attention,blocks=blocks)
        bundle=dict(schema=net.SCHEMA,node=1 if sensor!=2 else 4,sensor=sensor,dimensions=d,reference=ref.tolist(),scale=scale.tolist(),
            prediction_scale=trainer.calibration(model,validation,d),parameters=net.parameters(model),synthetic=True,
            deployment_approved=False,history=history,epochs=epochs,validation=trainer.evaluate(model,validation,d),
            ablation=name,training_seeds=[11,12],normal_validation_seed=21,training_windows=len(train[0]))
        bundle['history_reset_augmentation']=[8,64]
        bundle['tag']=trainer.tag(bundle);write_json(OUT/f'synthetic_s{sensor}_{name}.json',bundle);bundles[name]=bundle
        print('trained',sensor,name,'seconds',round(time.perf_counter()-started,1),'MAE',round(bundle['validation']['normalized_delta_mae'],4),flush=True)
    bundles['persistence_scale']=np.maximum(.25,np.quantile(np.abs(validation[2]),.995,axis=0)/3.5).astype(np.float32)
    return bundles

def score(z):
    e=max(0,float(z)-3.5);return e/(e+6)

def replay(sensor,data,bundles,method,config,schedule='adaptive'):
    t,x,labels,events=data;d=SENSORS[sensor][1];minimum,maximum=SENSORS[sensor][2:4]
    name='deep' if method.startswith('deep') else method if method in ('shallow','no_attention') else None
    bundle=bundles[name or 'deep'];ref=np.asarray(bundle['reference']);scale=np.asarray(bundle['scale'])
    runtime=net.Runtime(bundle) if name else None
    predscale=np.asarray(bundle['prediction_scale'] if name else bundles['persistence_scale'])
    risk=0.;demand=.5;previous=None;trend=np.zeros(d);last=0.;due=0.;alarm=False;hits=0;last_alarm=0.;level=0;trace=[]
    for index,now in enumerate(t):
        if now+1e-8<due:continue
        z=(x[index]-ref)/scale;dt=1. if previous is None else min(30,float(now-last));drift=float(np.max(np.abs(z)))
        error=0.;step=0.;updated=False;history=0
        if previous is not None:step=float(np.max(np.abs(z-previous)))
        if method.startswith('fixed'):
            evidence=drift if method=='fixed_hysteresis' else max(drift,step)
            hits=hits+1 if evidence>=config['high'] else 0
            if hits>=config['confirm']:alarm=True;last_alarm=now
            elif evidence<config['high']*.6 and now-last_alarm>=config['hold']:alarm=False
            new_level=2 if evidence>=config['high'] else 1 if evidence>=config['high']*.6 else 0
            if new_level>level:level=new_level
            elif evidence<config['high']*.6 and now-last_alarm>=config['hold']:level=new_level
            interval=[maximum,(minimum+maximum)/2,minimum][level];risk=evidence;demand=level/2
        else:
            if runtime:
                prior=z if previous is None else previous;h=runtime.project(prior,trend,dt);history=runtime.history.count
                if previous is not None and history>=8:
                    prediction=np.clip(previous+runtime.predict(h,d),-8,8);raw_error=z-prediction
                    error=float(np.max(np.abs(raw_error)/predscale))
                    if method=='deep_online' and drift<=6 and np.max(np.abs(raw_error))<=6 and error<=3.5:
                        runtime.update(h,z-previous,dt);updated=True
            elif previous is not None:error=float(np.max(np.abs(z-np.clip(previous,-8,8))/predscale))
            novelty=max(drift,error);instant=score(novelty)
            risk+=(1-math.exp(-dt))*(instant-risk)
            target=max(instant,score(step));tau=.25 if target>demand else 10
            demand+=(1-math.exp(-dt/tau))*(target-demand)
            interval=int((minimum+(maximum-minimum)*(1-demand)**2)*1000)/1000
            alarm=risk>=config.get('threshold',.03)
        if schedule=='common':interval=[.5,1.,1.][sensor]
        trace.append(dict(t=float(now),index=index,alarm=bool(alarm),risk=float(risk),demand=float(demand),interval_s=interval,
            drift_z=drift,prediction_z=error,online_updated=updated,history=history))
        trend=np.zeros(d) if previous is None else np.clip((z-previous)/dt,-8,8)
        previous=z.copy();last=now;due=now+interval
    return trace

def metrics(data,trace):
    t,x,truth,events=data;prediction=np.zeros(len(t),bool)
    for i,r in enumerate(trace):prediction[r['index']:trace[i+1]['index'] if i+1<len(trace) else len(t)]=r['alarm']
    tp=int(np.sum(truth&prediction));fp=int(np.sum(~truth&prediction));fn=int(np.sum(truth&~prediction));tn=int(np.sum(~truth&~prediction))
    precision=tp/(tp+fp) if tp+fp else 0;recall=tp/(tp+fn) if tp+fn else 0
    delays=[];event_rows=[]
    for e in events:
        observations=[r['t'] for r in trace if e['start']<=r['t']<e['end'] and r['alarm']]
        latency=observations[0]-e['start'] if observations else None
        if latency is not None:delays.append(latency)
        event_rows.append(dict(**e,detected=latency is not None,latency_s=latency))
    starts=prediction&~np.concatenate(([False],prediction[:-1]));fa=int(np.sum(starts&~truth));normal_hours=np.sum(~truth)*DT/3600
    return dict(precision=precision,recall=recall,f1=2*precision*recall/(precision+recall) if precision+recall else 0,
        accuracy=(tp+tn)/len(t),event_recall=len(delays)/len(events),false_alarms_per_hour=fa/normal_hours,
        median_delay_s=float(np.median(delays)) if delays else None,reads=len(trace),online_updates=sum(r['online_updated'] for r in trace),
        interval_changes=sum(abs(a['interval_s']-b['interval_s'])>.001 for a,b in zip(trace,trace[1:])),tp=tp,fp=fp,fn=fn,tn=tn,event_details=event_rows)

def average(rows):
    keys=['precision','recall','f1','accuracy','event_recall','false_alarms_per_hour','median_delay_s','reads','online_updates','interval_changes']
    return {k:float(np.mean([r[k] for r in rows if r[k] is not None])) if any(r[k] is not None for r in rows) else None for k in keys}

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    protocol=dict(status='synthetic result-level simulation, no hardware accuracy/energy claim',
        model=net.SCHEMA,train_seeds=[11,12],normal_model_selection_seed=21,validation_seeds=[31,32],test_seeds=SEEDS,
        methods=METHODS,suites=SUITES,dt=DT,duration=DURATION,epochs=18,lr=.001,
        history_reset_augmentation=[8,64],
        schedules=dict(adaptive='each policy chooses allowed read intervals',common='all policies share vibration .5s, distance/tilt 1s'),
        fixed_threshold_grid=[1.5,2.,2.5,3.5,4.5,5.5],risk_threshold_grid=[.03,.06,.1,.15,.25],
        event_phase='independent uniform jitter +/-3.7s per event; same input/labels for all policies',
        residual_calibration='normal-validation abs error quantile .995 / 3.5, floor .25; persistence calibrated too',
        limits=['No raw waveform, internal SR filtering, probing/settling, bus errors or LoRa network model.',
            'No long-term effectiveness or energy proof from 600s synthetic sessions.',
            'Temporal suite intentionally tests in-range timing/pattern shifts; not real fault annotations.'])
    protocol['generator_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    write_json(OUT/'protocol.json',protocol) # freeze before looking at test results
    all_rows=[];event_rows=[];selection={}
    for sensor in SENSORS:
        bundles=train_bundles(sensor)
        cache={}
        def data(suite,seed):
            key=(suite,seed)
            if key not in cache:cache[key]=signal(sensor,seed,suite)
            return cache[key]
        for schedule in ['adaptive','common']:
            for method in METHODS:
                configs=[dict(high=h,confirm=c,hold=hold) for h in [1.5,2.,2.5,3.5,4.5,5.5] for c in [1,2] for hold in [0,5]] if method.startswith('fixed') else [dict(threshold=h) for h in [.03,.06,.1,.15,.25]]
                traces={}
                best=-1;chosen=None
                for config in configs:
                    vals=[]
                    for suite in SUITES:
                        for seed in [31,32]:
                            if method.startswith('fixed'):trace=replay(sensor,data(suite,seed),bundles,method,config,schedule)
                            else:
                                key=(suite,seed)
                                if key not in traces:traces[key]=replay(sensor,data(suite,seed),bundles,method,config,schedule)
                                trace=[dict(r,alarm=r['risk']>=config['threshold']) for r in traces[key]]
                            vals.append(metrics(data(suite,seed),trace))
                    value=average(vals)['f1']
                    if value>best:best=value;chosen=config
                selection[f'{sensor}:{schedule}:{method}']=dict(config=chosen,validation_f1=best)
                for suite in SUITES:
                    for seed in SEEDS:
                        trace=replay(sensor,data(suite,seed),bundles,method,chosen,schedule);m=metrics(data(suite,seed),trace)
                        identity=dict(sensor=sensor,schedule=schedule,method=method,suite=suite,seed=seed)
                        all_rows.append(dict(**identity,**{k:v for k,v in m.items() if k!='event_details'}));event_rows.append(dict(**identity,events=m['event_details']))
                        if seed==101:save_csv(OUT/f'trace_s{sensor}_{suite}_{schedule}_{method}.csv',trace)
                print('tested',sensor,schedule,method,flush=True)
        for suite in SUITES:
            t,x,labels,events=data(suite,101)
            with (OUT/f'condition_s{sensor}_{suite}.csv').open('w',encoding='utf-8-sig',newline='') as f:
                writer=csv.writer(f);writer.writerow(['t_s','injected_anomaly']+[f'x{i}' for i in range(x.shape[1])]);writer.writerows([[a,int(b),*v] for a,b,v in zip(t,labels,x)])
    summary=[]
    for sensor in SENSORS:
        for schedule in ['adaptive','common']:
            for suite in SUITES:
                for method in METHODS:
                    group=[r for r in all_rows if (r['sensor'],r['schedule'],r['suite'],r['method'])==(sensor,schedule,suite,method)]
                    a=dict(sensor=sensor,schedule=schedule,suite=suite,method=method,**average(group))
                    for key in ['f1','event_recall','reads']:
                        rng=np.random.default_rng(808);means=np.mean(rng.choice([r[key] for r in group],(2000,len(group))),axis=1)
                        a[key+'_ci_low']=float(np.quantile(means,.025));a[key+'_ci_high']=float(np.quantile(means,.975))
                    summary.append(a)
    save_csv(OUT/'metrics_runs.csv',all_rows);save_csv(OUT/'metrics_summary.csv',summary)
    write_json(OUT/'selected_configs.json',selection);write_json(OUT/'event_results.json',event_rows)
    write_json(OUT/'summary.json',dict(results=summary,complexity=net.complexity(),
        source_sha256={str(p.relative_to(PROJECT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [PROJECT/'include/LongTermPredictor.h',PROJECT/'include/LearnedSampling.h',PROJECT/'tools/deep_monitor.py',PROJECT/'tools/train_monitor.py',PROJECT/'tools/monitor_data.py']},
        torch_version=net.torch.__version__,numpy_version=np.__version__,runs=len(all_rows)))
    print('COMPLETE',len(all_rows),'runs',flush=True)
if __name__=='__main__':main()
