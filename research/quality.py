"""Multiscale temporal quality discriminator trained on train-only injected faults.

It flags review candidates; sensor faults and unlabelled physical events cannot
be identified as different causes from these observations alone.
"""
from __future__ import annotations

import warnings

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import precision_recall_fscore_support, roc_auc_score
from threadpoolctl import threadpool_limits

from .common import ART, read_json, write_json
from .common import FIELDS
from .dataset import Windows
from .processing import inject_fault


def temporal_features(x, m):
    z = np.where(m > 0, x, np.nan)
    # Sensor capabilities deliberately leave all-NaN channels; these are masked.
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        med8 = np.nanmedian(z[:, -8:], axis=1)
        med16 = np.nanmedian(z[:, -16:], axis=1)
        medold = np.nanmedian(z[:, -32:-16], axis=1)
        mad8 = np.nanmedian(np.abs(z[:, -8:] - med8[:, None]), axis=1)
        sd8 = np.nanstd(z[:, -8:], axis=1)
        sdold = np.nanstd(z[:, -32:-16], axis=1)
        ran8 = np.nanmax(z[:, -8:], axis=1) - np.nanmin(z[:, -8:], axis=1)
        last = z[:, -1]; previous = z[:, -2]
        features = [last, med8, last - med8, (last - med8) / (mad8 + .05),
                    last - previous, np.abs(last - previous) / (sdold + .05),
                    sd8, sdold, sd8 / (sdold + .05), ran8,
                    med8 - medold, med16 - medold,
                    m[:, -8:].mean(1), m.mean(1)]
    features = np.stack(features, -1)
    return np.nan_to_num(features, nan=0., posinf=1000., neginf=-1000.).clip(-1000, 1000).astype(np.float32)


def unpack(ds):
    rows = [ds[i] for i in range(len(ds))]
    return np.array([r[0] for r in rows]), np.array([r[1] for r in rows])


def examples(ds, seed, subsample=False):
    rng = np.random.default_rng(seed); x, m = unpack(ds)
    output = []
    for kind in ['clean', 'spike', 'drift', 'stuck', 'time_shift']:
        if kind == 'clean':
            xx, mm, labels = x, m, np.zeros_like(m)
        else:
            xx, mm, labels = inject_fault(x, m, kind, rng)
        f = temporal_features(xx, mm)
        valid = (mm[:, -1] > 0)
        valid[..., 19] = False
        y = labels[:, -1].astype(bool)
        if subsample:
            valid &= y | (rng.uniform(size=valid.shape) < .08)
        output.append((kind, f[valid], y[valid].astype(int)))
    return output


def _scores(y, p, threshold):
    precision, recall, f1, _ = precision_recall_fscore_support(y, p > threshold,
        average='binary', zero_division=0)
    return dict(precision=float(precision), recall=float(recall), f1=float(f1),
                positive_channel_samples=int(y.sum()), evaluated_channel_samples=len(y),
                auc=float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None)


def fit_and_evaluate():
    with threadpool_limits(2):
        train = examples(Windows(0), 771, subsample=True)
        validation = examples(Windows(2), 772)
        test = examples(Windows(3), 773)
        xf = np.concatenate([r[1] for r in train]); yf = np.concatenate([r[2] for r in train])
        model = HistGradientBoostingClassifier(max_iter=120, max_leaf_nodes=15,
                learning_rate=.08, l2_regularization=2., min_samples_leaf=25,
                class_weight='balanced', random_state=771, early_stopping=False)
        model.fit(xf, yf)
        vx = np.concatenate([r[1] for r in validation]); vy = np.concatenate([r[2] for r in validation])
        vp = model.predict_proba(vx)[:, 1]
        grid = [(.5, _scores(vy, vp, .5))]
        for threshold in [.7, .8, .9, .95, .98, .99, .995, .999]:
            grid.append((threshold, _scores(vy, vp, threshold)))
        threshold, selected = max(grid, key=lambda r: r[1]['f1'])
        results = {}
        for kind, x, y in test:
            p = model.predict_proba(x)[:, 1]
            results[kind] = _scores(y, p, threshold)
            if kind == 'clean':
                results[kind]['flag_rate'] = float((p > threshold).mean())
        dest = ART / 'processing'
        joblib.dump(dict(model=model, threshold=threshold), dest / 'temporal_quality.joblib')
        old = read_json(dest / 'faults.json')
        write_json(dest / 'faults_neural_head.json', old)
        write_json(dest / 'faults.json', dict(results=results, detector='multiscale temporal residual discriminator',
            threshold=threshold, training_channels=len(yf), synthetic_training_positives=int(yf.sum()),
            validation_threshold_grid=[dict(threshold=t, **s) for t, s in grid],
            selected_on='separate calibration split, synthetic labels only',
            synthetic=True, real_fault_ground_truth=False, real_structural_event_recall=None,
            stage='development evaluation after weak neural quality head; not a preregistered blind benchmark',
            neural_quality_head_results=old['results'],
            automatic_removal='deterministic semantic invalid only; learned candidates remain reviewable'))
    export_candidates()
    return results


def export_candidates():
    import csv
    bundle = joblib.load(ART / 'processing' / 'temporal_quality.joblib')
    ds = Windows(3); x, m = unpack(ds)
    features = temporal_features(x, m)
    valid = m[:, -1] > 0; valid[..., 19] = False
    locations = np.argwhere(valid)
    with threadpool_limits(2):
        scores = bundle['model'].predict_proba(features[valid])[:, 1]
    path = ART / 'processing' / 'quality_candidates.csv'
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['session', 'frame', 'source_line', 'node_id',
                                             'field', 'synthetic_quality_score', 'action'])
        writer.writeheader()
        for (b, n, c), score in zip(locations, scores):
            if score <= bundle['threshold']:
                continue
            t = int(ds.ends[b]); sid = int(ds.a['session'][t])
            writer.writerow(dict(session=ds.meta['sessions'][sid]['session'], frame=t,
                source_line=int(ds.a['line'][t, n]), node_id=int(n + 1), field=FIELDS[c],
                synthetic_quality_score=float(score), action='retain_and_review'))
    return path
