from common import *
import hashlib
cfg=read(DATA/'generation_config.json');cfg['fault_amplitude']='2 to 6 observation-noise standard deviations; separate from physical response amplitude';write(DATA/'generation_config.json',cfg)
m=read(DATA/'manifest.json');m['configuration_sha256']=hashlib.sha256((DATA/'generation_config.json').read_bytes()).hexdigest();write(DATA/'manifest.json',m)
with np.load(RESULTS/'refined_trace_26_11_6_Full_none.npz') as d:
 row=next(r for r in scenes('test') if r['scene_id']==26);a=load_scene(row);raw=flatten(a['observed'])[24:];valid=d['revealed'];flag=d['flags'];view=np.where(valid&~flag,raw,np.nan)
 np.savez_compressed(RESULTS/'quality_analysis_view_example.npz',analysis_view=view,original_received=raw,queried_valid=valid,quarantine_flag=flag,source_minutes=np.arange(24,5760),physical_event=d['physical_event'])
write(RESULTS/'quality_view_schema.json',dict(source='scene_26.npz and refined_trace_26_11_6_Full_none.npz',rule='analysis_view retains queried valid unflagged observations; originals are preserved separately; the online estimator uses continuous reliability weights rather than deleting all flagged signals',meaning='quarantine is a data-quality decision, not a structural damage label'))
print('METADATA AND QUALITY VIEW SAVED')
