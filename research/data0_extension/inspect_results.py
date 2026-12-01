from common import *
import sys,collections
sys.stdout.reconfigure(encoding='utf-8')
r=read(RESULTS/'replay_results.json')['results']
print('ABLATIONS')
for ab in sorted(set(x['ablation'] for x in r)):
 a=[x for x in r if x['ablation']==ab and x['k']==6 and (x['policy']=='Full' or ab=='no_active_no_fusion')]
 print(ab,len(a),{q:round(np.mean([x[q] for x in a]),6) for q in ['normalized_mae','knowledge_forecast_rmse','physical_retention','new_prototypes']})
for fname in ['fusion_results.json','quality_results.json']:
 a=read(RESULTS/fname)['results'];print(fname)
 for method in sorted(set(x['method'] for x in a)):
  b=[x for x in a if x['method']==method and x.get('modalities','三模态')=='三模态']
  print(method,len(b),{key:round(np.mean([x[key] for x in b]),5) for key in ['normalized_mae','f1','physical_retention'] if b and key in b[0]})
a=read(RESULTS/'advanced/results.json');print('ADV',len(a['forecast']),len(a['quality']),a['seconds'])
for task in ['forecast','quality']:
 for met in sorted(set(x['method'] for x in a[task])):
  b=[x for x in a[task] if x['method']==met];print(task,met,len(b),{q:np.mean([x[q] for x in b]) for q in ['nmae','f1','average_precision'] if q in b[0]})
print('CODEC',read(RESULTS/'codec_results.json')['results'][0])
print('MODEL',read(RESULTS/'model_11.json'))
print('MANIFEST',str(MANIFEST)[:3000]);print('SCHEMA',str(SCHEMA)[:2500])
