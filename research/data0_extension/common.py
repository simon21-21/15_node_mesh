
"""Shared contracts for the new study. Only this output tree is writable."""
from pathlib import Path
import json,os
import numpy as np
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/final_study_20261030';DATA=OUT/'data';RESULTS=OUT/'results';RESULTS.mkdir(exist_ok=True)
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):
 Path(p).parent.mkdir(parents=True,exist_ok=True);Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False,default=lambda x:x.item() if hasattr(x,'item') else str(x)),encoding='utf-8')
SCHEMA=read(DATA/'schema.json');CHANNELS=SCHEMA['channels'];FIXED=read(DATA/'generation_config.json')['fixed_ids'];OWNER=np.array([FIXED.index(c['node_id']) for c in CHANNELS]);MOD=np.array([['velocity','distance','inclination','temperature','humidity'].index(c['modality']) for c in CHANNELS]);NODE=np.array([c['node_id']-1 for c in CHANNELS]);C=len(CHANNELS)
REGION=np.array([SCHEMA['nodes'][n-1]['region'] for n in FIXED]);CAP=np.array(SCHEMA['capability'],bool)
SCALES=np.array([.10,3.,.05,2.,5.]);TARGET_SCALE=np.tile([.10,3.,.05],12);TRMOD=np.tile(np.arange(3),12)
MANIFEST=read(DATA/'manifest.json')
def flatten(a):return a[:,NODE,MOD]
def target(a):return a[:,np.array(FIXED)-1,:3].reshape(len(a),36)
def scenes(split):return [r for r in MANIFEST['scenes'] if r['split']==split]
def load_scene(row):
 with np.load(DATA/row['file']) as a:return {k:a[k] for k in a.files}
def region_values(y):
 z=np.empty((len(y),3,3))
 for r in range(3):
  for m in range(3):
   ix=np.array([3*i+m for i in range(12) if REGION[i]==r]);z[:,r,m]=y[:,ix].mean(1)
 return z.reshape(len(y),9)
def lag_features(g,t):
 vals=[]
 for lag in [0,1,5,30]:
  vals.extend(g[max(0,t-lag)])
 return np.r_[1,vals]
def metrics(pred,truth):
 err=(pred-truth)/TARGET_SCALE
 d=dict(normalized_mae=float(np.mean(abs(err))),normalized_rmse=float(np.sqrt(np.mean(err**2))))
 for m,name in enumerate(['velocity','distance','inclination']):
  e=(pred-truth)[:,m::3];d[name+'_mae']=float(np.mean(abs(e)));d[name+'_rmse']=float(np.sqrt(np.mean(e**2)))
 return d
