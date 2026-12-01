"""Common endpoints for CATCH and classical fault scores; original dense tests retained."""
from common import *
from sklearn.metrics import precision_recall_fscore_support,average_precision_score
import sys
import torch
import official_cores as official

def metric(y,p,s):
 pr,re,f,_=precision_recall_fscore_support(y,p,average='binary',zero_division=0)
 return dict(precision=float(pr),recall=float(re),f1=float(f),average_precision=float(average_precision_score(y,s)))

def main():
 torch.set_num_threads(2);final='--confirmatory' in sys.argv;test_split='confirmatory_test' if final else 'test'
 rows=[];thresholds={}
 for method,grid in [('Hampel',[2,3,4,5,7,10]),('PCA',[1.5,2,3,4,5]),('IsolationForest',[.45,.5,.55,.6,.65]),('Consistency',[2,3,4,5,7])]:
  candidates=[]
  for th in grid:
   scores=[]
   for row in scenes('validation'):
    with np.load(RESULTS/f'quality_endpoints_{row["scene_id"]}.npz') as a:
     s=a[method];p=(s>th)|(a['stuck'] if method in ['Hampel','Consistency'] else False);valid=a['mask'];scores.append(metric(a['labels'][valid],p[valid],s[valid])['f1'])
   candidates.append((np.mean(scores),th))
  th=max(candidates)[1];thresholds[method]=th
  for row in scenes(test_split):
   with np.load(RESULTS/f'quality_endpoints_{row["scene_id"]}.npz') as a:
    s=a[method];p=(s>th)|(a['stuck'] if method in ['Hampel','Consistency'] else False);valid=a['mask'];rows.append(dict(method=method,scene_id=row['scene_id'],seed=0,**metric(a['labels'][valid],p[valid],s[valid])))
 with np.load(RESULTS/'model_11.npz') as a:center=a['center'];scale=a['scale']
 vf=[];vl=[];vm=[];vid=[]
 for row in scenes('validation'):
  a=load_scene(row);obs=np.nan_to_num((flatten(a['observed'])-center)/scale);ends=np.arange(24,5759,24)
  vf.extend(obs[t-23:t+1] for t in ends);vl.extend((flatten(a['fault_kind'])>0)[ends]);vm.extend(flatten(a['mask'])[ends]);vid.extend([row['scene_id']]*len(ends))
 vf=np.array(vf,np.float32);vl=np.array(vl);vm=np.array(vm);vid=np.array(vid)
 for seed in [11,23,37]:
  model=official.CATCHModel(official.catchconfig());model.load_state_dict(torch.load(RESULTS/f'advanced/catch_{seed}.pt',weights_only=True));model.eval();scores=[];torch.manual_seed(1926)
  with torch.no_grad():
   for i in range(0,len(vf),128):
    x=torch.tensor(vf[i:i+128]);p,_,_=model(x);scores.append(((p[:,-1]-x[:,-1])**2).numpy())
  vs=np.concatenate(scores);grid=np.quantile(vs[vm],[.7,.8,.9,.95,.975,.99,.995]);candidates=[]
  for th in grid:
   values=[]
   for sid in np.unique(vid):
    pick=vid==sid;mask=vm[pick];values.append(metric(vl[pick][mask],(vs[pick]>th)[mask],vs[pick][mask])['f1'])
   candidates.append((np.mean(values),float(th)))
  th=max(candidates)[1];thresholds[f'CATCH_{seed}']=th
  with np.load(RESULTS/f'{"advanced_confirmatory" if final else "advanced"}/quality_{seed}.npz') as a:
   for sid in np.unique(a['scene_id']):
    pick=a['scene_id']==sid;mask=a['mask'][pick];s=a['score'][pick];rows.append(dict(method='CATCH任务适配',scene_id=int(sid),seed=seed,**metric(a['labels'][pick][mask],(s>th)[mask],s[mask])))
 write(RESULTS/('confirmatory_common_quality_results.json' if final else 'common_quality_results.json'),dict(results=rows,thresholds=thresholds,protocol='all methods use identical stride-24 endpoints, cells and valid masks; all thresholds maximize macro-scene validation F1; CATCH has 24-point learned windows; no point adjustment; AUPRC is threshold-free'))

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
