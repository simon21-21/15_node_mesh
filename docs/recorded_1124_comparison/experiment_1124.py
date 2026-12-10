"""Exploratory training on historical recordings; no invented SR metadata or fault labels."""
from pathlib import Path
import csv,json,hashlib,math,os,sys,time
import numpy as np
import audit_recordings as audit
ROOT=Path(__file__).resolve().parent;PROJECT=audit.PROJECT;OUT=ROOT/'results';MODELS=ROOT/'models'
sys.path.insert(0,str(PROJECT/'tools'))
import deep_monitor as net
import train_monitor as trainer

METHODS=['fixed_direct','baseline_same_controller','persistence','shallow','no_attention','deep_frozen','deep_online']
SPECS={'tilt':dict(sensor=2,dimensions=2,fields=['roll_deg','pitch_deg'],floors=[.02,.02],mask=4),
       'vibration6':dict(sensor=0,dimensions=6,fields=['vel_x_mm_s','vel_y_mm_s','vel_z_mm_s','disp_x_um','disp_y_um','disp_z_um'],floors=[.02]*3+[1]*3,mask=1),
       'distance':dict(sensor=1,dimensions=1,fields=['distance_mm'],floors=[1.],mask=2)}
def write_json(path,obj):trainer.atomic_json(path,obj)
def save_csv(path,rows):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
def key(path,node,boot):return f'{path.stem}_n{node}_b{boot}'
def load():
    recordings={}
    for path,node,boot,rows in audit.groups():
        recordings[key(path,node,boot)]=dict(path=path,node=node,boot=boot,rows=rows)
    return recordings
def clean(recording,kind):
    spec=SPECS[kind];records=[];removed={};last=None
    for r in recording['rows']:
        reason=None
        if int(r['valid_mask'])&spec['mask']!=spec['mask']:reason='valid_mask_missing'
        values=np.asarray([audit.number(r,f) for f in spec['fields']],np.float32)
        if not np.all(np.isfinite(values)):reason='non_finite'
        if kind=='distance' and not 0<values[0]<1e8:reason='invalid_distance_sentinel_or_range'
        t=audit.number(r,'sample_uptime_ms')/1000
        if last is not None and t<=last:reason='duplicate_or_nonmonotone_time'
        if reason:removed[reason]=removed.get(reason,0)+1;continue
        records.append(dict(t=t,x=values,pc=r['pc_time_iso'],line=int(r['__line__'])));last=t
    return records,removed
def calibration(records,kind):
    if len(records)<64:raise ValueError('Need 64 valid calibration records')
    values=np.stack([r['x'] for r in records[:64]]);reference=np.median(values,axis=0)
    scale=np.maximum(SPECS[kind]['floors'],np.median(np.abs(values-reference),axis=0)/.6745).astype(np.float32)
    increments=np.diff(values,axis=0);center=np.median(increments,axis=0)
    noise=np.maximum(SPECS[kind]['floors'],np.median(np.abs(increments-center),axis=0)/(.6745*math.sqrt(2)))
    drift=float(np.max(np.abs(np.median(values[:32],axis=0)-np.median(values[32:],axis=0))/noise))
    z=np.abs(values-reference)/scale
    return reference,scale,dict(reference=reference.tolist(),scale=scale.tolist(),half_drift_z=drift,
        stationary_half_window=drift<=3.5,spikes_gt6=int(np.sum(np.max(z,axis=1)>6)),
        calibration_start_pc=records[0]['pc'],calibration_end_pc=records[63]['pc'])
def arrays(records,reference,scale,start,end,warmup):
    hist=net.History();previous=None;trend=None;last=0;items=[]
    for index in range(start,end):
        r=records[index];z=(r['x']-reference)/scale
        if previous is None:previous=z;trend=np.zeros_like(z);last=r['t'];hist.push(z,trend,1);continue
        dt=r['t']-last
        if not .01<=dt<=10:
            hist.reset();previous=z;trend=np.zeros_like(z);last=r['t'];hist.push(z,trend,min(30,max(.01,dt)));continue
        window,count=hist.push(previous,trend,dt)
        if index>=start+warmup and count>=8:items.append((window.copy(),count,(z-previous).copy(),previous.copy(),index))
        trend=np.clip((z-previous)/dt,-8,8);previous=z;last=r['t']
    if len(items)<8:raise ValueError('Too few nonoverlapping examples for research split')
    return (np.stack([r[0] for r in items]),np.array([r[1] for r in items],np.int64),np.stack([r[2] for r in items]),np.stack([r[3] for r in items])),[r[4] for r in items]
def g(z):
    e=max(0,float(z)-3.5);return e/(e+6)
def replay(records,reference,scale,bundles,method,start,end):
    d=len(reference);bundle=bundles['deep' if method in ('deep_frozen','deep_online') else method] if method in ('shallow','no_attention','deep_frozen','deep_online') else None
    runtime=net.Runtime(bundle) if bundle else None
    predscale=np.asarray(bundle['prediction_scale'] if bundle else bundles['persistence_scale'])
    previous=None;trend=np.zeros(d,np.float32);last=0.;risk=0.;demand=.5;trace=[]
    for index in range(start,end):
        r=records[index];z=(r['x']-reference)/scale;dt=1. if previous is None else min(30,r['t']-last)
        if dt<=0:continue
        baseline=float(np.max(np.abs(z)));error=0.;raw_error=None;prediction=None;updated=False
        if dt>10:
            previous=None;trend[:]=0
            if runtime:runtime.history.reset()
        if runtime:
            prior=z if previous is None else previous;h=runtime.project(prior,trend,dt)
            if previous is not None and runtime.history.count>=8:
                prediction=np.clip(previous+runtime.predict(h,d),-8,8);raw_error=z-prediction
                error=float(np.max(np.abs(raw_error)/predscale))
                if method=='deep_online' and baseline<=6 and np.max(np.abs(raw_error))<=6 and error<=3.5:
                    runtime.update(h,z-previous,dt);updated=True
        elif method=='persistence' and previous is not None:
            prediction=np.clip(previous,-8,8);raw_error=z-prediction;error=float(np.max(np.abs(raw_error)/predscale))
        novelty=max(baseline,error);risk+=(1-math.exp(-dt))*(g(novelty)-risk)
        step=0 if previous is None else float(np.max(np.abs(z-previous)));target=max(g(novelty),g(step))
        demand+=(1-math.exp(-dt/(.25 if target>demand else 10)))*(target-demand)
        trace.append(dict(index=index,csv_line=r['line'],t=r['t'],relative_s=r['t']-records[0]['t'],pc_time_iso=r['pc'],
            baseline_z=baseline,prediction_z=error,risk=risk,demand=demand,alarm_shared=risk>=.03,
            raw_prediction_mae=float(np.mean(np.abs(raw_error))) if raw_error is not None else None,
            online_updated=updated,history=runtime.history.count if runtime else 0,
            **{f'value{i}':float(v) for i,v in enumerate(r['x'])}))
        trend=np.zeros(d,np.float32) if previous is None else np.clip((z-previous)/dt,-8,8)
        previous=z.copy();last=r['t']
    return trace
def summarize(trace,method,threshold_z,threshold_risk):
    alarms=np.array([r['baseline_z']>threshold_z if method=='fixed_direct' else r['risk']>=threshold_risk for r in trace])
    starts=alarms&~np.r_[False,alarms[:-1]]
    errors=[r['raw_prediction_mae'] for r in trace if r['raw_prediction_mae'] is not None]
    return dict(observations=len(trace),alarm_fraction=float(alarms.mean()),alarm_starts=int(starts.sum()),
        max_risk=max(r['risk'] for r in trace),prediction_mae=float(np.mean(errors)) if errors else None,
        online_updates=sum(r['online_updated'] for r in trace),threshold_z=threshold_z,threshold_risk=threshold_risk)

def main():
    OUT.mkdir(parents=True,exist_ok=True);MODELS.mkdir(exist_ok=True);recordings=load()
    primary='sensor_mesh_20261124_154616_n4_b1';distance='sensor_mesh_20261123_152738_n13_b1'
    plan=dict(status='exploratory real-recording replay; no verified fault ground truth; not approved for deployment',
        primary_recording=primary,distance_recording=distance,calibration='first64 valid CSV observations, not proven original MCU calibration frames',
        splits=dict(tilt=dict(calibration=[0,64],train=[64,192],validation=[256,384],test_start=392,
            raw_blocks=dict(train=[0,192],validation=[192,384],test='384:end'),train_validation_warmup=64,test_warmup=8),
            vibration6='same indices as tilt, six V/D channels; frequency excluded because no trustworthy SR/amplitude validation',
            distance=dict(calibration=[0,64],raw_train=[64,96],raw_validation=[96,128],test_start=128,test_end='last cleaned observation',warmup_each_block=8,
                limitation='only24 training/24 normal-validation transitions; exploratory data-scarce case')),
        methods=METHODS,epochs=40,lr=.001,seeds=[17,29,43],
        labels='No P/R/F1, accuracy or claimed fault detection rates without independent annotation. Candidate physical changes listed separately.',
        thresholds=dict(shared=dict(normal_z=3.5,risk=.03),calibrated='per-method normal-validation 99th percentile with engineering floors3.5/.03'),
        no_recalibration_after_anomalies=True,no_interpolation_of_missing_readings=True,
        dataset_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(audit.DATA.glob('*.csv'))})
    write_json(OUT/'split_plan.json',plan)
    metrics=[];model_records=[];coverage=[];splits=[];thresholds={}
    external=[k for k in recordings if k.startswith('sensor_mesh_20261124_') and k!=primary and len(recordings[k]['rows'])>=64]
    for kind in ['tilt','vibration6','distance']:
        rec=recordings[distance if kind=='distance' else primary];records,removed=clean(rec,kind)
        reference,scale,cal=calibration(records,kind)
        blocks=[(64,96,8),(96,128,8)] if kind=='distance' else [(0,192,64),(192,384,64)]
        train,train_ids=arrays(records,reference,scale,*blocks[0]);val,val_ids=arrays(records,reference,scale,*blocks[1])
        base=dict(kind=kind,recording=distance if kind=='distance' else primary,calibration=cal,removed=removed,
            train_targets=[min(train_ids),max(train_ids)],validation_targets=[min(val_ids),max(val_ids)],
            train_raw=[blocks[0][0],blocks[0][1]-1],validation_raw=[blocks[1][0],blocks[1][1]-1],
            train_windows=len(train_ids),validation_windows=len(val_ids),clean_observations=len(records),
            test_context_start=128 if kind=='distance' else 384,test_score_start=128 if kind=='distance' else 392,
            test_score_end=len(records)-1,
            train_pc=[records[min(train_ids)]['pc'],records[max(train_ids)]['pc']],validation_pc=[records[min(val_ids)]['pc'],records[max(val_ids)]['pc']])
        splits.append(base);d=len(reference)
        for seed in [17,29,43]:
            bundles={};persistence_scale=np.maximum(.25,np.quantile(np.abs(val[2]),.995,axis=0)/3.5).astype(np.float32)
            for name,attention,depth in [('deep',True,4),('no_attention',False,4),('shallow',False,0)]:
                model,history,epochs=trainer.fit_arrays(train,val,d,epochs=40,lr=.001,seed=seed,attention=attention,blocks=depth,
                    checkpoint=MODELS/f'{kind}_{name}_seed{seed}.checkpoint.pt',identity=dict(recording=base['recording'],kind=kind,split=base,seed=seed))
                params=net.parameters(model)
                initial=net.parameters(net.DeepMonitor(seed=seed,attention=attention,blocks=depth))
                changed=int(sum(abs(a-b)>1e-8 for a,b in zip(np.asarray(params['stem']).ravel(),np.asarray(initial['stem']).ravel())))
                bundle=dict(schema='recorded1124_research_v1',network_schema=net.SCHEMA,node=rec['node'],sensor=SPECS[kind]['sensor'],dimensions=d,
                    reference=reference.tolist(),scale=scale.tolist(),prediction_scale=trainer.calibration(model,val,d),parameters=params,
                    synthetic=False,deployment_approved=False,metadata_quality='no SR/MODE/DRM sidecar, packet-level timestamps, no independently verified normal/fault labels',
                    input_variant=kind,seed=seed,epochs=epochs,history=history,validation=trainer.evaluate(model,val,d),
                    changed_stem_parameters=changed,split=base,dataset_sha256=plan['dataset_sha256'])
                bundle['tag']=trainer.tag(bundle);write_json(MODELS/f'{kind}_{name}_seed{seed}.json',bundle);bundles[name]=bundle
                model_records.append(dict(kind=kind,architecture=name,seed=seed,**bundle['validation'],changed_stem_parameters=changed))
                print('trained',kind,name,seed,'train/val',len(train_ids),len(val_ids),'MAE',bundle['validation']['normalized_delta_mae'],'changed stem',changed,flush=True)
            bundles['persistence_scale']=persistence_scale
            # Normal validation alone sets thresholds; no later change labels used.
            for method in METHODS:
                validation_trace=replay(records,reference,scale,bundles,method,blocks[1][0],blocks[1][1])
                validation_trace=[r for r in validation_trace if r['index'] in set(val_ids)]
                threshold_z=max(3.5,float(np.quantile([r['baseline_z'] for r in validation_trace],.99)))
                threshold_risk=max(.03,float(np.quantile([r['risk'] for r in validation_trace],.99)))
                thresholds[f'{kind}:{seed}:{method}']=dict(z=threshold_z,risk=threshold_risk)
                selected_summary=summarize(validation_trace,method,threshold_z,threshold_risk)
                metrics.append(dict(kind=kind,seed=seed,method=method,recording=base['recording'],partition='normal_validation',protocol='normal_calibrated',**selected_summary))
            cases=[(base['recording'],records,reference,scale,128 if kind=='distance' else 384,128 if kind=='distance' else 392)]
            if kind!='distance':
                for name in external:
                    values,_=clean(recordings[name],kind)
                    if len(values)<72:continue
                    ref,sc,qc=calibration(values,kind)
                    cases.append((name,values,ref,sc,0,64))
            for name,values,ref,sc,context_start,score_start in cases:
                traces={}
                for method in METHODS:
                    trace=replay(values,ref,sc,bundles,method,context_start,len(values));trace=[r for r in trace if r['index']>=score_start];traces[method]=trace
                    limits=thresholds[f'{kind}:{seed}:{method}']
                    for protocol in ['shared','normal_calibrated']:
                        z=.0+3.5 if protocol=='shared' else limits['z'];risk=.03 if protocol=='shared' else limits['risk']
                        metrics.append(dict(kind=kind,seed=seed,method=method,recording=name,partition='test_recorded_no_fault_labels',protocol=protocol,**summarize(trace,method,z,risk)))
                    if seed==17:
                        exported=[dict(r,alarm_shared=r['baseline_z']>3.5 if method=='fixed_direct' else r['risk']>=.03,
                            alarm_calibrated=r['baseline_z']>limits['z'] if method=='fixed_direct' else r['risk']>=limits['risk']) for r in trace]
                        save_csv(OUT/f'trace_{kind}_{name}_{method}.csv',exported)
                baseline=traces['baseline_same_controller']
                for method in ['persistence','shallow','no_attention','deep_frozen','deep_online']:
                    assert all(n['risk']+1e-7>=b['risk'] for n,b in zip(traces[method],baseline)),'same-control max(B,E) monotonicity failed'
            print('tested',kind,seed,flush=True)
    save_csv(OUT/'metrics_runs.csv',metrics);save_csv(OUT/'normal_prediction_metrics.csv',model_records)
    write_json(OUT/'actual_splits.json',splits);write_json(OUT/'selected_thresholds.json',thresholds)
    write_json(OUT/'summary.json',dict(status='completed',models=len(model_records),result_rows=len(metrics),
        source_sha256={str(p.relative_to(PROJECT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [PROJECT/'tools/deep_monitor.py',PROJECT/'tools/train_monitor.py']},
        no_fault_classification_metrics=True,shared_controller_monotonicity='checked on every held-out trace'))
    print('COMPLETE',len(model_records),'models',len(metrics),'result rows',flush=True)
if __name__=='__main__':main()
