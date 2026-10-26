from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import torch
from scipy.stats import t as student_t
from sklearn.linear_model import Ridge
from torch.utils.data import DataLoader

from .common import ART, FIELDS, TARGETS, write_json, read_json
from .dataset import Windows
from .model import observed_state
from .train import load_model, seed_all


def last_observed(x, m):
    clock = np.arange(len(x))[:, None, None]
    idx = np.where(m, clock, -1).max(0)
    return np.where(idx >= 0, np.take_along_axis(x, np.maximum(idx, 0)[None], axis=0)[0], 0)


def summarize(x, m):
    last = last_observed(x, m); previous = last_observed(x[:-3], m[:-3])
    count = m.sum(0).clip(1)
    mean = (x * m).sum(0) / count
    sd = np.sqrt(((x - mean) ** 2 * m).sum(0) / count)
    return np.concatenate([last, previous, mean, sd, m.mean(0), last - previous], -1)


def baseline_predictions(ds, ridge=None):
    predictions = {'persistence': [], 'robust_linear': [], 'kalman': []}
    if ridge is not None:
        predictions['ridge'] = []
    targets, masks, features = [], [], []
    for i in range(len(ds)):
        x, m, age, y, ym, end = ds[i]
        last = last_observed(x, m); predictions['persistence'].append(last)
        linear = last.copy(); filt = last.copy()
        for n, c in zip(*np.where(m.any(0))):
            ix = np.flatnonzero(m[:, n, c])[-8:]; v = x[ix, n, c]
            if len(ix) >= 3:
                slopes = np.diff(v) / np.diff(ix)
                linear[n, c] += np.clip(np.median(slopes), -.5, .5) * ds.horizon
                estimate, variance = float(v[0]), 1.
                for z in v[1:]:
                    variance += .05
                    gain = variance / (variance + .2)
                    estimate += gain * (z - estimate); variance *= 1 - gain
                filt[n, c] = estimate
        predictions['robust_linear'].append(linear); predictions['kalman'].append(filt)
        if ridge is not None:
            feat = summarize(x, m); pred = last.copy()
            for key, model in ridge.items():
                n, c = key
                pred[n, c] += model.predict(feat[n:n + 1])[0]
            predictions['ridge'].append(pred)
        targets.append(y); masks.append(ym)
    return {k: np.array(v, np.float32) for k, v in predictions.items()}, np.array(targets), np.array(masks)


def fit_ridge(ds, alpha):
    features, ys, masks, lasts = [], [], [], []
    for i in range(len(ds)):
        x, m, age, y, ym, end = ds[i]
        features.append(summarize(x, m)); lasts.append(last_observed(x, m)); ys.append(y); masks.append(ym)
    f, y, mask, last = map(np.array, [features, ys, masks, lasts])
    result = {}
    for n in range(15):
        for c in range(19):
            valid = mask[:, n, c] > 0
            if valid.sum() >= 40:
                result[n, c] = Ridge(alpha=alpha, solver='svd').fit(
                    f[valid, n].astype(np.float64), (y - last)[valid, n, c].astype(np.float64))
    return result


def metrics(pred, target, mask, scale, width=None):
    error = np.abs(pred - target)
    error[..., 14:17] = np.abs(((pred[..., 14:17] - target[..., 14:17]) * scale[..., 14:17]
                               + 180) % 360 - 180) / scale[..., 14:17]
    report = {}; channel = {}
    for name, cs in TARGETS.items():
        m = mask[..., cs].astype(bool); e = error[..., cs]
        count = int(m.sum())
        report[name] = dict(count=count, normalized_mae=float(e[m].mean()) if count else None,
                            physical_mae=float((e * scale[..., cs])[m].mean()) if count else None,
                            normalized_rmse=float(np.sqrt((e[m] ** 2).mean())) if count else None)
        if width is not None and count:
            report[name]['interval_coverage'] = float((e[m] <= width[..., cs][m]).mean())
            report[name]['physical_interval_width'] = float((2 * width[..., cs] * scale[..., cs])[m].mean())
    for c, name in enumerate(FIELDS):
        m = mask[..., c].astype(bool); count = int(m.sum())
        if count:
            channel[name] = dict(count=count, physical_mae=float((error[..., c] * scale[:, c])[m].mean()))
    macro = [v['normalized_mae'] for v in report.values() if v['normalized_mae'] is not None]
    return dict(macro_normalized_mae=float(np.mean(macro)), modalities=report, channels=channel)


def block_ci(pred, target, mask, seed=991, block=30):
    rng = np.random.default_rng(seed); scores = []
    n = len(pred)
    if n < block * 2:
        return None
    for _ in range(200):
        starts = rng.integers(0, n - block + 1, size=int(np.ceil(n / block)))
        ix = np.concatenate([np.arange(s, s + block) for s in starts])[:n]
        vals = []
        for cs in TARGETS.values():
            m = mask[ix][..., cs].astype(bool)
            if m.any():
                vals.append(np.abs(pred[ix][..., cs] - target[ix][..., cs])[m].mean())
        scores.append(np.mean(vals))
    return [float(v) for v in np.quantile(scores, [.025, .975])]


@torch.no_grad()
def neural_predictions(model, ds, device='cpu', outage=0., modality=None, batch=64):
    model.to(device).eval(); output = []; scales = []; faults = []; latents = []; elapsed = 0
    rng = torch.Generator(device=device).manual_seed(774)
    for x, m, age, y, ym, ends in DataLoader(ds, batch_size=batch, num_workers=0):
        x, m, age = [v.to(device) for v in [x, m, age]]
        if outage:
            keep = torch.rand((len(x), 1, 15, 1), generator=rng, device=device) > outage
            m = m * keep
        if modality is not None:
            keep = torch.zeros(20, device=device); keep[modality] = 1; m = m * keep
        if device.startswith('cuda'):
            torch.cuda.synchronize()
        start = time.perf_counter(); out = model(x * m, m, age)
        if device.startswith('cuda'):
            torch.cuda.synchronize()
        elapsed += time.perf_counter() - start
        output.append(out['mean'].cpu().numpy()); scales.append(out['scale'].cpu().numpy())
        latents.append(out['latent'].cpu().numpy())
    return np.concatenate(output), np.concatenate(scales), np.concatenate(latents), elapsed


def calibration_quantile(residual, mask, alpha=.1):
    """Finite-sample corrected empirical quantiles; temporal coverage not guaranteed."""
    q = np.ones(residual.shape[1:], np.float32)
    for n in range(q.shape[0]):
        for c in range(q.shape[1]):
            v = residual[:, n, c][mask[:, n, c] > 0]
            if len(v) < 30:
                v = residual[..., c][mask[..., c] > 0]
            if len(v):
                level = min(1., np.ceil((len(v) + 1) * (1 - alpha)) / len(v))
                q[n, c] = np.quantile(v, level, method='higher')
    return q


def evaluate(device='auto'):
    seed_all(123)
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if device == 'auto' else device
    tr, va, ca, te = [Windows(k) for k in range(4)]
    dest = ART / 'evaluation'; dest.mkdir(exist_ok=True)
    # Hyperparameters are selected on validation only.
    ridge_results = []; ridge_models = []
    for alpha in [10., 1000.]:
        ridge = fit_ridge(tr, alpha); pred, yv, mv = baseline_predictions(va, ridge)
        score = metrics(pred['ridge'], yv, mv, va.scale)['macro_normalized_mae']
        ridge_results.append(dict(alpha=alpha, score=score)); ridge_models.append(ridge)
    chosen = int(np.argmin([r['score'] for r in ridge_results]))
    ridge = ridge_models[chosen]
    baseline, y, mask = baseline_predictions(te, ridge)
    basecal, yc, mc = baseline_predictions(ca, ridge)
    baseval, yv, mv = baseline_predictions(va, ridge)
    results = {}; predictions = dict(baseline)
    for name, p in baseline.items():
        q = calibration_quantile(np.abs(basecal[name] - yc), mc)
        width = np.broadcast_to(q, p.shape)
        results[name] = metrics(p, y, mask, te.scale, width)
        results[name]['ci95'] = block_ci(p, y, mask)
    active_predictions = []; active_cal = []; active_val = []; active_scale = []
    runs = [p for p in sorted((ART / 'models').glob('*/best.pt')) if p.parent.name != 'smoke']
    robust = {}; ablations = {}; selection_scores = {}
    for path in runs:
        name = path.parent.name; model = load_model(path, device)
        p, s, latent, elapsed = neural_predictions(model, te, device)
        pc, sc, _, _ = neural_predictions(model, ca, device)
        pv, sv, _, _ = neural_predictions(model, va, device)
        q = calibration_quantile(np.abs(pc - yc) / sc, mc)
        width = s * q
        results[name] = metrics(p, y, mask, te.scale, width)
        results[name].update(ci95=block_ci(p, y, mask), batched_ms_per_window=1000 * elapsed / len(te))
        selection_scores[name] = metrics(pv, yv, mv, va.scale)['macro_normalized_mae']
        predictions[name] = p
        np.savez_compressed(dest / f'{name}_predictions.npz', mean=p, scale=s, width=width,
                            target=y, mask=mask, ends=te.ends, latent=latent)
        write_json(path.parent / 'calibration.json', dict(q=q.tolist(), alpha=.1,
                   note='empirical blocked calibration; no exchangeability guarantee'))
        if name.startswith('active_seed'):
            active_predictions.append(p); active_cal.append(pc); active_val.append(pv); active_scale.append(s)
        if name == 'active_seed11':
            for rate in [.1, .3, .5]:
                pr, _, _, _ = neural_predictions(model, te, device, outage=rate)
                robust[str(rate)] = metrics(pr, y, mask, te.scale)
            for mod, channels in [('vibration', list(range(13))), ('distance', [13]),
                                  ('inclination', [14, 15, 16]), ('three_sources', list(range(17)))]:
                pr, _, _, _ = neural_predictions(model, te, device, modality=channels)
                ablations[mod] = metrics(pr, y, mask, te.scale)
    if active_predictions:
        ensemble = np.mean(active_predictions, 0)
        epc = np.mean(active_cal, 0); epv = np.mean(active_val, 0)
        # Guard against harmful corrections using validation-only modality-wise shrinkage.
        blend = np.ones((15, 20), np.float32); choices = {}
        for group, cs in TARGETS.items():
            vals = []
            for a in [0., .25, .5, .75, 1.]:
                p = baseval['persistence'] + a * (epv - baseval['persistence'])
                vals.append(metrics(p, yv, mv, va.scale)['modalities'][group]['normalized_mae'])
            a = [0., .25, .5, .75, 1.][int(np.argmin(vals))]
            blend[:, cs] = a; choices[group] = a
        p = baseline['persistence'] + blend * (ensemble - baseline['persistence'])
        pc = basecal['persistence'] + blend * (epc - basecal['persistence'])
        width = np.broadcast_to(calibration_quantile(np.abs(pc - yc), mc), p.shape)
        results['active_ensemble_validated_blend'] = metrics(p, y, mask, te.scale, width)
        results['active_ensemble_validated_blend']['ci95'] = block_ci(p, y, mask)
        predictions['active_ensemble_validated_blend'] = p
        results['active_ensemble_raw'] = metrics(ensemble, y, mask, te.scale)
        write_json(dest / 'blend.json', dict(weights=choices, selected_on='validation', seeds=len(active_predictions)))
        write_json(dest / 'ensemble_calibration.json', dict(
            q=calibration_quantile(np.abs(pc - yc), mc).tolist(), alpha=.1,
            note='absolute residual interval for validation-selected ensemble/persistence blend'))
    np.savez_compressed(dest / 'comparison.npz', **predictions, target=y, mask=mask, ends=te.ends)
    write_json(dest / 'metrics.json', dict(results=results, ridge_validation=ridge_results,
               selected_ridge_alpha=ridge_results[chosen]['alpha'], robustness=robust,
               inference_modality_ablations=ablations, validation_selection_scores=selection_scores,
               test_windows=len(te), protocol=te.meta['protocol'], domain='unknown',
               physical_accuracy='sensor observation agreement only; no independent reference',
               real_event_metrics=None))
    return results
