"""Validation-only residual calibration and stable causal linear baseline."""
from pathlib import Path
import json,sys
import numpy as np
from sklearn.linear_model import Ridge
OUT=Path(__file__).resolve().parent;E=OUT/'experiments';sys.path.insert(0,str(OUT))
import run_models as r
def feat(x):
 x=x.numpy().astype(np.float64);return np.concatenate([(x[:,-1]-x[:,-k])/(k-1) for k in [2,4,8,16]],axis=1)
tr,va,te=map(feat,[r.TR,r.VA,r.TE]);ty=(r.TY-r.TR[:,-1]).numpy().astype(np.float64);vy=r.VY.numpy();ey=r.EY.numpy();vlast=r.VA[:,-1].numpy();tlast=r.TE[:,-1].numpy()
best=None
for alpha in [.1,1,10]:
 model=Ridge(alpha=alpha,solver='svd').fit(tr,ty);pv=vlast+model.predict(va);score=float(abs(pv-vy).mean())
 if best is None or score<best[0]:best=(score,alpha,model,pv)
_,alpha,model,pv=best;pt=tlast+model.predict(te)
np.savez_compressed(E/'ridge_residual.npz',test=pt,validation=pv,test_ends=r.tei)
from joblib import dump
dump(model,E/'ridge_residual.joblib')
step=np.maximum(np.quantile(abs(np.diff(r.Z[:2875],axis=0)),.995,axis=0)*3,.01)
cal=[]
for seed in [11,23,37]:
 d=np.load(E/f'timefilter_{seed}/predictions.npz');tp=d['test'];vp=d['validation'];bv=vlast+(r.VA[:,-1]-r.VA[:,-4]).numpy()/3;bt=tlast+(r.TE[:,-1]-r.TE[:,-4]).numpy()/3
 # Base predictor chosen per channel between persistence and local trend on validation only.
 use=np.mean(abs(bv-vy),axis=0)<np.mean(abs(vlast-vy),axis=0);basev=np.where(use,bv,vlast);baset=np.where(use,bt,tlast)
 alphas=np.array([0,.25,.5,.75,1.]);loss=np.stack([np.mean(abs(basev+a*(vp-basev)-vy),axis=0) for a in alphas])
 weights=alphas[loss.argmin(axis=0)];pred=baset+weights*(tp-baset)
 np.savez_compressed(E/f'fusion_{seed}.npz',test=pred,validation=basev+weights*(vp-basev),test_ends=r.tei)
 cal.append(dict(seed=seed,alpha=weights.tolist(),use_trend=use.tolist(),step_bound=step.tolist(),normalized_mae=float(abs(pred-ey).mean())))
(E/'forecast_calibration.json').write_text(json.dumps(dict(ridge_residual_alpha=alpha,calibrations=cal,selection='validation only; forecast then frozen for test; no SOTA superiority claim'),indent=2),encoding='utf-8')
print('CALIBRATION',[(c['seed'],c['normalized_mae'],int(np.count_nonzero(c['alpha']))) for c in cal], 'ridge residual MAE',float(abs(pt-ey).mean()))
