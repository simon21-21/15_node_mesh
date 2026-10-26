"""Report every common-memory iteration without selecting test-best heads."""
from __future__ import annotations

from .common import ROOT,TARGETS,read_json,write_json,sha256,ART
from .memory_study import MEM
from .optimize import acceptance


def run():
    evaluation=read_json(MEM/'evaluation.json')
    checkpoints=evaluation['checkpoints']
    intact=all(sha256(MEM/'training/models'/name/'best.pt')==h for name,h in checkpoints.items())
    complete=evaluation['baseline_training_complete'] and intact
    baseline=evaluation['results'];results={}
    for name in ['candidate','distribution','online','riskguard','robust','local_ar']:
        path=MEM/f'{name}.json'
        if not path.exists():continue
        data=read_json(path);report=data.get('results')
        median=data['metrics'] if report is None else report['median']
        mean=data['metrics'] if report is None else report['mean']
        rows=[]
        for group in TARGETS:
            for s in ['normalized_mae','normalized_rmse']:
                key,b=min(((k,v['modalities'][group][s]) for k,v in baseline.items()),key=lambda r:r[1])
                p=(median if s=='normalized_mae' else mean)['modalities'][group][s]
                r=acceptance(f'{group}.{s}',b,p,comparable=complete)
                r['baseline_name']=key;rows.append(r)
        results[name]=dict(acceptance=rows,wins=sum(r['win'] for r in rows),required=5,
            achieved=complete and sum(r['win'] for r in rows)>=5,source_sha256=sha256(path))
    active=read_json(MEM/'active.json') if (MEM/'active.json').exists() else None
    if active:
        rows=active['acceptance'];wins=sum(r['win'] for r in rows)
        results['active']=dict(acceptance=rows,wins=wins,required=5,achieved=wins>=5,
            extra_cost_is_not_a_win=True)
    summary=dict(results=results,baseline_complete=complete,
        achieved=any(v['achieved'] for k,v in results.items() if k!='active') and results.get('active',{}).get('achieved',False),
        original_32_second_benchmark_preserved=True,do_not_pool_metrics_across_iterations=True,
        dataset_sha256=sha256(ART/'dataset/observations.npz'))
    write_json(MEM/'summary.json',summary)
    lines=['# 共同因果记忆实验', '',
        '这是独立的300秒记忆协议。原32秒窗口结果保留；所有方法使用相同的最大历史、原端点、三秒时距、目标及掩码。',
        '在分区/会话边界及已观测重启时清空记忆；主动回放只保留所选节点真正揭示的观测。', '',
        f'七个神经对照及消融训练和核对：{"完成" if complete else "未全部完成"}。经典对照包含持久值、稳健线性、Kalman及验证选择的Ridge。', '',
        '| 迭代 | 达标指标 | 至少需要 | 整项通过 |', '|---|---:|---:|---|']
    for k,r in results.items():
        lines.append(f"| {k} | {r['wins']}/6 | 5 | {'是' if r['achieved'] else '否'} |")
    lines+=['', '各迭代分别验收，不能从不同迭代挑选测试集上最好的单项拼成一个达标模型。',
        '部分迭代显式输出中位数和均值两个估计：MAE评价中位数，RMSE评价均值；单点版本保留原失败结果。', '',
        '| 迭代/指标 | 相对改善 | 门槛 | 同代价可比 | 通过 |', '|---|---:|---:|---|---|']
    for k,r in results.items():
        for row in r['acceptance']:
            gain=row['relative_improvement']
            text='不可证明' if gain is None else f'{100*gain:.2f}%'
            lines.append(f"| {k}/{row['metric']} | {text} | {100*row['required_relative_improvement']:.0f}% | {'是' if row['comparable'] else '否'} | {'是' if row['win'] else '否'} |")
    lines+=['', '主动选择同时核对查询次数与实际记录报文数。相对最强误差对照消耗更多报文的结果不计胜出，所有重复及拒收记录仍计入成本。',
        '当前为反复开发评估，不是新盲测；场景全部为unknown，未增加物理标定或真实故障真值。',
        '外部预训练的Chronos-2-Small另列对照，并记录公开预训练来源，不把其历史训练资源当作同预算本地训练。', '',
        '产物位于 `artifacts/optimization/memory/`，外部模型与依赖位于 `artifacts/foundation/` 和 `.foundation_venv/`。']
    (ROOT/'MEMORY_STUDY_CN.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return {k:(v['wins'],v['required'],v['achieved']) for k,v in results.items()}


if __name__=='__main__':print(run(),flush=True)
