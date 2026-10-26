from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import torch

from .common import ART, CAPABILITY, FIELDS, TARGETS, read_json, write_json, sha256
from .dataset import Windows
from .model import observed_state
from .train import load_model, seed_all


@torch.no_grad()
def predict(name='ensemble', end_frame=None, output=None):
    seed_all(101)
    ds = Windows(3)
    t = int(ds.ends[-1] if end_frame is None else end_frame)
    if t < ds.history - 1 or t >= len(ds.x):
        raise ValueError('End frame outside dataset')
    session_ids = ds.a['session'][t - ds.history + 1:t + 1]
    if len(np.unique(session_ids)) != 1:
        raise ValueError('History would cross sessions')
    sl = slice(t - ds.history + 1, t + 1)
    x = torch.tensor(ds.x[sl][None]); m = torch.tensor(ds.m[sl][None], dtype=torch.float32)
    if name == 'ensemble':
        models = [load_model(p) for p in sorted((ART / 'models').glob('active_seed*/best.pt'))]
        mean = torch.stack([model(x * m, m)['mean'] for model in models]).mean(0)
        last, _ = observed_state(x, m)
        blend = np.ones((15, 20), np.float32)
        choices = read_json(ART / 'evaluation' / 'blend.json')['weights']
        for group, cs in TARGETS.items():
            blend[:, cs] = choices[group]
        mean = last.numpy()[0] + blend * (mean.numpy()[0] - last.numpy()[0])
        mu = mean * ds.scale + ds.center
        calibration = read_json(ART / 'evaluation' / 'ensemble_calibration.json')
        width = np.array(calibration['q']) * ds.scale
    else:
        model = load_model(ART / 'models' / name / 'best.pt')
        out = model(x * m, m)
        mu = out['mean'][0].numpy() * ds.scale + ds.center
        calibration = read_json(ART / 'models' / name / 'calibration.json')
        width = out['scale'][0].numpy() * np.array(calibration['q']) * ds.scale
    _, age = observed_state(x, m)
    quality_scores = None
    quality_path = ART / 'processing' / 'temporal_quality.joblib'
    if quality_path.exists():
        import joblib
        from .quality import temporal_features
        quality_bundle = joblib.load(quality_path)
        features = temporal_features(x.numpy(), m.numpy()).reshape(-1, 14)
        quality_scores = quality_bundle['model'].predict_proba(features)[:, 1].reshape(15, 20)
    predictions = []
    for name, cs in TARGETS.items():
        for node in range(15):
            for c in cs:
                if not CAPABILITY[node, c]:
                    continue
                support = int(ds.m[sl, node, c].sum())
                predictions.append(dict(node_id=node + 1, modality=name, field=FIELDS[c],
                    estimate=float(mu[node, c]), lower=float(mu[node, c] - width[node, c]),
                    upper=float(mu[node, c] + width[node, c]),
                    observed_history_samples=support,
                    age_seconds_capped=float(age[0, -1, node, c] * 60),
                    synthetic_quality_score=float(quality_scores[node, c]) if quality_scores is not None and support else None,
                    quality=('retain_and_review' if quality_scores is not None and
                              quality_scores[node, c] > quality_bundle['threshold'] else 'observed_context')
                            if support else 'no_recent_support'))
    payload = dict(session_id=int(session_ids[0]), end_frame=t, domain='unknown', model=name,
        observation_boundary=dt.datetime.fromtimestamp(float(ds.a['time'][t]), dt.timezone(dt.timedelta(hours=8))).isoformat(),
        prediction_time=dt.datetime.fromtimestamp(float(ds.a['time'][t]) + ds.horizon, dt.timezone(dt.timedelta(hours=8))).isoformat(),
        horizon_seconds=ds.horizon, predictions=predictions,
        reference='distance/angles relative to first valid node/epoch observation; not calibrated structural displacement',
        interval='empirically calibrated 90% nominal interval; actual coverage in evaluation metrics')
    write_json(output or ART / 'prediction.json', payload)
    return payload


@torch.no_grad()
def decode_latents(path=None, model_name='active_seed11', output=None):
    """Decode compressed fused features and task outputs without accessing targets."""
    seed_all(102)
    path = Path(path or ART / 'processing' / 'fusion_latent_codes.npz')
    model_path = ART / 'models' / model_name / 'best.pt'
    model = load_model(model_path)
    with np.load(path, allow_pickle=False) as a:
        if str(a['checkpoint_sha256']) != sha256(model_path):
            raise ValueError('Latent archive checkpoint mismatch')
        book, codes = a['codebook'], a['codes']
        latent = book[codes] + a['residual'].astype(np.float32) * a['step']
        for (sample, node), value in zip(a['overflow_index'], a['overflow_values']):
            latent[sample, node] = book[codes[sample, node]] + value
        output_values = []
        for start in range(0, len(latent), 64):
            z = torch.tensor(latent[start:start + 64]); zq = torch.tensor(book[codes[start:start + 64]])
            last = torch.tensor(a['last'][start:start + 64]); age = torch.tensor(a['age'][start:start + 64])
            raw = model.head(torch.cat([(z + zq) / 2, last.clamp(-15, 15), age], -1))
            output_values.append((last + raw[..., :20]).numpy() * a['scale'] + a['center'])
        target_path = Path(output or ART / 'processing' / 'decoded_parameters.npz')
        np.savez_compressed(target_path, estimates=np.concatenate(output_values), ends=a['ends'],
                            fields=np.array(FIELDS), domain=np.array('unknown'))
    return target_path
