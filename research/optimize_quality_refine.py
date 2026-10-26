"""Calibration-only blending and threshold selection for quality experts."""
from __future__ import annotations

import shutil
import joblib
import numpy as np
from threadpoolctl import threadpool_limits

from .common import ART,write_json,read_json
from .dataset import Windows
from .quality import examples as old_examples,_scores
from .optimize import DEST,acceptance
from .optimize_quality import examples,KINDS


def run():
    old=joblib.load(ART/'processing/temporal_quality.joblib')
    new=joblib.load(DEST/'quality.joblib')
    records={}
    with threadpool_limits(2):
        for split,seed in [(2,772),(3,773)]:
            ds=Windows(split); ex,audit=examples(ds,seed); ox=old_examples(ds,seed)
            records[split]=[(kind,yy,new['model'].predict_proba(xx)[:,1],
                old['model'].predict_proba(oo[1])[:,1]) for (kind,xx,yy),oo in zip(ex,ox)]
        cal=records[2]; original={kind:_scores(y,op,old['threshold']) for kind,y,p,op in cal}
        original['clean']['flag_rate']=float((cal[0][3]>old['threshold']).mean())
        grid=[]
        for alpha in [0.,.25,.5,.75,1.]:
            for threshold in np.r_[np.arange(.5,.99,.025),.99,.995,.999]:
                scores={k:_scores(y,alpha*op+(1-alpha)*p,threshold) for k,y,p,op in cal}
                fpr=float((alpha*cal[0][3]+(1-alpha)*cal[0][2]>threshold).mean())
                # Precision protection and low false alerts are fixed calibration
                # goals; no threshold is chosen using the test outcomes.
                ratio=[]
                for k in KINDS[1:]:
                    for s in ['precision','recall','f1']:
                        ratio.append(min(scores[k][s]/max(original[k][s],.01),2.))
                feasibility=fpr<=original['clean']['flag_rate']*.9
                objective=float(np.mean(ratio))
                grid.append(dict(alpha=alpha,threshold=float(threshold),feasible=feasibility,
                                 calibration_relative_score=objective,clean_flag_rate=fpr))
        eligible=[r for r in grid if r['feasible']]
        chosen=max(eligible or grid,key=lambda r:r['calibration_relative_score'])
        results={}
        for kind,y,p,op in records[3]:
            probability=chosen['alpha']*op+(1-chosen['alpha'])*p
            results[kind]=_scores(y,probability,chosen['threshold'])
            if kind=='clean':results[kind]['flag_rate']=float((probability>chosen['threshold']).mean())
    baseline=read_json(DEST/'baseline/processing/faults.json')['results']; rows=[]
    for kind in KINDS[1:]:
        for s in ['precision','recall','f1','auc']:
            rows.append(acceptance(f'{kind}.{s}',baseline[kind][s],results[kind][s],higher=True))
    rows.append(acceptance('clean.flag_rate',baseline['clean']['flag_rate'],results['clean']['flag_rate']))
    prior=read_json(DEST/'quality.json')
    if not (DEST/'quality_first_iteration.json').exists():
        shutil.copyfile(DEST/'quality.json',DEST/'quality_first_iteration.json')
    write_json(DEST/'quality.json',dict(acceptance=rows,results=results,audit=prior['audit'],
        calibration_selection=chosen,grid=grid,method='calibration-blended temporal consistency experts',
        actual_fault_labels=False,automatic_action='retain_and_review'))
    joblib.dump(dict(original=old,new=new,alpha=chosen['alpha'],threshold=chosen['threshold']),DEST/'quality_blend.joblib')
    return rows


if __name__=='__main__':
    print(run())
