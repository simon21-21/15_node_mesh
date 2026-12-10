"""Post-training provenance, data richness and candidate-change review; no fault truth."""
from pathlib import Path
import csv,json,hashlib
import numpy as np
import experiment_1124 as e
ROOT=e.ROOT;OUT=e.OUT
def main():
    recordings=e.load();splits=json.loads((OUT/'actual_splits.json').read_text(encoding='utf-8'))
    plan=json.loads((OUT/'split_plan.json').read_text(encoding='utf-8'))
    plan['splits']['distance'].pop('test',None)
    plan['splits']['distance'].update(test_start=128,test_end='last cleaned observation')
    e.write_json(OUT/'split_plan.json',plan)
    richness=[];review=[]
    for spec in splits:
        kind=spec['kind'];records,_=e.clean(recordings[spec['recording']],kind);ref=np.array(spec['calibration']['reference'],np.float32);scale=np.array(spec['calibration']['scale'],np.float32)
        raw_start,raw_end=spec['train_raw'];warmup=8 if kind=='distance' else 64
        train,ids=e.arrays(records,ref,scale,raw_start,raw_end+1,warmup)
        richness.append(dict(kind=kind,train_targets=len(ids),absolute_delta_mean=float(np.mean(np.abs(train[2]))),
            zero_delta_fraction=float(np.mean(np.max(np.abs(train[2]),axis=1)==0)),delta_std=np.std(train[2],axis=0).tolist(),
            sensor_value_unique=[len(np.unique(np.stack([r['x'] for r in records[raw_start:raw_end+1]])[:,i])) for i in range(len(ref))]))
    # Candidates are defined from raw signal inspection, never model outputs.
    candidates=[('sensor_mesh_20261124_154616_n4_b1','tilt',465,495,'约15°姿态开始抬升，随后变化至约25°、13°和7.5°'),
        ('sensor_mesh_20261124_154616_n4_b1','vibration6',430,460,'三轴振速/位移出现一组短脉冲，是否为敲击需回忆确认'),
        ('sensor_mesh_20261124_160655_n4_b0','tilt',155,195,'Roll从约6.5°持续变化至约10.8°'),
        ('sensor_mesh_20261124_160655_n4_b2','vibration6',185,235,'三轴振动从近零显著抬升；单位和量程未核实'),
        ('sensor_mesh_20261124_160655_n4_b2','tilt',270,295,'Roll由约179.5°变化至约−100°，可能跨角度范围'),
        ('sensor_mesh_20261123_152738_n13_b1','distance',125,155,'距离约216mm短时升至约260mm后回落'),
        ('sensor_mesh_20261123_152738_n13_b1','distance',210,235,'距离约216–217mm升至约230mm并保持')]
    for name,kind,start,end,description in candidates:
        records,_=e.clean(recordings[name],kind);t=np.array([r['t']-records[0]['t'] for r in records]);idx=np.where((t>=start)&(t<=end))[0]
        if not len(idx):continue
        review.append(dict(recording=name,sensor=kind,start_relative_s=start,end_relative_s=end,
            first_pc_time=records[idx[0]]['pc'],last_pc_time=records[idx[-1]]['pc'],
            candidate_change=description,confirmed_label='',confirmed_operation_start='',confirmed_operation_end='',
            provenance='raw_signal_review_candidate_only_not_ground_truth'))
    e.save_csv(OUT/'annotations_to_review.csv',review);e.write_json(OUT/'training_signal_richness.json',richness)
    with (OUT/'normal_prediction_metrics.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    means=[]
    for kind in e.SPECS:
        group=[r for r in rows if r['kind']==kind]
        for architecture in ['deep','no_attention','shallow']:
            selected=[r for r in group if r['architecture']==architecture]
            means.append(dict(kind=kind,architecture=architecture,normal_validation_mae=float(np.mean([float(r['normalized_delta_mae']) for r in selected])),
                min_mae=min(float(r['normalized_delta_mae']) for r in selected),max_mae=max(float(r['normalized_delta_mae']) for r in selected),
                persistence_mae=float(np.mean([float(r['persistence_mae']) for r in selected]))))
    e.save_csv(OUT/'normal_prediction_summary.csv',means)
    e.write_json(OUT/'artifact_provenance.json',dict(
        input_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(e.audit.DATA.glob('*.csv'))},
        experiment_source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'audit_recordings.py',ROOT/'experiment_1124.py',ROOT/'analyze_results.py']},
        production_model_weights_modified=False,synthetic_training_data_used=False,
        official_loader_bypassed_explicitly='Historical CSV lacks SR/MODE/DRM status sidecar. Research adapter only; different model schema prevents standard deployment export.',
        fault_ground_truth='exact intervention boundaries not independently timestamped',
        user_confirmation=dict(files=['sensor_mesh_20261124_154616.csv','sensor_mesh_20261124_160655.csv'],
            statement='可以确认先正常、后施加异常，但具体时间记不清',scope='normal-then-intervention order only; does not verify every first64 record or 11/23 distance experiment'),
        original_MCU_64_frame_calibration='not_reconstructable_from_gateway_csv'))
    print(json.dumps(dict(richness=richness,summary=means),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
