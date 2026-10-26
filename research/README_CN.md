# 独立多源协同感知研究模块

全部实现和产物位于本目录。原有采集、固件、前端、风险控制程序、依赖文件及data目录保持原样，不连接串口、不发送控制命令。

本轮按用户补充要求将所有场景统一设为unknown；研究时间变化和多节点统计协同，弱化空间关系及外界扰动机制。没有独立测量真值，不将传感器预测误差解释为结构真实参数精度。

## 已实现内容

- 只读数据快照、原有文件哈希核对、历史CSV审计及版本分区。
- 节点/掩码/量程语义检查、传感器块完整性检查、源时钟异常隔离、去重、重启/回绕区分、原始行号追溯。
- 32秒上下文、3秒预测的purged时间划分；独立训练、验证、校准、测试分区。只使用训练数据拟合归一化。
- 异步查询编码、模态质量门控、节点统计注意力、向量量化表示、Student-t连续参数预测和经验区间校准。
- 参数创新协方差与信息增益驱动的节点报文选择；因果回放中先决定动作，再揭示下一时刻真实记录。
- 至少融合振动、距离、倾角三源，并纳入温湿度及水浸上下文。水浸只作为二元上下文和原值保存，本批有效水浸值缺少状态变化，未训练或验证水浸事件预测。
- 事件保持的有误差界趋势粒化及码率选择；粒化不划算时回退完整数组的无损压缩，避免增加存储。
- 学习到的融合表示使用码本+int8残差编码，并保留溢出残差；可解码回参数预测。融合表示压缩与完整原始观测压缩分别报告。
- 高置信语义故障隔离，学习分数仅输出待复核候选；合成尖峰、漂移、卡死和错时分别评估。
- 增量状态原型、滞后预测关联、块置乱负对照、多重检验和CSV证据索引；不生成物理空间传播或损伤因果结论。

该实现参考方案中的研究思想，是本项目自定义模型，不是对QuITE、CATCH或其他论文的完整复现。尚未复现的论文基线不列作已完成实验。

## 运行

在项目根目录打开PowerShell，使用项目内已有独立环境：

```powershell
.\research\run_research.cmd predict
.\research\run_research.cmd decode-latents
.\research\run_research.cmd report
.\research\run_research.cmd verify
```

`predict`输出`research/artifacts/prediction.json`，列出距离变化、倾角变化和振动响应的未来估计、经验区间、观测支持及数据年龄；默认对冻结数据集最后一个可评价窗口预测，不访问预测时距内的目标值。

重跑完整流程：

```powershell
.\research\run_research.cmd audit
.\research\run_research.cmd build-dataset
.\research\run_research.cmd run-suite --workers 3 --epochs 35 --device cpu
.\research\run_research.cmd evaluate --device cpu
.\research\run_research.cmd replay --device cpu
.\research\run_research.cmd granulate
.\research\run_research.cmd faults --device cpu
.\research\run_research.cmd discover
.\research\run_research.cmd report
.\research\run_research.cmd verify
```

7个正式训练任务包含3个主动模型随机种子、1个GRU基线，以及无统计图融合、无质量门控、无量化的3个消融。`--workers`控制独立训练进程数，每进程2个PyTorch CPU线程。验证选择检查点，校准分区拟合区间，测试分区仅用于评价。

本轮GPU版依赖下载出现低速和断连，实际使用CPU版PyTorch并行完成训练；不能将本轮记录称为GPU实验。若另行安装官方CUDA版PyTorch且CUDA自检成功，可将`--device cpu`改成`--device auto`，8GB显存建议最多2个GPU训练进程。

首次在其他环境安装：

```powershell
python -m venv research\.venv
research\.venv\Scripts\python.exe -m pip install -r research\requirements-research.txt
```

精确运行依赖见`requirements-lock.txt`。该锁文件反映本机CPU训练环境。迁移时需连同`artifacts/snapshot/`及快照清单保留数据；环境和数据均不上传外部服务。

## 输出与检查

| 路径 | 内容 |
|---|---|
| `RESULTS_CN.md` | 根据实际运行生成的结果、目标是否满足及限制 |
| `artifacts/snapshot_manifest.json` | 快照截止时间、完整行截断说明和文件哈希 |
| `artifacts/protected_files.json` / `integrity.json` | 原有代码与文档基线及核对结果 |
| `artifacts/audit.json` | 所有历史CSV审计，包括未纳入训练的文件 |
| `artifacts/dataset/observations.npz` | 数值、掩码、数据年龄、会话、源行、源启动段、时间划分和训练归一化 |
| `artifacts/dataset/quarantine.jsonl` | 确定性语义故障隔离记录，保留源文件、行号和原值 |
| `artifacts/dataset/manifest.json` | 数据卡、划分、来源、参考定义及未验证项目 |
| `artifacts/models/*/best.pt` | 绑定数据集SHA-256的模型检查点 |
| `artifacts/models/*/run.json` / `history.json` | 设备、种子、参数量、轮次选择、耗时、训练曲线 |
| `artifacts/evaluation/metrics.json` | 各基线、模型、区间、缺失实验及模态消融结果 |
| `artifacts/evaluation/replay.json` | 同条件回放、实际记录报文成本、观测减少和误差变化 |
| `artifacts/processing/codec.json` | 完整观测压缩，包含事件旁路及无损回退 |
| `artifacts/processing/latent_codec.json` | 融合表示压缩与解码参数误差，明确模型依赖成本 |
| `artifacts/processing/faults.json` | 合成故障结果，未声称具有真实事件真值 |
| `artifacts/knowledge/` | 状态粒、关系证据、原型及复现评价 |
| `artifacts/figures/` | 静态训练和比较图 |

正确性检查：

```powershell
research\.venv\Scripts\python.exe -m unittest discover -s research\tests -v
```

原有风险代码通过离线纯计算适配器作为`original_rules`对照：不启动线程，不传入控制发送器，并使用各会话保存的原始配置和独立虚拟时钟。500ms档在1秒记录支持上限下按1秒评价。`rule_proxy`另列为简化启发式，不冒充精确原控制器。

## 解释结果的边界

- CSV声明单位和会话V4元数据是本轮单位依据，尚无硬件对照证明历史实机单位正确；没有自动猜测旧数据缩放。
- 数据异常可能与真实变化重合，学习模型不会自动删除所有高分记录。`training_eligible`旧标签也不直接当作最终物理质量。
- 倾角、测距使用每节点每源启动首个有效值作为观测参考。测距目标、安装方向和基准是否固定未知。
- 时间划分避免重叠窗口泄漏，但只有少数独立会话；块重采样区间仍不等于跨工点泛化保证。
- 原始记录不足支持任意反事实采样或高频原始波形重建；回放成本不等于已测实机节能。
- “观测减少30%、误差增幅≤5%”与“相同压缩器下≥3倍”是需要实测检验的研究目标，未达标时报告会保留失败结论。
- 状态原型和关联用于时间模式解释，不能从注意力或聚类自动生成损伤、沉降等物理标签。
