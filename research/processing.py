from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import precision_recall_fscore_support, roc_auc_score

from .common import ART, TARGETS, write_json
from .dataset import Windows
from .evaluate import neural_predictions, calibration_quantile
from .train import load_model, seed_all


def candidate_events(x, mask, threshold):
    """Candidates are protected evidence, never automatically labelled structural faults."""
    both = mask[1:] & mask[:-1]
    change = np.abs(np.diff(x, axis=0))
    events = np.zeros(mask.shape[:2], bool)
    events[1:] = ((change > threshold) & both).any(-1)
    return events


def encode_granules(values, mask, epsilon, events, max_length=120):
    """Error-bounded piecewise linear grains, raw bypass at candidate events.

    Sparse channel segments encode missingness explicitly. Their endpoint
    interpolation is a storage reconstruction, never sensing ground truth.
    """
    segments = []; bypass = []
    for n in range(values.shape[1]):
        for c in range(values.shape[2]):
            indices = np.flatnonzero(mask[:, n, c]); pos = 0
            while pos < len(indices):
                start = int(indices[pos]); endpos = pos
                if events[start, n]:
                    bypass.append((start, n, c, float(values[start, n, c])))
                    pos += 1; continue
                while endpos + 1 < len(indices):
                    nxt = int(indices[endpos + 1]); previous = int(indices[endpos])
                    if nxt != previous + 1 or nxt - start >= max_length or events[nxt, n]:
                        break
                    ref = np.linspace(values[start, n, c], values[nxt, n, c], nxt - start + 1)
                    if np.max(np.abs(ref - values[start:nxt + 1, n, c])) > epsilon:
                        break
                    endpos += 1
                end = int(indices[endpos])
                segments.append((start, end, n, c, float(values[start, n, c]), float(values[end, n, c])))
                pos = endpos + 1
    # Explicit typed integer locations avoid float-encoded time/index ambiguity.
    data = dict(shape=np.array(values.shape, np.int32), epsilon=np.array(epsilon, np.float32),
                segment_index=np.array([s[:4] for s in segments], np.int32).reshape(-1, 4),
                segment_values=np.array([s[4:] for s in segments], np.float32).reshape(-1, 2),
                event_index=np.array([s[:3] for s in bypass], np.int32).reshape(-1, 3),
                event_values=np.array([s[3] for s in bypass], np.float32),
                event_flags=events.astype(np.uint8))
    buf = io.BytesIO(); np.savez_compressed(buf, **data)
    return buf.getvalue(), data


def decode_granules(data):
    if isinstance(data, (bytes, bytearray)):
        data = np.load(io.BytesIO(data), allow_pickle=False)
    if 'values' in data:
        return np.asarray(data['values']), np.asarray(data['mask'], dtype=bool)
    x = np.zeros(tuple(data['shape']), np.float32); m = np.zeros_like(x, bool)
    for (a, b, n, c), (first, last) in zip(data['segment_index'], data['segment_values']):
        x[a:b + 1, n, c] = np.linspace(first, last, b - a + 1)
        m[a:b + 1, n, c] = True
    for (t, n, c), value in zip(data['event_index'], data['event_values']):
        x[t, n, c] = value; m[t, n, c] = True
    return x, m


def codec_evaluation():
    ds = Windows(3); a = ds.a
    train = a['partition'] == 0
    pair = ds.m[1:] & ds.m[:-1] & train[1:, None, None] & train[:-1, None, None]
    changes = np.abs(np.diff(ds.x, axis=0))
    threshold = np.full((15, 20), 5., np.float32)
    for n in range(15):
        for c in range(20):
            v = changes[:, n, c][pair[:, n, c]]
            if len(v): threshold[n, c] = max(1., float(np.quantile(v, .995)))
    # Select tolerance on validation only using deterministic error bound.
    validation = []
    for eps in [.02, .05, .1]:
        total_raw = total_packed = 0; maxerr = 0
        for sid in np.unique(a['session']):
            ix = np.flatnonzero((a['session'] == sid) & (a['partition'] == 1))
            if not len(ix): continue
            x, m = ds.x[ix], ds.m[ix]; events = candidate_events(x, m, threshold)
            packed, _ = encode_granules(x, m, eps, events)
            restored, valid = decode_granules(packed)
            maxerr = max(maxerr, float(np.max(np.abs(restored - x)[m])))
            total_raw += x.nbytes + m.nbytes; total_packed += len(packed)
        validation.append(dict(epsilon=eps, max_error=maxerr, bytes=total_packed, raw_bytes=total_raw))
    eligible = [r for r in validation if r['max_error'] <= .05001]
    eps = min(eligible, key=lambda r: r['bytes'])['epsilon']
    result = []; dest = ART / 'processing'; dest.mkdir(exist_ok=True)
    for sid in np.unique(a['session']):
        ix = np.flatnonzero((a['session'] == sid) & (a['partition'] == 3))
        if not len(ix): continue
        x, m = ds.x[ix], ds.m[ix]; events = candidate_events(x, m, threshold)
        packed, grains = encode_granules(x, m, eps, events)
        # Decoder needs source time, references and train scaling; all counted.
        buf = io.BytesIO()
        np.savez_compressed(buf, values=x, mask=m, time=a['time'][ix], center=ds.center, scale=ds.scale,
                            line=a['line'][ix], epoch=a['epoch'][ix], schema=np.array('raw-v1'))
        full_payload = buf.getvalue()
        full_bytes = len(buf.getvalue())
        grains.update(time=a['time'][ix], center=ds.center, scale=ds.scale,
                      domain=np.array('unknown'), schema=np.array('granules-v1'))
        grains.update(line=a['line'][ix], epoch=a['epoch'][ix])
        buf = io.BytesIO(); np.savez_compressed(buf, **grains); packed = buf.getvalue()
        grain_bytes = len(packed)
        # Rate-distortion selection is part of the codec, evaluated for each
        # incoming block, not a tuned decision based on test accuracy.
        selected_codec = 'piecewise_granules'
        if full_bytes < len(packed):
            packed = full_payload
            selected_codec = 'lossless_array_fallback'
        restored, rm = decode_granules(packed)
        if not np.array_equal(m, rm):
            raise AssertionError('Codec changed observation mask')
        eventmask = events[..., None] & m
        event_error = float(np.max(np.abs(restored - x)[eventmask])) if eventmask.any() else 0.
        (dest / f'session_{sid}_grains.npz').write_bytes(packed)
        result.append(dict(session_id=int(sid), samples=int(m.sum()),
             raw_array_bytes=x.nbytes + m.nbytes, full_serialized_zlib_bytes=full_bytes,
             granulated_serialized_zlib_bytes=len(packed),
             piecewise_candidate_bytes=grain_bytes, selected_codec=selected_codec,
             ratio_vs_raw_arrays=(x.nbytes + m.nbytes) / len(packed), ratio_vs_same_compressor=full_bytes / len(packed),
             epsilon=float(eps), normalized_mae=float(np.abs(restored - x)[m].mean()),
             max_normalized_error=float(np.max(np.abs(restored - x)[m])),
             event_candidates=int(events.sum()), protected_event_max_error=event_error,
             target_3x_same_compressor=bool(full_bytes / len(packed) >= 3),
             note='Candidate preservation by construction, not independently labelled structural event recall'))
    write_json(dest / 'codec.json', dict(results=result, validation=validation,
               selected_epsilon=eps, threshold=threshold.tolist(),
               normalization='training-only per-node/channel robust scale',
               physical_spatial_claims=False, real_event_preservation=None))
    return result


def inject_fault(x, m, fault_type, rng):
    x, m = x.copy(), m.copy(); truth = np.zeros_like(m)
    for b in range(len(x)):
        pairs = np.argwhere(m[b, -1, :, :19])
        if not len(pairs): continue
        n, c = pairs[rng.integers(len(pairs))]
        if fault_type == 'spike':
            x[b, -1, n, c] += rng.choice([-1, 1]) * rng.uniform(4, 8)
            truth[b, -1, n, c] = True
        elif fault_type == 'drift':
            x[b, -16:, n, c] += np.linspace(0, 6, 16)
            truth[b, -16:, n, c] = m[b, -16:, n, c]
        elif fault_type == 'stuck':
            original = x[b, -16:, n, c].copy()
            if np.ptp(original[m[b, -16:, n, c].astype(bool)]) < .05:
                continue  # Do not count naturally constant channels as detectable faults.
            x[b, -16:, n, c] = x[b, -16, n, c]
            truth[b, -16:, n, c] = m[b, -16:, n, c]
        elif fault_type == 'time_shift':
            x[b, -16:, n, c] = x[b, -24:-8, n, c]
            truth[b, -16:, n, c] = m[b, -16:, n, c]
        else:
            raise ValueError(fault_type)
    return x, m, truth


@torch.no_grad()
def quality_scores(model, x, m, device):
    values = []
    for start in range(0, len(x), 64):
        xx = torch.tensor(x[start:start + 64], device=device)
        mm = torch.tensor(m[start:start + 64], device=device)
        out = model(xx * mm, mm)
        values.append(torch.sigmoid(out['fault_logits']).cpu().numpy())
    return np.concatenate(values)


def fault_evaluation(device='auto'):
    seed_all(456); rng = np.random.default_rng(456)
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if device == 'auto' else device
    model = load_model(ART / 'models' / 'active_seed11' / 'best.pt', device)
    ca, te = Windows(2, step=2), Windows(3, step=2)
    def unpack(ds):
        rows = [ds[i] for i in range(len(ds))]
        return np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
    xc, mc = unpack(ca); xt, mt = unpack(te)
    clean = quality_scores(model, xc, mc, device)
    threshold = float(np.quantile(clean[mc > 0], .99))
    scores = quality_scores(model, xt, mt, device)
    results = dict(clean_unreviewed=dict(flag_rate=float((scores[mt > 0] > threshold).mean())))
    for kind in ['spike', 'drift', 'stuck', 'time_shift']:
        xx, mm, truth = inject_fault(xt, mt, kind, rng)
        prob = quality_scores(model, xx, mm, device)
        valid = mm > 0; y = truth[valid].astype(int); pred = prob[valid] > threshold
        p, r, f, _ = precision_recall_fscore_support(y, pred, average='binary', zero_division=0)
        results[kind] = dict(precision=float(p), recall=float(r), f1=float(f),
                             positive_channel_samples=int(y.sum()),
                             auc=float(roc_auc_score(y, prob[valid])) if len(np.unique(y)) == 2 else None)
    write_json(ART / 'processing' / 'faults.json', dict(results=results,
               threshold=threshold, selected_on='calibration unreviewed observations, 99th percentile',
               synthetic=True, real_fault_ground_truth=False, real_structural_event_recall=None,
               automatic_removal='only deterministic semantic-invalid channels; learned flags remain review candidates'))
    return results


@torch.no_grad()
def latent_codec_evaluation(device='cpu'):
    """Compress learned fusion representations, including outlier residual bypass.

    This has a separate denominator from raw observation compression. The
    checkpoint/head dependency is reported rather than hidden in the rate.
    """
    from .model import observed_state
    from .evaluate import metrics
    from .common import sha256
    model_path = ART / 'models' / 'active_seed11' / 'best.pt'
    model = load_model(model_path, device)
    tr, te = Windows(0), Windows(3)
    _, _, latent_train, _ = neural_predictions(model, tr, device)
    original_pred, _, latent, _ = neural_predictions(model, te, device)
    book = model.vq.codebook.weight.detach().cpu().numpy()
    def nearest(z):
        d = (z ** 2).sum(-1, keepdims=True) + (book ** 2).sum(-1) - 2 * z @ book.T
        return d.argmin(-1).astype(np.uint8)
    train_codes = nearest(latent_train)
    train_residual = latent_train - book[train_codes]
    step = np.maximum(np.quantile(np.abs(train_residual), .999, axis=(0, 1)) / 127, 1e-5).astype(np.float32)
    codes = nearest(latent); residual = latent - book[codes]
    q = np.clip(np.rint(residual / step), -127, 127).astype(np.int8)
    overflow = np.any(np.abs(residual / step) > 127, axis=-1)
    overflow_index = np.argwhere(overflow).astype(np.int32)
    overflow_values = residual[overflow].astype(np.float32)
    reconstructed = book[codes] + q.astype(np.float32) * step
    reconstructed[overflow] = book[codes[overflow]] + overflow_values
    last_values = []; last_ages = []; target = []; mask = []
    for i in range(len(te)):
        x, m, age, y, ym, end = te[i]
        last, ages = observed_state(torch.tensor(x[None]), torch.tensor(m[None]))
        last_values.append(last[0].numpy()); last_ages.append(ages[0, -1].numpy())
        target.append(y); mask.append(ym)
    last_values = np.array(last_values); last_ages = np.array(last_ages)
    restored_predictions = []
    for start in range(0, len(te), 64):
        z = torch.tensor(reconstructed[start:start + 64], device=device)
        zq = torch.tensor(book[codes[start:start + 64]], device=device)
        last = torch.tensor(last_values[start:start + 64], device=device)
        age = torch.tensor(last_ages[start:start + 64], device=device)
        raw = model.head(torch.cat([(z + zq) / 2, last.clamp(-15, 15), age], -1))
        delta, _ = raw.chunk(2, -1)
        restored_predictions.append((last + delta).cpu().numpy())
    restored_predictions = np.concatenate(restored_predictions)
    common = dict(last=last_values, age=last_ages, ends=te.ends, center=te.center, scale=te.scale,
                  checkpoint_sha256=np.array(sha256(model_path)))
    full = io.BytesIO(); np.savez_compressed(full, latent=latent, **common)
    compact = io.BytesIO(); np.savez_compressed(compact, codes=codes, codebook=book, residual=q,
        step=step, overflow_index=overflow_index, overflow_values=overflow_values, **common)
    dest = ART / 'processing'; dest.mkdir(exist_ok=True)
    (dest / 'fusion_latent_codes.npz').write_bytes(compact.getvalue())
    before = metrics(original_pred, np.array(target), np.array(mask), te.scale)
    after = metrics(restored_predictions, np.array(target), np.array(mask), te.scale)
    summary = dict(full_latent_zlib_bytes=len(full.getvalue()), compressed_latent_zlib_bytes=len(compact.getvalue()),
        ratio_same_compressor=len(full.getvalue()) / len(compact.getvalue()),
        common_checkpoint_bytes=model_path.stat().st_size,
        ratio_including_common_checkpoint=(len(full.getvalue()) + model_path.stat().st_size) /
                                          (len(compact.getvalue()) + model_path.stat().st_size),
        residual_bypass_vectors=int(overflow.sum()), total_vectors=int(overflow.size),
        representation_rmse=float(np.sqrt(np.mean((latent - reconstructed) ** 2))),
        parameters_before=before, parameters_after=after,
        normalized_parameter_output_perturbation=float(np.abs(original_pred - restored_predictions).mean()),
        scope='learned fused representations plus context; NOT full source observation reconstruction',
        quantization_steps_selected_on='train latent residuals only')
    write_json(dest / 'latent_codec.json', summary)
    return summary
