# 优化阶段补充核查

为检验小样本时序模型的局限，补充了公开预训练对照。它们不是隧道结构真值模型，也不能替代固定网络的实测验证。

- **Chronos-2: From Univariate to Universal Forecasting**，2025年技术报告。[作者论文](https://arxiv.org/abs/2510.15821)、[官方代码](https://github.com/amazon-science/chronos-forecasting)。支持多变量及协变量预测。本项目先测试2800万参数的[官方Chronos-2-Small模型](https://huggingface.co/autogluon/chronos-2-small)，在本地对每个预测时刻建立单独的变量组，禁止不同预测窗口之间交换信息，不提供未来协变量。
- **TiRex: Zero-Shot Forecasting Across Long and Short Horizons with Enhanced In-Context Learning**，NeurIPS 2025。[正式论文](https://proceedings.neurips.cc/paper_files/paper/2025/file/5356603f9c47399adfd372f77a677057-Paper-Conference.pdf)、[作者代码](https://github.com/NX-AI/tirex)。使用xLSTM进行零样本预测，作为进一步比较候选。当前未报告其本地实验结果；作者仓库注明测试平台为Linux和MacOS，不能直接声称Windows运行已验证。

Chronos代码核查发现，`predict_quantiles`第二个返回值虽命名为mean，实际返回0.5分位数。因此本项目将其标为point/median，不解释成条件期望。源码依据为[官方预测接口实现](https://github.com/amazon-science/chronos-forecasting/blob/main/src/chronos/chronos2/pipeline.py)。

基础模型权重只下载到本地，传感数据不上传。公开模型修订与文件SHA-256记录于 `artifacts/foundation/provenance.json`；独立依赖锁定于 `requirements-foundation-lock.txt`。独立环境通过本地pth只读复用原研究环境的基础科学库；迁移机器时应重新建立环境及路径，不依赖原机器的绝对路径。

外部大规模预训练的成本与本地小模型不同，结果单独列示。不能仅凭更大预训练模型的成绩宣称同训练预算优势，也不将开发集对照包装为独立现场泛化结论。
