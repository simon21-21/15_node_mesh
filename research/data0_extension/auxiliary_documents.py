"""Data card, literature-to-design mapping, execution record and merge instructions."""
from common import *
import sys,csv

def main():
 m=read(DATA/'manifest.json');stats=read(OUT/'audit/data_statistics.json');papers=read(OUT/'literature/papers.json');d=OUT/'documents'
 card=f'''# Data0扩充数据集说明

版本：2026-10-30。原Dataset0保持96小时、3,274,643条模拟观测。扩充部分为46条独立96小时轨迹，共{m['total_scene_minutes']:,}个轨迹分钟、{m['potential_node_minutes']:,}个潜在节点分钟和{m['additional_valid_scalar_values']:,}个有效标量。新增真实观测为0。不同统计单位不能直接相加。

## 生成依据与来源

扩充复用原Data0的15节点能力配置、12固定节点与3隐藏参考角色，以及CAVE模拟U型几何。空间关系按39.44米模拟路径投影，分成3个区域。节点位置均标记为模拟，不映射历史实采地点。振动设备名称统一为WTVB02，旧名称仅留在legacy_model字段中。

区域响应采用稳定松弛系统，经归一化高斯形函数投影到节点。距离主响应含热伸缩，结构倾角来自主响应的空间导数。距离另含参考点扰动，未将其导数解释为结构倾角。速度是载荷、响应及变化率的分钟统计代理。该生成器是有物理联系的降阶验证环境，参数不是现场材料识别值。

## 模态与字段

五种物理模态为速度、相对距离、倾角、温度、湿度，单位依次为毫米/秒、毫米、度、℃、%RH。15节点共有36个能力通道，固定节点使用29通道。所有位置均保存三种结构响应的latent参考，未安装对应传感器的参考分量只用于训练读出与评价。

| 字段 | 形状 | 含义与使用权限 |
|---|---|---|
| observed | 5760×15×5 | 含质量干预、缺失及延迟的潜在到达流；仅选中后揭示 |
| uncorrupted | 5760×15×5 | 故障干预前到达；仍含传感噪声及延迟；训练与辅助预测输入 |
| latent | 5760×15×5 | 连续模拟参考；监督读出及离线评价，禁止在线动作读取 |
| mask | 5760×15×5 | 能力与有效到达；未选中通道的当前值不供策略使用 |
| age | 5760×15 | 源年龄，分钟；负时间戳作为独立质量问题 |
| fault_kind | 5760×15×5 | 0正常，1尖峰，2卡死，3漂移，4错时，5时钟；干预真值 |
| physical_event / state | 5760×15 | 物理变化标记／模拟状态；只用于评价 |
| region_state | 5760×3 | 生成器区域代理状态，禁止作为策略输入 |
| interval_s / records_per_minute | 5760×15 | 场景生成器的采样描述，未用于本轮因果决策 |

## 划分与重复

scene_00—19为训练，scene_20—25为验证，scene_26—35为开发测试。confirmatory/scene_36—45是模型与互补权重冻结后生成的最终留出。基础种子为314159+i×7919，最终留出为900001+i×7919。事件ID包含轨迹号，每个集合的整条轨迹和全部事件分别保留。滑动窗口不跨轨迹和集合。主比较的模型种子11、23、37先在各轨迹内平均，不能作为30个独立工程样本。

## 工况、故障与合理性

每轨迹包含26个局部或重复事件、缓慢发展和部分恢复。测试包括同分布、噪声增强、高缺失、3固定节点失效以及激励区域分布变化。后者改变区域激励概率，训练集仍含全部区域。尖峰幅值2—6倍参考噪声，漂移、错时和卡死可能落入正常幅值范围。物理变化与质量故障分别记录，重叠时以最终故障干预为故障类型标签。

训练温度均值17—23℃，日幅值1.2—3.2℃。实得范围逐轨迹保存在audit/data_statistics.json；这些是模拟运行条件。分钟统计的四舍五入不是原设备寄存器精度。当前资料缺少真实现场坐标、标定精度、热边界与结构材料参数。

## 追溯与复现

生成参数位于data/generation_config.json及data/confirmatory/generation_config.json。统一清单为data/manifest.json，事件为data/events.json。每个NPZ有SHA-256。原数据保护哈希位于audit/protected_sources.json。generate.py支持--output-root，可在独立目录重建基础轨迹；--confirmatory生成独立留出。confirmatory.py合并清单并执行冻结协议。

报告中的完整观测编码只比较29通道、接收时间和有效位视图。源年龄与其他原始元数据继续保存在原NPZ中。异常隔离示例位于results/quality_analysis_view_example.npz，含原接收值、查询有效位、隔离标记及分析视图，便于追踪误判。
'''
 (d/'Data0_数据审查与扩充说明.md').write_text(card,encoding='utf-8')
 lit=['# 文献调研与实验设计依据','', '检索范围为2025—2026年WSN、结构健康监测、多源融合与协同表征。12篇核心文献均给出可核验出版或预印本链接，9篇取得全文，3篇为摘要或索引方法段。阅读深度逐篇保留。调研结论用于数据缺口、基线、评价任务和图表组织，不以引用数量替代方法复现。','']
 for r in papers:
  lit += [f"## [{r['id']}] {r['title']}",'',f"{r['venue']}，{r['year']}。DOI：{r.get('doi') or '未分配'}。{r['url']}。阅读依据：{r['read_depth']}。",'',f"研究数据或场景：{r['data']}。核心处理：{r['method']}。比较与评价：{r['metrics_baselines']}。可核验的主要认识：{r['finding']}。",'',f"用于本项目的设计：{r['project_design']}。对应目标：{r['goal']}。",'']
 lit += ['## 技术吸收、改进与实质差异','', '成熟技术包括Kalman条件估计、可靠性加权、PCA、岭回归、RLS、VQ与多重检验。它们分别承担可解释、可复现的计算角色。TimeFilter和CATCH用于新近方法补充对照，核心来自官方实现，但采用小规模任务适配和有限训练预算。','', '本项目的组合差异在于：用结构响应方差价值驱动节点获取；将局部可观测约束补回共享低维表征；将质量标记、完整残差精简和多尺度粒建立共同追溯；区分用于主动反馈的区域预测与用于解释核查的验证筛选关联。这些机制均有代码与消融。该差异不等同于相对所有SOTA的性能领先。','', '文献的实验组织落实为共同输出目标、同预算采集、同端点异常比较、强简单基线、原始失败保留、独立轨迹划分、阈值无关指标、解码表字节成本、预测关联负对照及最终新留出。图表对应结果文件，而非文献中的示例数值。','', '段落组织参照：主动感知的问题与代价写法对应P01、P02；关联建模与任务比较对应P03、P04；多尺度粒与增量表征对应P05—P07；物理模态互补对应P08；实体、证据与结构解释分层对应P09、P10；受限表达与传统强基线对应P11、P12。正文按技术操作、比较结果及研究含义组织，未复制原文句子。']
 (OUT/'literature/文献调研与实验设计依据_完整版.md').write_text('\n'.join(lit),encoding='utf-8')
 protocol='''# 实验协议与修改记录

原始Data0、历史采集文件、原research模块和V2文档保留。原研究26项测试及V2校验已在本轮重跑，旧指标保存在audit/reproduced_results.json，不能与新任务统计直接合并。

## 实际阶段

1. 基础审查、12篇论文设计映射、36轨迹生成、3模型拟合。
2. 54组验证选择τ=5、γ=0.3；保存480组原始低秩开发测试。
3. 发现全局低秩读出抑制局部速度响应。保留失败，以6条验证轨迹拟合局部／全局凸权重，保存270组开发验证。
4. 冻结模型、权重与replay.py哈希，另生成10条独立轨迹。420组最终留出提供同预算策略、模态读出、质量、量化、时间尺度、区域预测及冻结消融证据。原开发集仍用于受控噪声／缺失曲线与字节编码验证。
5. 最终留出还执行同目标模态组合、故障识别、TimeFilter／CATCH冻结检查点，以及协同粒与关联预测评价。

基础设计文件design_protocol.json保留设计时状态。新增最终留出为对“开发阶段查看过测试结果”的修订，不追溯声称最初已预注册。confirmatory_protocol.json保存生成前冻结哈希。

## 保留和修正

保留原低秩失败、弱异常识别、跨区域预测退化、主动未胜轮询及不支持超加性收益的区间。所有原始结果均交付。

修正新增节点元数据中的WTVB02名称，保留legacy_model。修正编码验证，独立解码器实际读取float32序列化表、误差参数和量化步长；解码表头纳入字节成本，状态流另计物理读出表。修正前编码统计另存codec_results_pre_serialization_fix.json。

修正运行器断点续算逻辑，只提交尚未完成的唯一任务。最终留出事件清单合并后，若早期任务的事件总数为0，则按相同冻结配置复算事件指标；修正前记录单独保存，响应误差与动作不修改。

## 理论与实现界限

主动控制量是分钟尺度节点激活，成本为归一化激活单位。代码不读取当前未选观测、模拟标签、未来值或生成器interval_s作决策。

“无图”消融移除跨区域预测输入，不移除所有共享观测载荷。“无融合”使用节点内读出，但保留质量与采集模块。“冻结知识”同时停止RLS、新原型出生和预测变化反馈。因此它们分别对应明确实现，不能扩大解释为单个机制的完全因果分离。

自涌现关联是条件预测关系。循环移位与BH校正仅在验证集筛选，最终留出不决定是否收录。未通过跨集合预测验证的关联继续保留。

## 待补工程信息

项目批准号及正式题目；真实隧道、断面、支护和接缝参数；节点里程与安装方向；传感器序列号、检定精度及计量不确定度；原始波形采样率和设备配置；时钟同步误差；真实损伤与巡检参考；无线包、重传、能耗及MCU运行记录。上述信息缺失不会用模拟值代填。

本轮已完成算法级实现与模拟验证。主动策略普遍优于轮询、跨区域协同稳定增益及现场闭环效果仍需独立证据，结题审核时应按正文对应表区分功能实现与性能效果。
'''
 (d/'修改记录与待确认事项.md').write_text(protocol,encoding='utf-8')
 goals=read(d/'goal_verification.json')['rows'];md=['# 三项结题指标对应与验证','', '| 指标 | 方法 | 代码与证据 | 验证结论 |','|---|---|---|---|']+['| '+' | '.join(r)+' |' for r in goals]
 (d/'结题指标对应与验证说明.md').write_text('\n'.join(md),encoding='utf-8')
 readme='''# Data0扩充、算法与结题实验交付

主要文档位于documents。CAVE_结题报告_合并稿保留旧报告的数据、参数、分布、预处理、风险、空间推断与巡检章节，并加入本轮理论与实验。CAVE_结题报告_理论与实验修订稿可直接合并进结题材料。两者提供Word、PDF、Markdown和离线HTML。

数据说明、文献设计、结题指标与修改记录分别独立交付。figures含16组中文图的SVG、PDF、320dpi PNG、绘图数据及来源索引。results保存全部开发、失败、最终留出、基线、消融、编码及统计输出。audit含原文件保护哈希、逐轨迹统计与可执行检查记录。

## 复现环境

主环境为项目research/.venv，依赖见research/data0_extension/requirements.txt。文档渲染另需python-docx、reportlab、Pillow、pypdf。字体使用Windows宋体、黑体、微软雅黑、Times New Roman与Cambria Math。官方基线由research/data0_extension/official_cores.py载入reports/data_report_v2/vendor，不依赖旧版study_data。

以下命令从项目根执行，已存在结果按运行器断点续算。原始历史数据和原Data0不重新生成。

```powershell
python research/data0_extension/generate.py
python research/data0_extension/fit.py
python research/data0_extension/run_suite.py tune
python research/data0_extension/run_suite.py test
python research/data0_extension/refine_fusion.py
python research/data0_extension/fusion_refinement.py
python research/data0_extension/module_studies.py fusion
python research/data0_extension/module_studies.py quality
python research/data0_extension/module_studies.py codec
python research/data0_extension/advanced_baselines.py
python research/data0_extension/quality_comparison.py
python research/data0_extension/robustness.py
python research/data0_extension/confirmatory.py
python research/data0_extension/module_studies.py --confirmatory fusion
python research/data0_extension/fusion_refinement.py --confirmatory
python research/data0_extension/module_studies.py --confirmatory quality
python research/data0_extension/advanced_holdout.py
python research/data0_extension/quality_comparison.py --confirmatory
python research/data0_extension/knowledge_study.py --confirmatory
python research/data0_extension/statistics.py
python research/data0_extension/validate.py
python research/data0_extension/figures.py
python research/data0_extension/author_report.py
python research/data0_extension/auxiliary_documents.py
python research/data0_extension/render_report.py
python research/data0_extension/validate_documents.py
```

audit.py用于首次建立原文件保护基线，交付后不要覆盖该基线。validate.py执行既有基线比较。若希望从空目录重建，请保留audit和literature的原始审查依据。正式结果以documents报告和results/statistics.json为准，勿将早期inspect输出或pilot_validation当作最终结果。

完整新数据约130MiB，可用生成配置重建。交付包将研究证据与完整数据分别打包，避免把潜在通道数、有效标量数与历史CSV行数混用。
'''
 (OUT/'README_CN.md').write_text(readme,encoding='utf-8');print('AUXILIARY DOCUMENTS DONE',flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
