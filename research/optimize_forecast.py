"""Robust temporal expert bank and scale-equivariant residual gating.

The learner predicts a local-scale correction, so an extreme last observation
cannot bypass all temporal filtering as in the original residual network.
"""
from __future__ import annotations

import warnings
import shutil
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from .common import ART, FIELDS, TARGETS, read_json, write_json
from .dataset import Windows
from .evaluate import last_observed, metrics
from .optimize import DEST, acceptance


def unpack(ds):
    rows = [ds[i] for i in range(len(ds))]
    return tuple(np.asarray([r[j] for r in rows]) for j in [0, 1, 3, 4])


def expert_features(x, m, include_trend=True):
    """All experts and scale statistics use only available input observations."""
    x=np.where(m>0,x,0.)
    last = np.array([last_observed(a, b) for a, b in zip(x, m)])
    banks = [last]; names = ['persistence']; feature = []
    clock = np.arange(x.shape[1])[None, :, None, None]
    idx = np.where(m, clock, -1).max(1)
    rank = np.cumsum(m[:, ::-1], axis=1)[:, ::-1]
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        for k in [3, 5, 8, 16, 32]:
            z = np.where((m > 0) & (rank <= k), x, np.nan)
            for q in [.25, .5, .75]:
                v = np.nan_to_num(np.nanquantile(z, q, axis=1))
                banks.append(v); names.append(f'last_{k}_quantile_{q}')
                feature.append(v)
            mean = np.nan_to_num(np.nanmean(z, axis=1))
            banks.append(mean); names.append(f'last_{k}_mean'); feature.append(mean)
        for tau in [1., 2., 4., 8., 16.]:
            w = np.exp((clock - 31) / tau) * m
            mean = (x * w).sum(1) / w.sum(1).clip(1e-10)
            banks.append(mean); names.append(f'exponential_{tau}'); feature.append(mean)
        for k in ([3,5,8,16,32] if include_trend else []):
            keep=(m>0)&(rank<=k)
            count=keep.sum(1).clip(1)
            tm=(keep*clock).sum(1)/count
            mean=(x*keep).sum(1)/count
            dt=clock-tm[:,None]
            slope=(keep*dt*(x-mean[:,None])).sum(1)/(keep*dt**2).sum(1).clip(1.)
            extrapolated=mean+slope*(34-tm)
            # A bounded damping coefficient is selected on validation; the
            # slope itself is not clipped to an arbitrary normalized velocity.
            for damping in [.25,.5,1.]:
                value=last+damping*(extrapolated-last)
                banks.append(value); names.append(f'local_linear_{k}_damping_{damping}')
                feature.append(value)
        z = np.where(m > 0, x, np.nan)
        med = np.nan_to_num(np.nanmedian(z, axis=1))
        mad = np.nan_to_num(np.nanmedian(np.abs(z-med[:, None]), axis=1))
    local_scale = np.maximum(mad, .05)
    f = [(v-last)/local_scale for v in feature]
    f += [np.sign(last)*np.log1p(np.abs(last)), np.log1p(local_scale),
          (31-idx)/32, m.mean(1),
          np.broadcast_to(np.arange(20)[None,None,:], last.shape)/20,
          np.broadcast_to(np.arange(15)[None,:,None], last.shape)/15]
    features = np.stack(f, -1)
    features = np.nan_to_num(features, nan=0., posinf=1e4, neginf=-1e4).clip(-1e4, 1e4)
    return np.array(banks, np.float32), names, features.astype(np.float32), local_scale


def run():
    if (DEST/'forecast.json').exists() and not (DEST/'forecast_first_iteration.json').exists():
        shutil.copyfile(DEST/'forecast.json',DEST/'forecast_first_iteration.json')
    ds = [Windows(k) for k in [0, 1, 3]]
    packs = [unpack(d) for d in ds]
    extracted = [expert_features(x, m) for x, m, y, ym in packs]
    banks = [r[0] for r in extracted]; names = list(extracted[0][1]); models = []
    xt, mt, yt, maskt = packs[0]
    valid = maskt.astype(bool) & mt.any(1)
    valid[..., 19] = False
    # Shared scale-equivariant residual predictor pools scarce node/channel data.
    target = (yt-banks[0][0]) / extracted[0][3]
    target = np.clip(target, -50, 50)
    with threadpool_limits(2):
        for loss, leaves in [('absolute_error', 15), ('absolute_error', 31), ('squared_error', 15)]:
            model = HistGradientBoostingRegressor(loss=loss, max_iter=180,
                max_leaf_nodes=leaves, learning_rate=.05, l2_regularization=10.,
                min_samples_leaf=60, early_stopping=False, random_state=113)
            model.fit(extracted[0][2][valid], target[valid])
            models.append(model)
            for i in range(3):
                f = extracted[i][2]
                correction = model.predict(f.reshape(-1, f.shape[-1])).reshape(f.shape[:-1])
                pred = banks[i][0] + correction * extracted[i][3]
                banks[i] = np.concatenate([banks[i], pred[None].astype(np.float32)])
            names.append(f'local_scale_residual_{loss}_{leaves}')
    # Selection is per physical channel, not per test channel or test target.
    yv, mv = packs[1][2:]; y, mask = packs[2][2:]
    choice = []; validation = []; output = np.zeros_like(y)
    for c in range(20):
        valid = mv[..., c].astype(bool)
        if valid.any():
            e = np.abs(banks[1][..., c] - yv[None,...,c])
            if c in [14,15,16]:
                e = np.abs((e*ds[1].scale[:,c]+180)%360-180)/ds[1].scale[:,c]
            scores = np.array([v[valid].mean() for v in e])
            selected = int(scores.argmin())
            validation.append(dict(channel=FIELDS[c], selected=names[selected],
                                   scores={n:float(s) for n,s in zip(names,scores)}))
        else:
            selected = 0
        choice.append(selected); output[..., c] = banks[2][selected,...,c]
    result = metrics(output, y, mask, ds[2].scale)
    reference = read_json(DEST/'baseline/evaluation/metrics.json')
    # metrics.json nests results under models in v1; accept the recorded schema.
    if 'models' in reference:
        reference = reference['models']
    elif 'results' in reference:
        reference = reference['results']
    rows = []
    for group in TARGETS:
        for score in ['normalized_mae','normalized_rmse']:
            candidates = [(k,v['modalities'][group][score]) for k,v in reference.items()
                          if isinstance(v,dict) and 'modalities' in v and group in v['modalities']]
            key, best = min(candidates, key=lambda z:z[1])
            row = acceptance(f'{group}.{score}', best, result['modalities'][group][score])
            row['baseline_name'] = key; rows.append(row)
    joblib.dump(dict(models=models, choice=choice, names=names, expert_version=2), DEST/'forecast.joblib')
    np.savez_compressed(DEST/'forecast_predictions.npz', mean=output, target=y,mask=mask,ends=ds[2].ends)
    write_json(DEST/'forecast.json', dict(acceptance=rows,metrics=result, validation=validation,
        method='scale-equivariant temporal expert bank with shared residual gates',
        fitting='train only; per-channel expert selection on validation MAE',
        test_scope='development, unchanged targets including extreme future observations'))
    print('forecast complete', result['macro_normalized_mae'], flush=True)
    return rows
