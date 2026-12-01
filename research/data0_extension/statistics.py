"""Trajectory-level estimates; seeds are repetitions, not independent field samples."""
from common import *
from scipy.stats import wilcoxon
import csv,sys,platform,importlib.metadata

def summarize(rows,metric):
 by={}
 for r in rows:by.setdefault(r['scene_id'],[]).append(r[metric])
 ids=sorted(by);values=np.array([np.mean(by[k]) for k in ids]);rng=np.random.default_rng(20261030)
 boot=values[rng.integers(0,len(values),(10000,len(values)))].mean(1)
 return dict(mean=float(values.mean()),sd=float(values.std(ddof=1)),ci95=np.quantile(boot,[.025,.975]).tolist(),scenes=ids,scene_values=values.tolist(),repetitions=len(rows))

def contrast(a,b,metric):
 aa=summarize(a,metric);bb=summarize(b,metric);assert aa['scenes']==bb['scenes'];v=np.array(aa['scene_values'])-bb['scene_values'];rng=np.random.default_rng(741)
 ci=np.quantile(v[rng.integers(0,len(v),(10000,len(v)))].mean(1),[.025,.975]);p=float(wilcoxon(v,zero_method='wilcox').pvalue) if np.any(abs(v)>1e-12) else 1.
 return dict(mean_difference=float(v.mean()),ci95=ci.tolist(),wilcoxon_p=p,differences=v.tolist(),unit='scene mean across model seeds')

def main():
 tables={};contrasts={};v1=read(RESULTS/'replay_results.json')['results'];v2=read(RESULTS/'refined_results.json')['results']
 versions=[('v1',v1),('v2',v2)]
 if (RESULTS/'confirmatory_results.json').exists():versions.append(('holdout',read(RESULTS/'confirmatory_results.json')['results']))
 for version,allrows in versions:
  groups={}
  for row in allrows:
   key=f"{row['k']}|{row['policy']}|{row['ablation']}";groups.setdefault(key,[]).append(row)
  tables[version]={key:{met:summarize(rows,met) for met in ['normalized_mae','normalized_rmse','velocity_mae','distance_mae','inclination_mae','fault_f1','physical_retention','physical_window_observed','first_observation_delay_s','knowledge_forecast_rmse','knowledge_persistence_rmse','ms_per_step','received_scalar_values','new_prototypes']} for key,rows in groups.items()}
  main=[r for r in allrows if r['k']==6 and r['ablation']=='none'];full=[r for r in main if r['policy']=='Full']
  for pol in sorted(set(r['policy'] for r in main)):
   if pol!='Full':contrasts[version+'|Full-'+pol]=contrast(full,[r for r in main if r['policy']==pol],'normalized_mae')
 # Factorial interaction for the original protocol. Negative/zero interaction is retained.
 grouped={}
 for name,p,ab in [('00','RoundRobin','no_active_no_fusion'),('10','Full','no_fusion'),('01','RoundRobin','none'),('11','Full','none')]:
  a=[r for r in v1 if r['k']==6 and r['policy']==p and r['ablation']==ab];grouped[name]=np.array(summarize(a,'normalized_mae')['scene_values'])
 interaction=grouped['10']+grouped['01']-grouped['11']-grouped['00'];rng=np.random.default_rng(332);boot=interaction[rng.integers(0,10,(10000,10))].mean(1)
 tables['factorial']=dict(positive_definition='R10 + R01 - R11 - R00; positive means superadditive error reduction',mean=float(interaction.mean()),ci95=np.quantile(boot,[.025,.975]).tolist(),per_scene=interaction.tolist())
 if len(versions)>2:
  rr=versions[-1][1];g={}
  for name,pol,ab in [('00','RoundRobin','no_active_no_fusion'),('10','Full','no_fusion'),('01','RoundRobin','none'),('11','Full','none')]:g[name]=np.array(summarize([r for r in rr if r['k']==6 and r['policy']==pol and r['ablation']==ab],'normalized_mae')['scene_values'])
  interaction=g['10']+g['01']-g['11']-g['00'];boot=interaction[rng.integers(0,10,(10000,10))].mean(1)
  tables['holdout_factorial']=dict(mean=float(interaction.mean()),ci95=np.quantile(boot,[.025,.975]).tolist(),per_scene=interaction.tolist(),positive_definition='R10+R01-R11-R00')
 for name,file,metric,keys in [('fusion','fusion_results.json','normalized_mae',['method','modalities']),('quality','common_quality_results.json','f1',['method']),('knowledge','knowledge_results.json','rmse',['method']),('forecast','advanced/results.json','nmae',['method'])]:
  d=read(RESULTS/file);rows=d['forecast'] if name in ['knowledge','forecast'] else d['results'];groups={}
  for r in rows:groups.setdefault('|'.join(str(r[k]) for k in keys),[]).append(r)
  tables[name]={k:summarize(v,metric) for k,v in groups.items()}
 # Holm correction across all prespecified pairwise policy comparisons in each version.
 for version,_ in versions:
  items=[(k,v) for k,v in contrasts.items() if k.startswith(version+'|')];order=sorted(items,key=lambda t:t[1]['wilcoxon_p']);last=0
  for i,(k,v) in enumerate(order):last=max(last,min(1,(len(order)-i)*v['wilcoxon_p']));v['holm_p']=last
 write(RESULTS/'statistics.json',dict(tables=tables,contrasts=contrasts,protocol='independent trajectory n=10; model seeds averaged within scene; SD between scenes; percentile bootstrap 10000 resamples fixed seed; two-sided paired Wilcoxon plus Holm within version; development refinement reuses test and is not confirmatory blind inference'))
 rows=[]
 for v,_ in versions:
  for group,ms in tables[v].items():
   for metric,d in ms.items():rows.append(dict(version=v,group=group,metric=metric,mean=d['mean'],sd=d['sd'],ci_low=d['ci95'][0],ci_high=d['ci95'][1],trajectories=len(d['scenes']),repetitions=d['repetitions']))
 with (RESULTS/'summary_table.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 versions={p:importlib.metadata.version(p) for p in ['numpy','scipy','scikit-learn','matplotlib','torch','Pillow','threadpoolctl']}
 write(OUT/'runtime/environment.json',dict(python=sys.version,platform=platform.platform(),processor=platform.processor(),logical_processors=os.cpu_count(),versions=versions))
 (ROOT/'research/data0_extension/requirements.txt').write_text('\n'.join(k+'=='+v for k,v in versions.items())+'\n',encoding='utf-8')
 print('STATISTICS DONE',flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
