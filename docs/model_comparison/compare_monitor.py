"""Reproducible result-level simulation; never a measured hardware advantage."""
from pathlib import Path
import argparse,csv,hashlib,importlib.util,json,math,statistics,time,sys,os
import numpy as np

ROOT=Path(__file__).parent
OUT=ROOT/'results'
PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
spec=importlib.util.spec_from_file_location('trainer',PROJECT/'tools/train_monitor.py')
trainer=importlib.util.module_from_spec(spec);spec.loader.exec_module(trainer)
DT=.05;DURATION=600
SENSORS={0:('振动',7,.25,1.,[.5,.5,.5,5,5,5,20],[.02,.02,.02,1,1,1,1]),
         1:('距离',1,.1,3.,[1000],[1]),2:('倾角',2,.05,3.,[2,-1],[.02,.02])}
METHODS=['fixed_hysteresis','fixed_change','adaptive_no_predictor','dual_timescale']

def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')

def signal(sensor,seed,normal=False):
    _,d,_,_,base,floors=SENSORS[sensor];rng=np.random.default_rng(seed)
    t=np.arange(int(DURATION/DT))*DT;z=np.zeros((len(t),d));noise=np.zeros(d)
    for i,now in enumerate(t):
        noise=.85*noise+rng.normal(0,.22,d)
        z[i]=noise+.5*np.sin(now*.13+np.arange(d)*.3)+.15*np.sin(now*.023)
    labels=np.zeros(len(t),bool);events=[]
    if not normal:
        for start,end,kind in [(60,80,'step'),(120,145,'weak_alternating'),(200,245,'ramp'),
                (300,340,'persistent'),(400,402,'short'),(470,500,'frequency_or_offset')]:
            active=(t>=start)&(t<end);labels|=active;events.append(dict(start=start,end=end,kind=kind))
            amplitude=float(rng.uniform(.9,1.1))
            if kind=='step':z[active,0]+=6*amplitude
            elif kind=='weak_alternating':z[active,0]+=2.8*np.where(np.sin((t[active]-start)*math.pi/2)>=0,1,-1)
            elif kind=='ramp':z[active,0]+=7*(t[active]-start)/(end-start)
            elif kind=='persistent':z[active,0]+=4*amplitude
            elif kind=='short':z[active,0]+=7*amplitude
            elif sensor==0:z[active,6]=380
            else:z[active,0]+=5*amplitude
    # Known sensor artifacts, labelled normal. Same events for all policies.
    for start in [33.1,88.4,157.6,270.3,358.7,550.2]:
        active=(t>=start)&(t<start+.1);z[active,0]+=5
    x=np.array(base)+z*np.array(floors)
    if sensor==0:x[:,:6]=np.maximum(x[:,:6],0)
    return t,x,labels,events

def train_model(sensor):
    _,d,_,_,_,floors=SENSORS[sensor]
    points=[]
    for seed in (11,12):
        t,x,_,_=signal(sensor,seed,True)
        points.append([(float(a),list(b)) for a,b in zip(t[::10],x[::10])])
    values=np.array([v for p in points for _,v in p]);ref=np.median(values,axis=0)
    scale=np.maximum(floors,np.median(np.abs(values-ref),axis=0)/.6745)
    validation_t,validation_x,_,_=signal(sensor,21,True)
    validation=list(trainer.features([(float(a),list(b)) for a,b in zip(validation_t[::10],validation_x[::10])],ref,scale))
    p=trainer.new_parameters();best=None;best_loss=math.inf;history=[]
    for epoch in range(12):
        losses=[]
        for points_ in points:
            for example in trainer.features(points_,ref,scale,guarded=True):
                losses.append(trainer.train_step(p,example,.01,d))
        loss=trainer.evaluate(p,validation,d)['normalized_delta_mae']
        history.append(dict(epoch=epoch+1,train_huber=statistics.mean(losses),validation_mae=loss))
        if loss<best_loss:best=json.loads(json.dumps(p));best_loss=loss
    model=dict(parameters=best,reference=ref.tolist(),scale=scale.tolist(),synthetic=True,
        deployment_approved=False,history=history,training_seeds=[11,12],normal_validation_seed=21)
    write_json(OUT/f'synthetic_model_sensor{sensor}.json',model)
    return model

class Predictor:
    def __init__(self,bundle):
        self.p={k:np.array(v,dtype=np.float32) for k,v in bundle['parameters'].items()}
        self.w=self.p['output'].copy();self.anchor=self.w.copy();self.P=np.eye(25,dtype=np.float32)*10
        self.fast=self.slow=None;self.updates=0;self.macs=0
    def project(self,previous,dt):
        x=np.clip(previous,-8,8);d=len(x)
        if self.fast is None:self.fast=x.copy();self.slow=x.copy()
        self.fast+=(1-math.exp(-dt))*(x-self.fast);self.slow+=(1-math.exp(-dt/60))*(x-self.slow)
        fi=np.zeros(15,np.float32);si=fi.copy()
        fi[:d]=self.fast/8;fi[7:7+d]=(x-self.fast)/8;si[:d]=self.slow/8;si[7:7+d]=(x-self.slow)/8
        fi[14]=si[14]=min(2,dt/5)
        f=np.tanh(self.p['fast']@fi+self.p['fastBias']);s=np.tanh(self.p['slow']@si+self.p['slowBias'])
        g=1/(1+np.exp(-np.clip(self.p['gateFast']*f+self.p['gateSlow']*s+self.p['gateBias'],-20,20)))
        h=np.concatenate(([1.],g*f+(1-g)*s,f,s)).astype(np.float32)
        self.macs+=2*8*15+2*8+len(x)*25
        return h
    def predict(self,h,d):return np.clip(self.w[:d]@h,-8,8)
    def update(self,h,target,dt):
        lam=math.pow(.5,min(30,max(.01,dt))/21600);ph=self.P@h;den=lam+h@ph
        pred=self.predict(h,len(target));err=np.clip(target-pred,-8,8)
        self.w[:len(target)]=np.clip(self.w[:len(target)]+np.outer(err,ph/den)+
            (1-math.exp(-min(30,max(.01,dt))/86400))*(self.anchor[:len(target)]-self.w[:len(target)]),-8,8)
        self.P=(self.P-np.outer(ph,ph)/den)/lam
        diag=np.diag(self.P).copy();np.fill_diagonal(self.P,np.maximum(diag,1e-6))
        largest=float(np.max(np.diag(self.P)))
        if largest>1000:self.P*=1000/largest
        self.updates+=1;self.macs+=2*625+len(target)*50

def score(z):
    e=max(0,float(z)-3.5);return e/(e+6)

def replay(sensor,data,bundle,method,config):
    t,x,labels,events=data;_,d,tmin,tmax,_,_=SENSORS[sensor]
    ref=np.array(bundle['reference']);scale=np.array(bundle['scale'])
    predictor=Predictor(bundle);risk=0.;demand=.5;previous=None;last=0.;due=0.
    alarm=False;hits=0;level=0;last_alarm=0.;trace=[];switches=0;old_interval=None
    actual_sr=256;bandwidth=20;last_setting=0.;sr_changes=0
    for index,now in enumerate(t):
        if now+1e-8<due:continue
        z=(x[index]-ref)/scale;drift=float(np.max(np.abs(z)));dt=1. if previous is None else float(now-last)
        if method.startswith('fixed'):
            evidence=drift if method=='fixed_hysteresis' or previous is None else max(drift,float(np.max(np.abs(z-previous))))
            if evidence>=config['high']:hits+=1
            else:hits=0
            if hits>=config['confirm']:alarm=True;last_alarm=now
            elif evidence<config['high']*.6 and now-last_alarm>=config['hold']:alarm=False
            # Fixed 3-level threshold scheduler, independently of alarm state.
            gear_high=config.get('gear_high',config['high'])
            new_level=2 if evidence>=gear_high else 1 if evidence>=gear_high*.6 else 0
            if new_level>level:level=new_level
            elif evidence<gear_high*.6 and now-last_alarm>=config['hold']:level=new_level
            interval=[tmax,(tmin+tmax)/2,tmin][level]
            demand=level/2;risk=evidence
        else:
            pred_error=0.;step=0.
            if previous is not None:
                step=float(np.max(np.abs(z-previous)))
                if method=='dual_timescale':
                    h=predictor.project(previous,min(10,dt))
                    delta=predictor.predict(h,d);pred=np.clip(previous+delta,-8,8)
                    pred_error=float(np.max(np.abs(z-pred)))
                    if drift<=6 and pred_error<=6:predictor.update(h,z-previous,dt)
                else:pred_error=step # persistence residual is the non-neural ablation
            novelty=max(drift,pred_error)
            risk+=(1-math.exp(-min(30,dt)))*(score(novelty)-risk)
            target=max(score(novelty),score(step));tau=.25 if target>demand else 10
            demand+=(1-math.exp(-min(30,dt)/tau))*(target-demand)
            interval=int((tmin+(tmax-tmin)*(1-demand)**2)*1000)/1000
            alarm=risk>=config['threshold']
        if old_interval is not None and abs(interval-old_interval)>.001:switches+=1
        setting=0
        if sensor==0:
            frequency=float(x[index,6]);base=max(64,8*frequency);request=base*(1+demand)
            bands=[(64,.1,32),(128,1,64),(256,1,128),(512,2,256),(1000,4,512),(2000,8,1000),
                   (4000,16,2000),(8000,32,4000),(16000,64,8000),(32000,128,16000)]
            covering=[sr for sr,low,high in bands if low<=frequency*.5 and high>=frequency*1.5]
            preferred=[sr for sr in covering if sr>=base]
            candidate=min(preferred,key=lambda sr:abs(math.log(sr/max(request,base)))) if preferred else max(covering,default=actual_sr)
            if candidate!=actual_sr and now-last_setting>=1 and (candidate>actual_sr or now-last_setting>=30):
                if candidate<actual_sr:
                    candidate=max([sr for sr in covering if candidate<=sr<actual_sr],default=candidate)
                actual_sr=candidate;last_setting=now;sr_changes+=1
            setting=actual_sr
        elif sensor==2:
            candidate=98 if demand>=.7 else 5 if demand<=.25 else 5 if bandwidth==5 and demand<.4 else 98 if bandwidth==98 and demand>.55 else 20
            if candidate!=bandwidth and now-last_setting>=(3 if candidate>bandwidth else 60):
                bandwidth=candidate;last_setting=now;sr_changes+=1
            setting=bandwidth
        trace.append(dict(t=float(now),index=index,risk=float(risk),demand=float(demand),interval_s=interval,
            alarm=bool(alarm),value=float(x[index,0]),z_max=drift,setting_hz=setting))
        old_interval=interval;previous=z.copy();last=now;due=now+interval
    return trace,predictor

def metrics(data,trace,predictor):
    t,x,truth,events=data;prediction=np.zeros(len(t),bool)
    for i,row in enumerate(trace):
        end=trace[i+1]['index'] if i+1<len(trace) else len(t)
        prediction[row['index']:end]=row['alarm']
    tp=int(np.sum(prediction&truth));fp=int(np.sum(prediction&~truth));fn=int(np.sum(~prediction&truth));tn=int(np.sum(~prediction&~truth))
    precision=tp/(tp+fp) if tp+fp else 0;recall=tp/(tp+fn) if tp+fn else 0
    delay=[];hit=0;event_rows=[]
    for event in events:
        reads=[r['t'] for r in trace if event['start']<=r['t']<event['end'] and r['alarm']]
        latency=reads[0]-event['start'] if reads else None
        if latency is not None:hit+=1;delay.append(latency)
        event_rows.append(dict(**event,detected=latency is not None,latency_s=latency))
    normal_time=float(np.sum(~truth))*DT
    starts=prediction&~np.concatenate(([False],prediction[:-1]));fa=int(np.sum(starts&~truth))
    return dict(precision=precision,recall=recall,f1=2*precision*recall/(precision+recall) if precision+recall else 0,
        accuracy=(tp+tn)/len(t),event_recall=hit/len(events),false_alarms_per_hour=fa/(normal_time/3600),
        median_delay_s=float(np.median(delay)) if delay else None,detected_events=hit,events=len(events),
        reads=len(trace),reads_per_second=len(trace)/DURATION,interval_changes=sum(abs(a['interval_s']-b['interval_s'])>.001 for a,b in zip(trace,trace[1:])),
        alarm_state_changes=int(np.sum(prediction[1:]!=prediction[:-1])),mac_proxy=predictor.macs,
        setting_changes=sum(a['setting_hz']!=b['setting_hz'] for a,b in zip(trace,trace[1:])),
        mean_held_interval_s=float(np.mean([r['interval_s'] for r in trace])),
        event_details=event_rows,tp=tp,fp=fp,fn=fn,tn=tn)

def aggregate(metrics_):
    keys=['precision','recall','f1','accuracy','event_recall','false_alarms_per_hour','median_delay_s',
          'reads','reads_per_second','interval_changes','alarm_state_changes','mac_proxy','setting_changes']
    return {k:float(np.mean([m[k] for m in metrics_ if m[k] is not None])) if any(m[k] is not None for m in metrics_) else None for k in keys}

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    protocol={'evidence':'synthetic measurement-result-level simulation, NOT hardware validation',
       'dt_s':DT,'duration_s':DURATION,'train_seeds':[11,12],'normal_model_selection_seed':21,
       'controller_validation_seeds':[31,32],'test_seeds':[101,102,103,104,105],
       'methods':METHODS,'normalization':'same training-only median/MAD for all methods',
       'reporting_period_s':1,'baseline_tuning':'validation only: high=[2.5,3.5,4.5,5.5], confirm=[1,2], hold=[0,5]',
       'model_alarm_threshold_tuning':[.03,.06,.1,.15,.25],
       'no_predictor_ablation':'same controller, persistence delta=0 instead of neural predictor; no RLS',
       'limits':['No raw-waveform/SR filtering or Modbus/network fault model.','No measured energy values.',
           'MAC counts are operation proxies, not ESP32 power/timing.','No test-set retuning or deployment of synthetic weights.']}
    write_json(OUT/'protocol.json',protocol)
    rows=[];details=[];chosen={};prediction_parity=0.;data_cache={};trace_cache={}
    def get_data(sensor,seed):
        key=(sensor,seed)
        if key not in data_cache:data_cache[key]=signal(sensor,seed)
        return data_cache[key]
    def get_trace(sensor,seed,bundle,method,config):
        key=(sensor,seed,method)
        if method.startswith('fixed'):return replay(sensor,get_data(sensor,seed),bundle,method,config)
        if key not in trace_cache:trace_cache[key]=replay(sensor,get_data(sensor,seed),bundle,method,config)
        trace,predictor=trace_cache[key]
        return [dict(row,alarm=row['risk']>=config['threshold']) for row in trace],predictor
    for sensor in SENSORS:
        print('training sensor',sensor,flush=True);bundle=train_model(sensor)
        # Validate NumPy replay encoder against actual training forward function.
        p=Predictor(bundle);previous=np.arange(SENSORS[sensor][1],dtype=np.float32)/10
        h=p.project(previous,.5);fi=np.zeros(15);si=np.zeros(15);fi[:len(previous)]=si[:len(previous)]=previous/8;fi[14]=si[14]=.1
        expected,(_,_,_,h_expected)=trainer.forward(bundle['parameters'],fi,si)
        prediction_parity=max(prediction_parity,float(np.max(np.abs(h-np.array(h_expected)))))
        for method in METHODS:
            best=-1;selected=None
            configs=[dict(high=h,confirm=c,hold=hold) for h in [2.5,3.5,4.5,5.5] for c in [1,2] for hold in [0,5]] if method.startswith('fixed') else [dict(threshold=v) for v in [.03,.06,.1,.15,.25]]
            for config in configs:
                vals=[]
                for seed in (31,32):
                    data=get_data(sensor,seed);trace,pred=get_trace(sensor,seed,bundle,method,config);vals.append(metrics(data,trace,pred))
                summary=aggregate(vals);objective=summary['f1']
                if objective>best:best=objective;selected=config
            chosen[f'{sensor}:{method}']=selected
            for seed in (101,102,103,104,105):
                data=get_data(sensor,seed);trace,pred=get_trace(sensor,seed,bundle,method,selected);m=metrics(data,trace,pred)
                details.append(dict(sensor=sensor,method=method,seed=seed,**m))
                rows.append(dict(sensor=sensor,method=method,seed=seed,**{k:v for k,v in m.items() if k!='event_details'}))
                if seed==101:
                    with (OUT/f'trace_s{sensor}_{method}.csv').open('w',newline='',encoding='utf-8-sig') as f:
                        writer=csv.DictWriter(f,fieldnames=trace[0].keys());writer.writeheader();writer.writerows(trace)
            print('evaluated',sensor,method,flush=True)
        # Export exactly the same latent condition/labels used by all policies.
        t,x,labels,events=signal(sensor,101)
        with (OUT/f'condition_sensor{sensor}_seed101.csv').open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.writer(f);writer.writerow(['t_s','injected_anomaly']+[f'x{i}' for i in range(x.shape[1])]);writer.writerows([[a,int(b),*v] for a,b,v in zip(t,labels,x)])
    assert prediction_parity<1e-5
    write_json(OUT/'selected_validation_configs.json',chosen);write_json(OUT/'event_results.json',details)
    summary=[]
    for sensor in SENSORS:
        for method in METHODS:
            group=[r for r in rows if r['sensor']==sensor and r['method']==method]
            a=aggregate(group);a.update(sensor=sensor,method=method)
            for metric in ['f1','event_recall','reads']:
                values=np.array([r[metric] for r in group]);rng=np.random.default_rng(808)
                means=np.mean(rng.choice(values,(2000,len(values))),axis=1)
                a[metric+'_ci_low']=float(np.quantile(means,.025));a[metric+'_ci_high']=float(np.quantile(means,.975))
            summary.append(a)
    for name,records in [('metrics_runs.csv',rows),('metrics_summary.csv',summary)]:
        with (OUT/name).open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.DictWriter(f,fieldnames=records[0].keys());writer.writeheader();writer.writerows(records)
    write_json(OUT/'summary.json',dict(results=summary,training_encoder_parity_max_abs_error=prediction_parity,
        source_sha256={str(p.relative_to(PROJECT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [PROJECT/'include/LongTermPredictor.h',PROJECT/'include/LearnedSampling.h',PROJECT/'tools/train_monitor.py']},
        interpretation='seed-bootstrap intervals describe this synthetic generator only; not physical-confidence bounds'))
    print(json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
