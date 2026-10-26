from __future__ import annotations

import json

import numpy as np
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import silhouette_score

from .common import ART, MODALITIES, TARGETS, write_json
from .dataset import Windows
from .evaluate import last_observed


def summaries(ds):
    features = []; changes = []; references = []
    for i in range(len(ds)):
        x, m, age, y, ym, end = ds[i]
        parts = []; delta = []
        last = last_observed(x, m)
        old = last_observed(x[:max(1, len(x) // 2)], m[:max(1, len(x) // 2)])
        for name, cs in MODALITIES.items():
            obs = m[..., cs] > 0; vals = x[..., cs][obs]
            v = vals if len(vals) else np.zeros(1)
            supported = m[..., cs].any(0)
            change = (last[..., cs] - old[..., cs])[supported]
            parts.extend([float(np.median(v)), float(np.percentile(v, 75) - np.percentile(v, 25)),
                          float(np.mean(change)) if len(change) else 0., float(obs.mean())])
        for name, cs in TARGETS.items():
            valid = (ym[..., cs] > 0) & m[..., cs].any(0)
            v = (y[..., cs] - last[..., cs])[valid]
            delta.append(float(v.mean()) if len(v) else 0.)
        features.append(parts); changes.append(delta)
        sid = int(ds.a['session'][end])
        references.append(dict(session_id=sid, end_frame=int(end),
                               receive_time_unix=float(ds.a['time'][end]),
                               source_lines={str(n + 1): int(v) for n, v in enumerate(ds.a['line'][end]) if v > 0}))
    return np.array(features), np.array(changes), references


def corr(x, y):
    if np.std(x) < 1e-8 or np.std(y) < 1e-8:
        return 0.
    return float(np.corrcoef(x, y)[0, 1])


def block_null_p(x, y, rng, block=20, repeats=199):
    r = abs(corr(x, y)); blocks = [y[a:a + block] for a in range(0, len(y), block)]
    if len(blocks) < 5:
        return 1.
    count = 1
    for _ in range(repeats):
        perm = np.concatenate([blocks[j] for j in rng.permutation(len(blocks))])
        count += abs(corr(x, perm)) >= r
    return count / (repeats + 1)


def discover():
    tr, va, te = Windows(0), Windows(1), Windows(3)
    train_x, train_y, train_ref = summaries(tr)
    valid_x, valid_y, valid_ref = summaries(va)
    test_x, test_y, test_ref = summaries(te)
    center = np.median(train_x, 0)
    scale = np.maximum(np.percentile(train_x, 75, axis=0) - np.percentile(train_x, 25, axis=0), .1)
    ztr = ((train_x - center) / scale).clip(-10, 10)
    zva = ((valid_x - center) / scale).clip(-10, 10)
    zte = ((test_x - center) / scale).clip(-10, 10)
    candidates = []; models = []
    for k in [3, 5, 8]:
        model = MiniBatchKMeans(n_clusters=k, batch_size=128, random_state=12, n_init=5).fit(ztr)
        ids = model.predict(zva)
        score = float(silhouette_score(zva, ids, sample_size=min(1000, len(zva)), random_state=12)) if len(np.unique(ids)) > 1 else -1.
        candidates.append(dict(k=k, validation_silhouette=score)); models.append(model)
    which = int(np.argmax([r['validation_silhouette'] for r in candidates]))
    model = models[which]; k = model.n_clusters
    train_state, valid_state, test_state = [model.predict(z) for z in [ztr, zva, zte]]
    transition = np.ones((k, k), np.float64)
    for i in range(len(train_state) - 1):
        if train_ref[i]['session_id'] == train_ref[i + 1]['session_id'] and tr.ends[i + 1] - tr.ends[i] == tr.meta['stride']:
            transition[train_state[i], train_state[i + 1]] += 1
    prob = transition / transition.sum(1, keepdims=True)
    pairs = [i for i in range(len(test_state) - 1) if test_ref[i]['session_id'] == test_ref[i + 1]['session_id']
             and te.ends[i + 1] - te.ends[i] == te.meta['stride']]
    pair_idx = np.array(pairs, int)
    state_prediction = prob[test_state[pair_idx]].argmax(1)
    markov_accuracy = float((state_prediction == test_state[pair_idx + 1]).mean())
    persistence_accuracy = float((test_state[pair_idx] == test_state[pair_idx + 1]).mean())
    rng = np.random.default_rng(336); relations = []
    # Temporal predictive associations among the three requested responses only.
    groups = list(TARGETS); feature_indices = [2, 6, 10]
    for source, fi in zip(groups, feature_indices):
        for target, ci in zip(groups, range(3)):
            x, y = train_x[:, fi], train_y[:, ci]
            relation = dict(source=source + '_past_trend', target=target + '_future_observation_change',
                lag_seconds=tr.horizon, train_correlation=corr(x, y),
                train_block_permutation_p=block_null_p(x, y, rng),
                validation_correlation=corr(valid_x[:, fi], valid_y[:, ci]),
                test_correlation=corr(test_x[:, fi], test_y[:, ci]),
                test_block_permutation_p=block_null_p(test_x[:, fi], test_y[:, ci], rng),
                domain='unknown', spatial_interpretation=False, causal_claim=False,
                support_windows=len(x), evidence=[train_ref[i] for i in np.argsort(np.abs(x))[-3:]])
            relations.append(relation)
    # Benjamini-Hochberg adjustment over the predeclared nine relations.
    order = np.argsort([r['train_block_permutation_p'] for r in relations]); qmin = 1.
    for rank in range(len(order), 0, -1):
        idx = int(order[rank - 1]); qmin = min(qmin, relations[idx]['train_block_permutation_p'] * len(order) / rank)
        relations[idx]['train_fdr_q'] = qmin
    for r in relations:
        same = np.sign(r['train_correlation']) == np.sign(r['validation_correlation']) == np.sign(r['test_correlation'])
        r['status'] = 'replicated_predictive_association' if r['train_fdr_q'] <= .05 and same and r['test_block_permutation_p'] <= .05 else 'candidate_not_confirmed'
    # Incremental state updates occur after each state assignment, never retroactively.
    incremental = MiniBatchKMeans(n_clusters=k, batch_size=128, random_state=12, n_init=1,
                                  init=model.cluster_centers_.copy())
    incremental.partial_fit(ztr[:max(k, 128)])
    assigned = []
    for j in range(0, len(zte), 64):
        current = zte[j:j + 64]
        assigned.extend(incremental.predict(current).tolist())
        incremental.partial_fit(current)
    dest = ART / 'knowledge'; dest.mkdir(exist_ok=True)
    with (dest / 'relations.jsonl').open('w', encoding='utf-8') as f:
        for r in relations:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    with (dest / 'state_grains.jsonl').open('w', encoding='utf-8') as f:
        for state, incremental_state, feat, ref in zip(test_state, assigned, test_x, test_ref):
            f.write(json.dumps(dict(state=int(state), incremental_state=incremental_state,
                                    modality_statistics=feat.tolist(), quality='semantic_clean_unreviewed',
                                    **ref), ensure_ascii=False) + '\n')
    np.savez_compressed(dest / 'state_model.npz', prototypes=model.cluster_centers_, center=center,
                        scale=scale, transition=prob)
    write_json(dest / 'summary.json', dict(candidates=candidates, selected_k=k,
               prototype_support=np.bincount(train_state, minlength=k).tolist(),
               test_state_support=np.bincount(test_state, minlength=k).tolist(),
               markov_prediction_accuracy=markov_accuracy, persistence_state_accuracy=persistence_accuracy,
               replicated_relations=sum(r['status'] == 'replicated_predictive_association' for r in relations),
               relation_count=len(relations), independent_events=None,
               spatial_validation=False, causal_validation=False,
               knowledge_feedback='state transition predictions evaluated against persistence; no validated parameter benefit claimed',
               limitations='unknown domain; overlapping windows; block null controls reduce but do not remove dependence; no damage semantics'))
    return k
