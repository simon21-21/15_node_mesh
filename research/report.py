from __future__ import annotations

import platform
from pathlib import Path

import os
os.environ.setdefault('MPLCONFIGDIR', str(Path(__file__).resolve().parent / 'artifacts' / 'matplotlib'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import NullFormatter
import numpy as np

from .common import ART, ROOT, read_json, write_json, verify_protected


def report():
    integrity = verify_protected()
    manifest = read_json(ART / 'dataset' / 'manifest.json')
    evaluation = read_json(ART / 'evaluation' / 'metrics.json')
    replay = read_json(ART / 'evaluation' / 'replay.json')
    codec = read_json(ART / 'processing' / 'codec.json')
    latent_codec = read_json(ART / 'processing' / 'latent_codec.json')
    faults = read_json(ART / 'processing' / 'faults.json')
    knowledge = read_json(ART / 'knowledge' / 'summary.json')
    environment = read_json(ART / 'environment.json')
    checks = read_json(ART / 'tests.json')
    runs = [read_json(p) for p in sorted((ART / 'models').glob('*/run.json')) if p.parent.name != 'smoke']
    figdir = ART / 'figures'; figdir.mkdir(exist_ok=True)
    plt.rcParams.update({'font.size': 9, 'figure.dpi': 150})
    results = evaluation['results']
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8))
    for ax, mod in zip(axes, ['distance', 'inclination', 'vibration']):
        names = list(results); vals = [results[n]['modalities'][mod]['normalized_mae'] for n in names]
        ax.barh(names, vals); ax.set_title(mod); ax.set_xlabel('Normalized MAE (log scale)')
        ax.set_xscale('log')
        ax.xaxis.set_minor_formatter(NullFormatter())
        if ax is not axes[0]:
            ax.tick_params(axis='y', labelleft=False)
    fig.tight_layout(); fig.savefig(figdir / 'parameter_comparison.png'); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4))
    for policy in sorted({r['policy'] for r in replay['results']}):
        rows = [r for r in replay['results'] if r['policy'] == policy]
        ax.scatter([r['packet_reduction'] * 100 for r in rows],
                   [r['metrics']['macro_normalized_mae'] for r in rows], label=policy)
    ax.set(xlabel='Logged packet reduction (%)', ylabel='Macro normalized MAE')
    ax.legend(fontsize=7); fig.tight_layout(); fig.savefig(figdir / 'active_budget.png'); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4))
    for p in sorted((ART / 'models').glob('*/history.json')):
        rows = read_json(p); ax.plot([r['epoch'] for r in rows], [r['validation_mae'] for r in rows], label=p.parent.name)
    ax.set(xlabel='Epoch', ylabel='Validation normalized MAE'); ax.legend(fontsize=6)
    fig.tight_layout(); fig.savefig(figdir / 'training.png'); plt.close(fig)
    primary = results.get('active_ensemble_validated_blend', results['active_seed11'])
    persistence = results['persistence']
    summary = dict(domain='unknown', protected_files=integrity,
        primary_macro_mae=primary['macro_normalized_mae'], persistence_macro_mae=persistence['macro_normalized_mae'],
        improvement_vs_persistence=1 - primary['macro_normalized_mae'] / persistence['macro_normalized_mae'],
        active_target_met=any(r['target_30pct_reduction_5pct_error'] for r in replay['results'] if r['policy'] == 'information_gain'),
        compression_target_met=all(r['target_3x_same_compressor'] for r in codec['results']),
        real_tunnel_validation=False, real_event_validation=False, physical_accuracy_validation=False,
        spatial_mechanism_validation=False, model_runs=len(runs),
        fusion_latent_compression_ratio=latent_codec['ratio_same_compressor'],
        runtime=platform.platform(), devices=sorted({r['device'] for r in runs}))
    write_json(ART / 'summary.json', summary)
    text = [
        '# 独立协同感知研究运行报告', '',
        '数据及实现日期：2026-10-16。所有数据按用户要求统一标为 **unknown**。', '',
        '已实现数据构建、异步多源概率模型、预算约束因果回放、质量候选检测、事件保持粒化编码和时间知识发现。'
        '本报告所有数字来自本地实际运行；物理空间关系和外界扰动机制不作为本轮验证目标。', '',
        '## 数据与证据边界', '',
        f'- 正式纳入{len(manifest["sessions"])}个有明确V4元数据的会话；其他历史文件保留在快照并列为单位待核实。',
        f'- 训练/验证/校准/测试窗口数：{manifest["partition_counts"]}。输入32秒、预测3秒；完整窗口和目标均位于同一时间分区。',
        '- 当前采用有隔离的会话内时间前推验证，不能解释为实际隧道独立验证或跨工地泛化。',
        '- 相对位移和倾角以每节点每次源启动的首个有效读数为观测参考，缺少安装基准，不能直接等同结构真实位移。',
        '- 无独立事件真值；规则风险标签不参与新模型输入或真值评价。故障检测数字仅对应合成故障。',
        f'- 原有文件哈希核对：{integrity["checked"]}个，全部保持一致：{integrity["unchanged"]}。', '',
        '## 参数感知测试', '',
        '| 方法 | 三任务宏平均标准化MAE | 距离MAE(mm) | 倾角MAE(deg) |',
        '|---|---:|---:|---:|']
    for name, row in results.items():
        text.append(f'| {name} | {row["macro_normalized_mae"]:.6f} | {row["modalities"]["distance"]["physical_mae"]:.6f} | {row["modalities"]["inclination"]["physical_mae"]:.6f} |')
    best_baseline = min(['persistence', 'robust_linear', 'kalman', 'ridge'],
                        key=lambda name: results[name]['macro_normalized_mae'])
    text += ['', '当前宏平均误差最好的传统基线为{}，神经模型尚未证明整体优于该基线。'.format(best_baseline)]
    text += ['', '物理单位误差是对未来传感器观测的预测误差；振动各通道单位不同，详见机器可读结果中的channels表。'
             '三任务宏平均使用训练分区IQR及测量分辨率下限归一化。', '',
             '概率区间使用独立时间校准分区；实际覆盖率在metrics.json给出，不宣称非独立时序下的理论覆盖保证。', '',
             '## 主动感知回放', '',
             '| 策略 | 预算比例 | 实际记录报文减少 | 宏平均MAE | 相对完整观测误差增幅 |',
             '|---|---:|---:|---:|---:|']
    for row in replay['results']:
        text.append(f'| {row["policy"]} (seed={row["seed"]}) | {row["budget_fraction"]:.2f} | {row["packet_reduction"]:.1%} | {row["metrics"]["macro_normalized_mae"]:.6f} | {row["error_increase_vs_full"]:.1%} |')
    text += ['', '| 信息增益预算 | 振动误差增幅 | 距离误差增幅 | 倾角误差增幅 |', '|---|---:|---:|---:|']
    for row in replay['results']:
        if row['policy'] == 'information_gain':
            inc = row['parameter_error_increase']
            text.append('| {:.2f} | {:.1%} | {:.1%} | {:.1%} |'.format(row['budget_fraction'],
                inc['vibration'], inc['distance'], inc['inclination']))
    text += ['', f'信息增益策略“减少≥30%且三类参数分别误差增幅≤5%”目标：**{"满足" if summary["active_target_met"] else "未全部达标"}**。',
             '动作在下一秒数据揭示前产生，模型只使用已揭示观测；所有策略使用同样的热身数据和预测模型。'
             '成本按全部合法节点CSV行（包括重复上报和清洗隔离行）换算54字节数据报文等价值；无线重传、控制包及日志无法证实的空中开销未测量，不代表实机流量或功耗改变。',
             'rule_proxy为标准化幅值的启发式对照，并非原风险控制器的精确复现；original_rules另行调用原有规则的离线纯计算。',
             '宏平均可能被误差较大的振动特征主导，需同时检查每类参数误差增幅。', '',
             '## 融合精简与异常数据处理', '',
             '| 会话 | 同压缩器基线/粒化字节 | 同压缩器压缩比 | 最大标准化重建误差 |',
             '|---|---:|---:|---:|']
    for row in codec['results']:
        text.append(f'| {row["session_id"]} | {row["full_serialized_zlib_bytes"]}/{row["granulated_serialized_zlib_bytes"]} | {row["ratio_vs_same_compressor"]:.3f} | {row["max_normalized_error"]:.6f} |')
    text += ['', f'同压缩器≥3倍目标：**{"满足" if summary["compression_target_met"] else "未达标"}**。所有时间、归一化、索引、缺失掩码及事件旁路计入粒化成本。',
             '趋势粒化在本批数据上增加编码体积，码率选择器因此回退无损数组编码，不将相对未压缩数组的减少率冒充算法收益。',
             '候选转折点原始值旁路保留；该保留机制不等于独立真实事件召回率。'
             '确定性语义非法数据进入隔离视图；学习到的异常分数只作为待复核候选，避免无真值时删去真实结构变化。', '',
             '| 合成故障 | precision | recall | F1 |', '|---|---:|---:|---:|']
    for kind, row in faults['results'].items():
        if 'f1' in row and kind != 'clean':
            text.append(f'| {kind} | {row["precision"]:.4f} | {row["recall"]:.4f} | {row["f1"]:.4f} |')
    text += ['', ('融合表示的码本+残差编码在相同压缩器下压缩比为{:.3f}倍，计入共同模型检查点后为{:.3f}倍；参数输出平均标准化扰动为{:.8f}。该项精简融合表示，不用于恢复全部原始观测。').format(
            latent_codec['ratio_same_compressor'], latent_codec['ratio_including_common_checkpoint'],
            latent_codec['normalized_parameter_output_perturbation']), '',
             '## 时间演化知识', '',
             f'- 按验证分区选择{k if (k := knowledge["selected_k"]) else 0}个状态原型，输出带CSV源行号的状态粒与关系证据。',
             f'- 预声明9种过去趋势→未来观测变化关系，跨分区复现的预测关联数：{knowledge["replicated_relations"]}。',
             f'- 状态转移预测准确率：{knowledge["markov_prediction_accuracy"]:.3f}；状态保持基线：{knowledge["persistence_state_accuracy"]:.3f}。',
             '- 状态原型和关联不赋予损伤、沉降等物理语义；没有空间传播或因果机制结论。',
             '- 在线原型更新在当前样本赋值后进行；未证实的关系保留candidate，不纳入强制参数先验。', '',
             '## 算力与复现', '',
             '独立正确性检查：{}项，通过={}；单个active_seed11模型CPU单窗口推理P50={:.3f} ms、P95={:.3f} ms。'.format(
                 checks['tests'], checks['passed'], environment['cpu_prediction_ms_p50'], environment['cpu_prediction_ms_p95']),
             f'共完成{len(runs)}次训练，设备：{summary["devices"]}；各次参数量、选定轮次、训练时长见artifacts/models/*/run.json。',
             '完整运行命令和关键输出路径见[README_CN.md](README_CN.md)。', '',
             '![训练曲线](artifacts/figures/training.png)', '',
             '![参数对比](artifacts/figures/parameter_comparison.png)', '',
             '![预算对比](artifacts/figures/active_budget.png)', '',
             '## 尚未证实的目标', '',
             '本轮属于开发评估：根据首轮失败修复数值稳定性、加入无损编码回退和独立时间质量识别器，保留弱质量头结果，不宣称一次性盲测或顶会算法优势。',
             '真实隧道独立性能、结构真实参数精度、真实故障/结构事件区分、长期退化演化和实机节能均未验证。'
             '任何未达到的数字目标如实保留，不以离线代码完成替代研究效果验证。']
    (ROOT / 'RESULTS_CN.md').write_text('\n'.join(text) + '\n', encoding='utf-8')
    return summary
