# 近两年固定传感网络及可迁移方法调研

检索截止：2026-10-16；主要时间窗：2024-10-16至2026-10-16。以正式会议/期刊发表时间为主，另注明已核查的在线发表时间；不因搜索引擎抓取日期较新就将早年工作纳入。

本轮为方案前的广泛筛选与方法核查，整理20项核心及支撑工作。核查深度主要为官方论文集摘要、出版商摘要/预览、作者公开稿或机构存档；未声称已逐篇精读全部全文或完成复现。仅书目可核查的线索单列，不据此认定性能。

“直接相关”指固定多节点传感、土木结构监测或多源监测；“方法迁移”指通用异步时序、实验设计及故障鲁棒方法。通用算法在其他领域表现好，并不证明在本项目有效。这里的顶会/重点期刊按领域代表性选取，不将每个出版物都视作同一层级，也不提供未经核实的分区或排名。

## 1. 固定网络与主动观测

| 编号 | 工作与来源 | 已核查的核心内容 | 对项目的启示与适用边界 |
|---|---|---|---|
| R01 | **ENTS: Experiences in Co-Designed Environmental Sensing**，SenSys 2026。[作者项目页](https://jlab-sensing.github.io/ENTS/)、[作者摘要](https://www.jmadden173.com/news/2026/01/30/ents-paper.html)、[正式录用列表](https://sensys.acm.org/2026/main_program.html)，DOI 10.1145/3774906.3802780 | 面向真实环境的可扩展固定无线传感平台，强调与领域研究者协同设计和长期部署经验。核查项目与作者摘要。 | 直接相关。数据语义、维护、场景和可追溯性是研究基础；硬件平台本身不是本轮需要重建的成果。 |
| R02 | **Offload Rethinking by Cloud Assistance for Efficient Environmental Sound Recognition on LPWANs (ORCA)**，SenSys 2025。[作者公开稿与录用说明](https://arxiv.org/abs/2502.15285) | 在LPWAN资源约束下进行云辅助特征选择与端侧推理，兼顾通信条件和任务精度。核查作者摘要。 | 网络任务处理直接相关、音频机制需迁移。借鉴任务精度—成本权衡；当前CSV没有音频，不能照搬子频谱特征和能耗结论。 |
| R03 | **PhySense: Sensor Placement Optimization for Accurate Physics Sensing**，NeurIPS 2025。[官方论文集](https://proceedings.neurips.cc/paper_files/paper/2025/hash/332b4fbe322e11a71fa39d91c664d8fa-Abstract-Conference.html) | 联合稀疏物理场重建与传感器位置优化，使用生成模型、交叉注意力与受几何约束的位置优化。核查官方摘要及作者稿线索。 | 方法迁移。固定节点可借鉴重建目标驱动的观测选择；不能移动现有节点，也不能在没有全场参考时宣称全场重建精度。 |
| R04 | **DiffBED: Scaling Bayesian Experimental Design to High-Dimensions**，ICLR 2026。[官方论文集](https://proceedings.iclr.cc/paper_files/paper/2026/hash/d4f8c7e5b97eeda59a81cc736e0f43e1-Abstract-Conference.html) | 以生成先验约束高维实验设计的真实性，避免优化器利用似然模型缺陷获得虚假高收益。核查官方摘要。 | 方法迁移。主动策略须限制在真实节点、报文组合和可观测时间上；15节点离散选样不需要为此引入大规模图像扩散模型。 |
| R05 | **Bayesian Experimental Design via Score Matching**，UAI 2026，PMLR 337。[正式论文页](https://proceedings.mlr.press/v337/phillips26a.html) | 将信息增益中的部分估计困难通过独立分数匹配处理，以降低重复策略训练成本。核查官方摘要。 | 方法迁移。支撑参数导向的信息增益决策；仅当轻量估计成为瓶颈时考虑，不将额外生成训练列为默认必选项。 |

## 2. 异步时序与环境上下文

| 编号 | 工作与来源 | 已核查的核心内容 | 对项目的启示与适用边界 |
|---|---|---|---|
| R06 | **QuITE: Query-Based Irregular Time Series Embedding**，ICML 2026，PMLR 306。[正式论文页](https://proceedings.mlr.press/v306/lim26b.html) | 通过可学习查询聚合不规则多变量观测，为常用时序骨干提供表示，避免先生成插值数值。核查官方摘要与方法说明。 | 最匹配的编码候选。适配不同上报周期、节点缺失与异步采样；需额外处理传输延迟、节点能力和领域标识。 |
| R07 | **PYRREGULAR: A Unified Framework for Irregular Time Series, with Classification Benchmarks**，ICLR 2026。[官方论文集](https://proceedings.iclr.cc/paper_files/paper/2026/hash/878147474808c35add04cf4852d2c996-Abstract-Conference.html) | 统一不规则时间数据格式与分类评测，汇总多种不规则数据场景。核查官方摘要。 | 方法与数据规范迁移。借鉴时间、长度、缺失分离的表达；本任务以连续参数估计为主，不能直接套分类准确率。 |
| R08 | **TimeXer: Empowering Transformers for Time Series Forecasting with Exogenous Variables**，NeurIPS 2024。[官方论文集](https://proceedings.neurips.cc/paper_files/paper/2024/hash/0113ef4642264adc2e6924a3cbbdf532-Abstract-Conference.html)、[作者代码](https://github.com/thuml/TimeXer) | 区分目标序列与外生变量，融合时间块自注意力与变量间交叉注意力。核查官方摘要及公开稿部分实现说明。 | 方法迁移。温湿度作为结构响应上下文的强基线；网络注意力不能证明环境因果作用。 |

## 3. 故障鲁棒、多源融合与异常识别

| 编号 | 工作与来源 | 已核查的核心内容 | 对项目的启示与适用边界 |
|---|---|---|---|
| R09 | **From Faults to Features: Pretraining to Learn Robust Representations against Sensor Failures**，NeurIPS 2025。[官方论文集](https://proceedings.neurips.cc/paper_files/paper/2025/hash/e43ac0bc7daa066aa6861e2c04d5dfdc-Abstract-Conference.html) | 通过模拟常见传感器故障的自监督掩码预训练增强失效条件下的表示与预测。核查官方摘要。 | 方法迁移。支持按通道、连续段和整节点构造缺失；原验证为车辆动力学，需在隧道数据独立验证。 |
| R10 | **CATCH: Channel-Aware Multivariate Time Series Anomaly Detection via Frequency Patching**，ICLR 2025。[官方论文集](https://proceedings.iclr.cc/paper_files/paper/2025/hash/2b25c39788e5cf11d3541de433ebf4c0-Abstract-Conference.html)、[公开论文](https://proceedings.iclr.cc/paper_files/paper/2025/file/2b25c39788e5cf11d3541de433ebf4c0-Paper-Conference.pdf) | 频域分块与通道融合，通过优化发现有益通道关联并抑制无关通道影响。核查摘要及论文首页。 | 方法迁移、异常检测基线。仅在观测特征序列具足够连续时长时使用其频域机制；CSV幅值时间序列的频谱不等于结构原始振动频谱。 |
| R11 | **Low Rank Transformer for Multivariate Time Series Anomaly Detection and Localization**，ICLR 2026。[官方论文集](https://proceedings.iclr.cc/paper_files/paper/2026/hash/61c00c07e6d27285e4b952e96cc65666-Abstract-Conference.html) | ALoRa-T采用低秩注意力正则和异常评分，ALoRa-Loc将异常关联到具体变量。核查官方摘要。 | 方法迁移、定位基线。帮助评价异常来自哪个通道；变量定位仍不能直接判定结构损伤位置。 |
| R12 | **M²AD: Multi-Sensor Multi-System Anomaly Detection through Global Scoring and Calibrated Thresholding**，AISTATS 2025，PMLR 258。[正式论文页](https://proceedings.mlr.press/v258/alnegheimish25a.html) | 利用正常行为残差、混合模型与校准形成异构多传感系统的全局异常评分。核查官方摘要。 | 工业多传感直接相关。借鉴残差尺度与阈值校准；多个隧道节点不自动等价于多个独立工业资产。 |
| R13 | **Frequency enhanced vector quantized variational autoencoder for structural vibration response compression**，MSSP 224，2025，112136。[出版商页面](https://www.sciencedirect.com/science/article/pii/S0888327024010343)，DOI 10.1016/j.ymssp.2024.112136 | 使用时频特征和向量量化压缩结构振动响应，以重建响应和模态参数检验信息保持。核查出版商摘要及方法概述。 | 结构监测直接相关。借鉴离散紧凑编码与任务保持指标；本项目无高频波形，不能复用其模态验证结论。 |
| R14 | **Less Can Be More: Dictionary-driven reconstruction of full-field measurements from optimally configured sensor network**，MSSP 239，2025，113340。[NASA接受稿存档](https://ntrs.nasa.gov/citations/20250009273)，DOI 10.1016/j.ymssp.2025.113340 | 从受控激励下的稠密测量学习字典，再使用优化配置的稀疏测点恢复全场。核查机构摘要及公开接受稿片段。 | 结构监测直接相关。可作为字典/稀疏重建基线；本项目缺稠密场和受控参考，不能直接宣称实现同类全场恢复。 |
| R15 | **Effective structural impact detection and localization using convolutional neural network and Bayesian information fusion with limited sensors**，MSSP 224，2025，112074；公开存档注明2024-11-12发表。[NASA接受稿存档](https://ntrs.nasa.gov/citations/20250001125)，DOI 10.1016/j.ymssp.2024.112074 | 结合各节点模型与贝叶斯融合，在有限测点和误差条件下研究冲击检测与定位。核查机构摘要。 | 结构多节点融合直接相关。支持区分单节点判断与融合收益；本项目能否观测短促冲击受实际上报及传感特征限制。 |
| R16 | **Automated seismic event detection considering faulty data interference using deep learning and Bayesian fusion**，Computer-Aided Civil and Infrastructure Engineering，2025；首次在线2024-11-21。[出版商全文页面](https://onlinelibrary.wiley.com/doi/full/10.1111/mice.13377)，DOI 10.1111/mice.13377 | 面向多源、多故障监测数据中的真实地震事件识别，引入深度学习与贝叶斯融合。核查出版商摘要及页面。 | 结构监测直接相关。关键启示是把故障与真实物理事件分开；不把所有离群数据直接剔除。 |

## 4. 隧道应用、粒化与知识演化

| 编号 | 工作与来源 | 已核查的核心内容 | 对项目的启示与适用边界 |
|---|---|---|---|
| R17 | **Real-time on-site structural safety assessment of metro tunnel linings via WSN and edge computing**，Automation in Construction，2026。[出版商摘要](https://www.sciencedirect.com/science/article/abs/pii/S0926580525007514)、[作者机构存档](https://orca.cardiff.ac.uk/id/eprint/183877/)，DOI 10.1016/j.autcon.2025.106711 | 基于固定传感、检查信息及边缘网关形成隧道衬砌安全评价，并在上海地铁开展验证；包含变权模糊评价和边缘算法优化。核查出版商检索摘要，正文抓取受限。 | 隧道直接相关。系统完整性和现场验证值得借鉴；已有固定规则与融合框架不足以构成本项目算法创新。DOI中的2025不应直接当成卷期年份。 |
| R18 | **Causalities-multiplicity oriented joint interval-trend fuzzy information granulation for interval-valued time series multi-step forecasting**，Information Sciences 694，2025，121717。[出版商页面](https://www.sciencedirect.com/science/article/pii/S0020025524016311)，DOI 10.1016/j.ins.2024.121717 | 以联合区间—趋势信息粒和可解释模糊规则完成多步预测，保留区间内部与趋势信息。核查出版商摘要、定义及方法概述。 | 粒化方法迁移。支持趋势/不确定区间共同表达；论文中的规则“causalities”表述不能替代本项目因果识别证据。 |
| R19 | **TCD-Arena: Assessing Robustness of Time Series Causal Discovery Methods Against Assumption Violations**，ICLR 2026。[官方论文集](https://proceedings.iclr.cc/paper_files/paper/2026/hash/7d90f1e2591685c286d5d4b014b8c0f8-Abstract-Conference.html) | 系统研究时间序列因果发现对多种假设违背的鲁棒性。核查官方摘要。 | 评测方法迁移。知识图中的统计关系要经条件分析、负对照和跨会话验证；短时异步观测不足以自动证明结构因果机制。 |
| R20 | **Pipeline deformation prediction based on multi-source monitoring information and novel data-driven model**，Engineering Structures 337，2025，120461。[出版商页面](https://www.sciencedirect.com/science/article/abs/pii/S0141029625008521)，DOI 10.1016/j.engstruct.2025.120461 | 结合长标距FBG及沉降等多源监测进行变形预测。核查出版商题名、摘要和亮点；不使用推荐文章部分作为本文结果。 | 管线结构多源监测支撑。提示目标参数应明确、各类来源需对应物理含义；其FBG与沉降配置不能与现有测距/倾角等同。 |

## 5. 补充线索与核查限制

以下不计入上表20项，不用于宣称本方案优于现有工作：

- **Multi-Scale Information Granule-Based Time Series Forecasting Model With Two-Stage Prediction Mechanism**，IEEE Transactions on Fuzzy Systems 33(3)，2025，982–996，DOI [10.1109/TFUZZ.2024.3502775](https://doi.org/10.1109/TFUZZ.2024.3502775)。[IEEE条目](https://ieeexplore.ieee.org/document/10759094/)本轮未返回可用正文；详细技术核查待完成。
- **Information Granule-Based Time Series Prediction via Synergizing Multiscale and Multitype Information Granulations**，IEEE Transactions on Fuzzy Systems，2026，DOI [10.1109/TFUZZ.2026.3650805](https://doi.org/10.1109/TFUZZ.2026.3650805)。检索发现的书目线索，尚未完成出版商正文核查。
- **Causal Bayesian optimization for sensor placement and deconfounding in structural health monitoring**，MSSP，2026，DOI [10.1016/j.ymssp.2026.114895](https://doi.org/10.1016/j.ymssp.2026.114895)。出版商检索结果可见，直接访问受限；在线日期及完整假设尚待核查，不作为已精读的核心方法。
- **Longan: Ultra-Low-Power, Long-Range LoRa Receiver for LPWANs**，SenSys 2026，DOI [10.1145/3774906.3802753](https://doi.org/10.1145/3774906.3802753)。[官方列表](https://sensys.acm.org/2026/main_program.html)确认题名及录用，未核查全文；它针对接收机硬件，本轮保持既有硬件/协议时不列为实现路线。
- **Review of state-of-the-art in structural health monitoring of tunnel engineering**，Smart Underground Engineering，2025。[期刊公开稿](https://journal.hep.com.cn/sue/EN/PDF/10.1016/j.sue.2025.05.004)。仅用于领域背景，不能将综述本身当作新算法的原创证据。

检索也覆盖SenSys/IPSN/IoTDI关联入口及TOSN、IoT Journal等线索，未将相关性弱、仅找到二手介绍或超出时间窗的文章填入核心表。SenSys 2026已合并此前SenSys、IPSN与IoTDI社区，参见[官方说明](https://sensys.acm.org/2026/)，因此不把2026年不存在的独立届次论文虚构进综述。

## 6. 研究判断与方案取舍

以下为基于文献与本地数据的设计判断，不是论文原文中的结论：

1. **固定网络仍可主动感知**：优化节点/时间的观测选择，目标是参数估计信息量；节点位置优化和物理主动激励不属于本轮动作空间。
2. **异步与观测质量比加大模型更先决**：不同上报周期、重复报文、语义异常、混合场景与单位变化会使常规随机划分产生虚高结果。
3. **融合、压缩与剔除需要共同约束**：只压低重建均方误差可能抹掉少见真实事件；只用离群分数删除数据可能将结构异常当作坏数据。
4. **创新假设应围绕统一目标**：以“参数信息增益—质量解耦—事件保持粒化”的联合机制为候选创新，分别通过同预算对比及消融证实贡献；不把现有模块改名组合就视作首创。
5. **知识自涌现必须能被否证**：知识条目需有来源、支持度、留出验证与失效机制，其价值以是否改善后续感知为准。
6. **现有数据可启动原型但证据有限**：混合场景需补齐来源映射，短时数据不能支撑长期演化结论，缺少独立物理参考时不能承诺结构真实参数精度。

确认后实施时，优先复核选定基线的完整方法、代码、依赖和许可；本文未下载或执行任何外部论文代码。
