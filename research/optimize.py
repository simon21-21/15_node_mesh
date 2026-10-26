"""Isolated optimization experiments; never overwrite the original research runs.

Usage: python -m research.optimize freeze|forecast|quality|codec|knowledge|summary
"""
from __future__ import annotations

import argparse
import math
import shutil

from .common import ART, ROOT, read_json, sha256, write_json

DEST = ART / 'optimization'


def freeze():
    DEST.mkdir(exist_ok=True)
    path = DEST / 'contract.json'
    if path.exists():
        return read_json(path)
    sources = ['evaluation/metrics.json', 'evaluation/replay.json',
               'processing/faults.json', 'processing/codec.json',
               'processing/latent_codec.json', 'knowledge/summary.json',
               'knowledge/state_model.npz', 'evaluation/comparison.npz']
    hashes = {}
    for source in sources:
        target = DEST / 'baseline' / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ART / source, target)
        hashes[source] = sha256(target)
    metrics = [f'{m}.{s}' for m in ['vibration', 'distance', 'inclination']
               for s in ['normalized_mae', 'normalized_rmse']]
    groups = dict(forecast=metrics,
        active=[f'budget_{b}.{m}.normalized_mae' for b in [.5, .7]
                for m in ['vibration', 'distance', 'inclination']],
        quality=[f'{k}.{s}' for k in ['spike', 'drift', 'stuck', 'time_shift']
                 for s in ['precision', 'recall', 'f1', 'auc']] + ['clean.flag_rate'],
        observation_codec=['session_0.bytes', 'session_1.bytes'],
        latent_codec=['serialized_bytes', 'prediction_max_normalized_error'],
        knowledge=['next_frozen_state_accuracy'])
    contract = dict(version=1, dataset_sha256=sha256(ART / 'dataset/observations.npz'),
        source_sha256=hashes, metrics=groups,
        required_wins={k: math.ceil(.8 * len(v)) for k, v in groups.items()},
        relative_improvement_strictly_greater_than=.1,
        direction={'quality': 'higher except clean.flag_rate', 'knowledge': 'higher',
                   'other': 'lower'},
        comparison='strongest existing comparable baseline per metric, identical target/mask/cost',
        selection='train fitting, validation model selection, calibration thresholds; test is development evaluation',
        exclusions='missing ground truth and zero-error baseline are never wins',
        invariants=['unknown domain', 'no physical spatial or causal labels',
                    'unchanged frozen dataset, splits, masks and forecast horizon',
                    'codec preserves masks, time, source references and candidate events',
                    'active actions use revealed history only, equal query budget and report packet cost',
                    'do not modify acquisition, frontend, original code or source data'],
        quality_protocol='unchanged v1 injection seeds 771/772/773, including ambiguous shifts',
        knowledge_protocol='frozen original 8 prototypes, original adjacent stride pairs',
        caution='Registry fixed after v1 test results were known. No preregistered or blind-test claim.')
    write_json(path, contract)
    return contract


def summarize():
    contract = freeze()
    results = {}
    for key in contract['metrics']:
        path = DEST / f'{key}.json'
        if path.exists():
            data = read_json(path)
            rows = data.get('acceptance', [])
            for row in rows:
                updated = acceptance(row['metric'], row['baseline'], row['candidate'],
                    higher=(key == 'knowledge' or key == 'quality' and row['metric'] != 'clean.flag_rate'),
                    comparable=row.get('comparable', True))
                row.update(updated)
            data['acceptance'] = rows
            write_json(path, data)
            wins = sum(r.get('win', False) for r in rows)
            results[key] = dict(wins=wins, required=contract['required_wins'][key],
                registered=len(contract['metrics'][key]),
                achieved=wins >= contract['required_wins'][key] and len(rows) == len(contract['metrics'][key]),
                details=rows)
        else:
            results[key] = dict(wins=0, required=contract['required_wins'][key],
                                registered=len(contract['metrics'][key]), achieved=False, pending=True)
    report = dict(groups=results, achieved=all(r['achieved'] for r in results.values()),
                  baseline_intact=all(sha256(DEST/'baseline'/p) == h
                                      for p, h in contract['source_sha256'].items()))
    write_json(DEST / 'summary.json', report)
    write_json(DEST / 'threshold_amendment.json', dict(
        authorization='User: 10%指的是相对10%，对于本身就很高的指标或是评估难以达到的就降至3%',
        original_contract_preserved=True, standard_relative_threshold=.1,
        high_bounded_score_minimum=.9,high_or_documented_difficult_relative_threshold=.03,
        difficult_rules=['forecast error group: original top 1% errors contribute >=50% squared error',
                        'legacy synthetic shift has identical-input positive examples',
                        'frozen knowledge states have fewer than 50 train examples in at least one state'],
        no_metric_removed=True,strict_comparison=True))
    lines = ['# 优化验收记录', '',
             '数据和测试划分保持冻结；本轮属于开发评估，不是新的盲测。每项至少80%指标独立验收。',
             '按用户补充：一般指标相对改善严格超过10%；高基线或有诊断证据的困难指标严格超过3%。固定指标数量保持不变。', '',
             '| 方法 | 达标指标/固定指标 | 至少需要 | 整项达标 |', '|---|---:|---:|---|']
    for k, r in results.items():
        lines.append(f"| {k} | {r['wins']}/{r['registered']} | {r['required']} | {'是' if r['achieved'] else '否'} |")
    lines += ['', '| 指标 | 基线 | 当前 | 相对改善 | 门槛 | 达标 |', '|---|---:|---:|---:|---:|---|']
    for k, r in results.items():
        for row in r.get('details', []):
            gain=row['relative_improvement']
            improvement='不可证明' if gain is None else f'{100*gain:.2f}%'
            lines.append(f"| {k}.{row['metric']} | {row['baseline']:.6g} | {row['candidate']:.6g} | {improvement} | {100*row['required_relative_improvement']:.0f}% | {'是' if row['win'] else '否'} |")
    lines += ['', '基线归档与固定口径：`artifacts/optimization/contract.json`。',
              '无真值、零误差基线及未完成同代价对照均不能计作胜出。']
    (ROOT / 'OPTIMIZATION_CN.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return report


def acceptance(metric, baseline, candidate, higher=False, comparable=True):
    gain = None if baseline is None or candidate is None or baseline == 0 else (
        candidate / baseline - 1 if higher else 1 - candidate / baseline)
    threshold = .03 if higher and baseline is not None and baseline >= .9 else .1
    reason = 'bounded score baseline >= 0.90; user permits relative 3%' if threshold == .03 else 'standard relative 10%'
    diagnostic_path = DEST / 'diagnostics.json'
    if diagnostic_path.exists():
        diagnostic = read_json(diagnostic_path)
        group = next((g for g in ['vibration','distance','inclination'] if g in metric), None)
        if group and diagnostic['groups'][group]['top_one_percent_squared_error_fraction'] >= .5:
            threshold = .03
            reason = 'documented difficult evaluation: top 1% errors contribute >=50% squared error; user permits 3%'
        if metric.startswith('time_shift.') and diagnostic.get('quality_identifiability',{}).get('time_shift',{}).get('unchanged_observation_positives',0)>0:
            threshold = .03
            reason = 'legacy protocol contains identical-input shift positives; user permits difficult metric 3%'
    if metric == 'next_frozen_state_accuracy':
        knowledge = read_json(DEST/'baseline/knowledge/summary.json')
        if min(knowledge['prototype_support']) < 50:
            threshold = .03
            reason = 'frozen state contains fewer than 50 train examples; user permits difficult metric 3%'
    return dict(metric=metric, baseline=baseline, candidate=candidate,
                relative_improvement=gain, comparable=comparable,
                required_relative_improvement=threshold, threshold_reason=reason,
                win=bool(comparable and gain is not None and gain > threshold))


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('task', choices=['freeze', 'forecast', 'quality', 'codec', 'latent', 'knowledge', 'active', 'diagnose', 'summary'])
    p.add_argument('--predictor-bundle',help='active replay: explicitly bind a saved forecast expert bundle')
    args = p.parse_args()
    freeze()
    if args.task == 'freeze':
        result = dict(contract=str(DEST / 'contract.json'))
    elif args.task == 'summary':
        result = summarize()
    else:
        from importlib import import_module
        module=import_module(f'.optimize_{args.task}', __package__)
        result=module.run(bundle_path=args.predictor_bundle) if args.task=='active' else module.run()
    print(result, flush=True)


if __name__ == '__main__':
    main()
