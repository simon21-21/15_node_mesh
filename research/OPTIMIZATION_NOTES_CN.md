# 优化实验说明

本轮只新增独立研究模块，原采集、固件、前端、风险控制及原始数据均保持不变。所有场景为 `unknown`；状态、故障和预测指标分别对应统计模式、合成注入和未来观测，不等同于已标定的真实结构损伤。

## 验收口径

低值更优指标的相对改善为 `(基线−新方法)/基线`，高值更优指标为 `(新方法−基线)/基线`。例如准确率90%提高至92.8%，相对改善为3.11%，不是提高了3.11个百分点。

每项至少80%的固定指标达标，数量取向上整数。基线为同一指标上已运行的最强可比对照；零误差、无真值或代价不一致不计胜出。原始口径和基线归档保留于 `artifacts/optimization/contract.json` 与 `baseline/`，用户补充的10%/3%门槛记录于 `threshold_amendment.json`。

本轮将有上界分数的基线≥0.90定义为“本身很高”；将原误差最高1%的样本贡献至少50%平方误差的预测指标、含不可辨识正例的合成错时指标，以及训练中存在不足50例状态的知识预测定义为困难指标。这些是明确记录的工程判定规则，不是统计定理，也不是看到某项刚好成功后才从分母移除失败项。标准门槛严格超过相对10%，上述门槛严格超过相对3%。

原测试集在首轮研究中已被查看，因此本轮均为开发评估。训练、验证、校准、测试边界和数据掩码保留原样；当前结果不能包装为新的盲测或独立隧道现场验证。

## 失败原因与实际改进

- 预测原模型将未经限制的最后值直接加到网络修正上，质量门控无法阻断该通路。训练归一化中接近常数的通道又使偶发大值主导误差。新方法采用时序分位数、局部趋势与局部尺度等变的残差专家；后续比较了只利用输入窗口内已发生预测误差的水平/趋势切换。没有删除极端未来目标。
- 原点式质量头看不到重复、卡死和时移的序列结构。新方法结合完整输入序列、多尺度差分、重复一致性与显式合成模板特征，阈值在独立校准区间确定。模板特征针对当前合成故障协议；实际故障及真实结构事件缺少独立标注，学习输出仍用于复核。
- 原逐段索引和事件索引的字节开销超过压缩收益。新的通道稀疏粒存储将观测掩码打包，值与元数据采用可逆位异或预测和字节平面编码，再用相同的zlib压缩器。解码逐位核对全部观测，核对时间、来源行和启动段。
- 原融合码遇到一个超限残差便旁路整个向量。新方法采用更细的逐元素残差、少量超限元素旁路，以及基于编码端原模型输出的任务精化。所有精化值和共同模型成本均计费，没有访问未来测量标签。任务误差比较在原紧凑编码的字节上限内进行；不声称比无损原表示有更小的零重构误差。
- 原Markov状态预测没有利用窗口即将移出旧观测这一确定信息。新方法在冻结原有8个原型的前提下，推演窗口滑动后的状态统计，并在验证区间选择。比较对象仍是完全相同的状态标签和邻接窗口配对，不赋予状态损伤或空间传播语义。
- 主动选择将训练创新风险按振动、测距、倾角分别归一化，再结合仅由已揭示观测计算的数据年龄分配查询。全部策略使用同一预测器；固定查询次数，另列包括重复和拒收记录的报文成本。当前失败结果保留。

## 复现

在项目根目录运行；多个独立任务可以并行，文件归档和汇总应顺序执行。

```powershell
research\.venv\Scripts\python.exe -m research.optimize freeze
research\.venv\Scripts\python.exe -m research.optimize forecast
research\.venv\Scripts\python.exe -m research.optimize quality
research\.venv\Scripts\python.exe -m research.optimize_quality_patterns
research\.venv\Scripts\python.exe -m research.optimize codec
research\.venv\Scripts\python.exe -m research.optimize latent
research\.venv\Scripts\python.exe -m research.optimize knowledge
research\.venv\Scripts\python.exe -m research.optimize active
research\.venv\Scripts\python.exe -m research.optimize diagnose
research\.venv\Scripts\python.exe -m research.optimize summary
research\.venv\Scripts\python.exe -m unittest discover -s research\tests -v
research\.venv\Scripts\python.exe -m research verify
```

`OPTIMIZATION_CN.md` 为实际产物汇总。中间轮次保留在 `artifacts/optimization/*iteration*`；模型、预测、阈值网格、字节数、诊断证据和逐项验收均保存在该目录。尚未达到整项目标时，不将优化中的方法替换为原默认推理入口。
