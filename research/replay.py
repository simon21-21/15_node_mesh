from __future__ import annotations

import numpy as np
import torch
import csv
import datetime as dt

from .common import ART, TARGETS, MODALITIES, write_json, read_json
from .dataset import Windows
from .evaluate import last_observed, metrics
from .train import load_model, seed_all


class RevealingReplay:
    """A policy only sees past revealed state. Advance is the sole reveal boundary."""
    def __init__(self, values, masks, packets, history=32):
        self.__values, self.__masks, self.__packets = values, masks, packets
        self.x = np.zeros_like(values); self.m = np.zeros_like(masks)
        self.cursor = -1; self.history = history; self.received = 0; self.attempts = 0
        self.actions = []

    def advance(self, nodes):
        """The action must already exist before the next frame is inspected."""
        nodes = np.unique(np.asarray(nodes, int))
        if np.any((nodes < 0) | (nodes >= 15)):
            raise ValueError('Node index outside [0, 14]')
        self.actions.append(nodes.copy()); self.cursor += 1
        self.attempts += len(nodes)
        self.x[self.cursor, nodes] = self.__values[self.cursor, nodes]
        self.m[self.cursor, nodes] = self.__masks[self.cursor, nodes]
        self.received += int(self.__packets[self.cursor, nodes].sum())

    def visible_history(self):
        a = max(0, self.cursor - self.history + 1)
        return self.x[a:self.cursor + 1].copy(), self.m[a:self.cursor + 1].copy()


def training_prior(ds):
    """Train-only statistical innovation covariance; no physical adjacency implied."""
    arrays = ds.a; x = ds.x; m = ds.m
    valid = arrays['partition'] == 0
    signals = np.zeros((len(x), 15), np.float32); present = np.zeros_like(signals, bool)
    cs = [0, 1, 2, 3, 4, 5, 13, 14, 15, 16]
    for n in range(15):
        obs = m[:, n, cs]; val = x[:, n, cs]
        signals[:, n] = np.sum(val * obs, 1) / obs.sum(1).clip(1)
        present[:, n] = obs.any(1)
    diff = np.diff(signals, axis=0)
    pairs = present[1:] & present[:-1] & valid[1:, None] & valid[:-1, None]
    covariance = np.zeros((15, 15))
    for n in range(15):
        for k in range(n, 15):
            use = pairs[:, n] & pairs[:, k]
            if use.sum() >= 30:
                a, b = diff[use, n], diff[use, k]
                covariance[n, k] = covariance[k, n] = np.mean((a - a.mean()) * (b - b.mean()))
    eig, vectors = np.linalg.eigh(covariance)
    covariance = (vectors * np.maximum(eig, .01)) @ vectors.T
    covariance = .8 * covariance + .2 * np.diag(np.diag(covariance))
    noise = np.maximum(np.diag(covariance) * .2, .01)
    supported = m[valid].any((0, 2))
    return covariance, noise, supported


def select_nodes(policy, t, visible_x, visible_m, budget, prior, rng, settings=None):
    """All arguments are public constants/train priors or already revealed values."""
    covariance, noise, supported = prior
    settings = settings or {}
    candidates = np.flatnonzero(supported)
    k = max(1, int(np.ceil(len(candidates) * budget)))
    if policy == 'full':
        return candidates
    if policy == 'fixed3':
        return candidates if t % 3 == 0 else np.array([], int)
    if policy == 'random':
        return rng.choice(candidates, k, replace=False)
    if policy == 'round_robin':
        return candidates[(np.arange(k) + t * k) % len(candidates)]
    if len(visible_x) == 0:
        return candidates[:k]
    last = last_observed(visible_x, visible_m)
    idx = np.where(visible_m.any(-1), np.arange(len(visible_m))[:, None], -60).max(0)
    age = len(visible_m) - 1 - idx
    if policy == 'change':
        previous = last_observed(visible_x[:-1], visible_m[:-1]) if len(visible_x) > 1 else last
        scores = np.abs(last - previous).mean(-1) + .01 * age
    elif policy == 'rule_proxy':
        # Explicit proxy, not a claimed bit-exact copy of the original risk controller.
        scores = np.maximum.reduce([np.abs(last[:, :3]).max(-1), np.abs(last[:, 13]),
                                    np.abs(last[:, 14:17]).max(-1)]) + .01 * age
    elif policy == 'information_gain':
        # Gaussian parameter-innovation posterior; observation noise is not rewarded.
        grow = np.sqrt(1 + age.clip(0, 60))
        post = covariance * grow[:, None] * grow[None, :]
        selected = []
        for _ in range(k):
            # Log-det entropy reduction for a noisy scalar block surrogate.
            utility = .5 * np.log1p(np.diag(post) / noise)
            utility += settings.get('coverage_bonus', .03) * age
            utility[~supported] = -np.inf; utility[selected] = -np.inf
            n = int(np.argmax(utility)); selected.append(n)
            post -= np.outer(post[:, n], post[n]) / max(post[n, n] + noise[n], 1e-8)
        return np.array(selected)
    else:
        raise ValueError(policy)
    scores[~supported] = -np.inf
    return np.argsort(scores)[-k:]


def build_policy_windows(ds, policy, budget, prior, seed=42, settings=None):
    """Run each partition continuously, with an explicit common full-observation warmup."""
    xs = []; ms = []; target = []; tm = []; ends = []; logs = []
    requested = set(ds.ends.tolist()); rng = np.random.default_rng(seed)
    # Observation deduplication must not erase duplicate/invalid-row packet cost.
    if not hasattr(ds, '_logged_packets'):
        counts = np.zeros((len(ds.x), 15), np.int32)
        for session in ds.meta['sessions']:
            a, b = session['frame_start'], session['frame_end']
            start_time = ds.a['time'][a] - 1
            with (ART / 'snapshot' / (session['session'] + '.csv')).open(encoding='utf-8-sig', newline='') as f:
                for row in csv.DictReader(f):
                    try:
                        node = int(row['node_id'])
                        frame = int(dt.datetime.fromisoformat(row['pc_time_iso']).timestamp() - start_time) + a
                    except (ValueError, TypeError, KeyError):
                        continue
                    if 1 <= node <= 15 and a <= frame < b:
                        counts[frame, node - 1] += 1
        ds._logged_packets = counts
    for sid in np.unique(ds.a['session'][ds.ends]):
        session_ends = ds.ends[ds.a['session'][ds.ends] == sid]
        start = int(session_ends.min() - ds.history + 1); finish = int(session_ends.max())
        sl = slice(start, finish + 1)
        env = RevealingReplay(ds.x[sl], ds.m[sl], ds._logged_packets[sl], ds.history)
        original = None
        if policy == 'original_rules':
            from .rule_baseline import OriginalRules
            original = OriginalRules(ds.meta['sessions'][int(sid)]['session'])
        warm_received = 0; warm_attempts = 0
        for local, global_t in enumerate(range(start, finish + 1)):
            vx, vm = env.visible_history()
            if local < ds.history:
                action = np.flatnonzero(prior[2])
            elif original is not None:
                action = original.actions(local, np.flatnonzero(prior[2]))
            else:
                action = select_nodes(policy, local, vx, vm, budget, prior, rng, settings)
            env.advance(action)
            if original is not None:
                for n in action:
                    original.reveal(int(n), int(ds.a['line'][global_t, n]), local)
            if local < ds.history:
                warm_received = env.received; warm_attempts = env.attempts
            if global_t in requested:
                hx, hm = env.visible_history()
                if len(hx) == ds.history:
                    xs.append(hx); ms.append(hm.astype(np.float32)); ends.append(global_t)
                    target.append(ds.x[global_t + ds.horizon]); tm.append(ds.m[global_t + ds.horizon])
        supported = np.flatnonzero(prior[2])
        full_packets = int(ds._logged_packets[sl][ds.history:, supported].sum())
        logs.append(dict(session_id=int(sid), received_packets=env.received - warm_received,
                         full_packets=full_packets, received_bytes=54 * (env.received - warm_received),
                         full_bytes=54 * full_packets,
                         query_attempts=env.attempts - warm_attempts,
                         common_warmup_packets=warm_received,
                         unsupported_test_nodes=np.flatnonzero(ds.m[sl].any((0, 2)) & ~prior[2]).tolist()))
    return np.array(xs), np.array(ms), np.array(target), np.array(tm), np.array(ends), logs


@torch.no_grad()
def predict_policy(models, x, m, device, batch=64):
    means = []
    for model in models:
        output = []
        for start in range(0, len(x), batch):
            xx = torch.tensor(x[start:start + batch], device=device)
            mm = torch.tensor(m[start:start + batch], device=device)
            output.append(model(xx * mm, mm)['mean'].cpu().numpy())
        means.append(np.concatenate(output))
    return np.mean(means, 0)


def replay(device='auto', budgets=(.5, .7), seeds=(41, 42, 43)):
    seed_all(234)
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if device == 'auto' else device
    tr, va, te = Windows(0), Windows(1), Windows(3)
    prior = training_prior(tr)
    models = [load_model(p, device) for p in sorted((ART / 'models').glob('active_seed*/best.pt'))]
    if not models:
        raise RuntimeError('Train active_seed models first')
    # Choose coverage trade-off without accessing test targets.
    validation = []
    for bonus in [0., .03, .1]:
        x, m, y, ym, ends, log = build_policy_windows(va, 'information_gain', .7, prior,
                                                     settings=dict(coverage_bonus=bonus))
        p = predict_policy(models, x, m, device)
        score = metrics(p, y, ym, va.scale)['macro_normalized_mae']
        validation.append(dict(coverage_bonus=bonus, score=score))
    bonus = min(validation, key=lambda a: a['score'])['coverage_bonus']
    output = []
    policies = [('full', 1.), ('fixed3', 1.), ('original_rules', 1.)] + [(p, b) for b in budgets for p in
        ['random', 'round_robin', 'change', 'rule_proxy', 'information_gain']]
    for policy, budget in policies:
        for seed in (seeds if policy == 'random' else [42]):
            x, m, y, ym, ends, log = build_policy_windows(te, policy, budget, prior, seed,
                                                         dict(coverage_bonus=bonus))
            p = predict_policy(models, x, m, device)
            result = metrics(p, y, ym, te.scale)
            full = sum(r['full_packets'] for r in log)
            received = sum(r['received_packets'] for r in log)
            output.append(dict(policy=policy, budget_fraction=budget, seed=seed,
                               packet_reduction=1 - received / max(1, full),
                               metrics=result, costs=log, evaluated_windows=len(p)))
            print(f'replay {policy} budget={budget} seed={seed}: macro_mae={result["macro_normalized_mae"]:.5f}', flush=True)
    full_error = output[0]['metrics']['macro_normalized_mae']
    for row in output:
        row['error_increase_vs_full'] = row['metrics']['macro_normalized_mae'] / max(full_error, 1e-12) - 1
        row['parameter_error_increase'] = {
            name: row['metrics']['modalities'][name]['normalized_mae'] /
                  max(output[0]['metrics']['modalities'][name]['normalized_mae'], 1e-12) - 1
            for name in TARGETS}
        row['macro_target_met'] = bool(row['packet_reduction'] >= .3 and row['error_increase_vs_full'] <= .05)
        row['target_30pct_reduction_5pct_error'] = bool(row['macro_target_met'] and
            all(v <= .05 for v in row['parameter_error_increase'].values()))
    write_json(ART / 'evaluation' / 'replay.json', dict(results=output, validation_selection=validation,
        selected_coverage_bonus=bonus, covariance=prior[0].tolist(), supported_nodes=(np.flatnonzero(prior[2]) + 1).tolist(),
        action='choose node packet bundles for next 1-second receive bucket; common warmup excluded from main cost',
        cost='54-byte packet equivalents for ALL valid-node CSV rows including duplicate and rejected measurements; radio retransmissions/control traffic not measured',
        counterfactual_limits='logged support only; no radio/energy benefit measured',
        rule_proxy='normalized-score heuristic; original rule controller evaluated separately',
        original_rules='unmodified original scoring/hysteresis with virtual replay clock; no thread/control; sub-second gear capped to logged 1-second support',
        fault_detection=None, real_event_detection=None))
    return output
