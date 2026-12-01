# Kaggle分析与近两年方法调研



调研15个Kaggle项目/获奖复盘，其中8份检查完整笔记源码，另读取冠军作者完整技术复盘。赞数是检索索引快照，笔记奖牌和竞赛排名分开记录。外部论文的基准成绩不作为Dataset0成绩。



## Kaggle图形调研



### K01 Time Series forecasting with XGBoost

作者：Rob Mulla。检索票数：2220；笔记奖牌：Gold；检查深度：页面与索引。

来源：https://www.kaggle.com/code/robikscube/tutorial-time-series-forecasting-with-xgboost

图形分析：时间划分、预测全景与局部窗口。对应章节：11、21。



### K02 Time Series Forecasting with XGBoost (pt2)

作者：Rob Mulla。检索票数：1334；笔记奖牌：Gold；检查深度：页面与索引。

来源：https://www.kaggle.com/code/robikscube/pt2-time-series-forecasting-with-xgboost

图形分析：时间回测、误差诊断。对应章节：实验预测。



### K03 Seismic data EDA and baseline

作者：Andrew Lukyanenko。检索票数：751；笔记奖牌：Gold；检查深度：源码。

来源：https://www.kaggle.com/code/artgor/seismic-data-eda-and-baseline

图形分析：信号全景与局部放大、小多图、预测对照。对应章节：6、11、18。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/LANL-Earthquake-Prediction/Andrew%20Lukyanenko/seismic-data-eda-and-baseline.ipynb

镜像blob SHA：ff6f3095aeb99fa45609dbabc8495a416856d7c6



### K04 LANL Earthquake EDA and Prediction

作者：Gabriel Preda。检索票数：1571；笔记奖牌：Gold；检查深度：源码。

来源：https://www.kaggle.com/code/gpreda/lanl-earthquake-eda-and-prediction

图形分析：时域概览、统计特征分布与关系。对应章节：6、12、17。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/LANL-Earthquake-Prediction/Gabriel%20Preda/lanl-earthquake-eda-and-prediction.ipynb

镜像blob SHA：2eb972e8e64286f233ea570154bcafedcf59174c



### K05 Feature selection, model interpretation and more

作者：Andrew Lukyanenko。检索票数：435；笔记奖牌：Gold；检查深度：源码。

来源：https://www.kaggle.com/code/artgor/feature-selection-model-interpretation-and-more

图形分析：模型误差分布、并排比较。对应章节：实验对比。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/LANL-Earthquake-Prediction/Andrew%20Lukyanenko/feature-selection-model-interpretation-and-more.ipynb

镜像blob SHA：8e007c40b9c48816a79500d49de175dc7cee1c75



### K06 Time Series Classification with LSTMs | Sensor EDA

作者：Kelli Belcher。检索票数：237；笔记奖牌：Gold；检查深度：源码。

来源：https://www.kaggle.com/code/kellibelcher/time-series-classification-with-lstms-sensor-eda

图形分析：分组密度、传感器轨迹、三角相关矩阵。对应章节：3、6、17。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/tabular-playground-series-apr-2022/Kelli%20Belcher/time-series-classification-with-lstms-sensor-eda.ipynb

镜像blob SHA：e505c64c028689ffe276c051d92fdaac6dcaa2c1



### K07 ASHRAE: deep exploratory data analysis

作者：corochann。检索票数：None；笔记奖牌：未核实；检查深度：源码。

来源：https://www.kaggle.com/code/corochann/ashrae-deep-exploratory-data-analysis

图形分析：对数分布、分组日轨迹、缺失概览。对应章节：6、9、11。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/ashrae-energy-prediction/corochann/ashrae-deep-exploratory-data-analysis.ipynb

镜像blob SHA：c6019c35dc565dbe938b7623568b646775dd82ba



### K08 ASHRAE: interactive data visualization with plotly

作者：corochann。检索票数：None；笔记奖牌：未核实；检查深度：源码。

来源：https://www.kaggle.com/code/corochann/ashrae-interactive-data-visualization-with-plotly

图形分析：时间联动、天气与响应对齐。对应章节：11、18。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/ashrae-energy-prediction/corochann/ashrae-interactive-data-visualization-with-plotly.ipynb

镜像blob SHA：842ccf4db415153d1033474d5307f0c31bbe12c0



### K09 ASHRAE - EDA and Preprocessing

作者：Gunes Evitan。检索票数：None；笔记奖牌：未核实；检查深度：源码。

来源：https://www.kaggle.com/code/gunesevitan/ashrae-eda-and-preprocessing

图形分析：时段缺测矩阵、日历热图、处理前后对比。对应章节：9、18。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/ashrae-energy-prediction/Gunes%20Evitan/ashrae-eda-and-preprocessing.ipynb

镜像blob SHA：0bc78e330d425abae0b11836dd9beef7c7ceb2f7



### K10 ASHRAE - UCF Spider and EDA (Full Test Labels)

作者：Gunes Evitan。检索票数：242；笔记奖牌：Gold；检查深度：源码。

来源：https://www.kaggle.com/code/gunesevitan/ashrae-ucf-spider-and-eda-full-test-labels

图形分析：跨年份分布与时间面板；只借鉴图形语法。对应章节：12。

检查源码：https://github.com/sajedjalil/Data-Science-Pipeline-Detector/blob/main/dataset/ashrae-energy-prediction/Gunes%20Evitan/ashrae-ucf-spider-and-eda-full-test-labels.ipynb

镜像blob SHA：ea0deec9662387d0534b5ff2d3c4e0e150eecfdc



### K11 Sensor Pulse | Viz & EDA for BFRB Detection

作者：tarundirector。检索票数：483；笔记奖牌：Gold；检查深度：页面与索引。

来源：https://www.kaggle.com/code/tarundirector/sensor-pulse-viz-eda-for-bfrb-detection

图形分析：多传感器 EDA 的组织。对应章节：图形审阅背景。



### K12 M5 Forecasting - an interactive EDA

作者：headsortails。检索票数：None；笔记奖牌：Gold；检查深度：页面与索引。

来源：https://www.kaggle.com/code/headsortails/back-to-predict-the-future-interactive-m5-eda

图形分析：分层时间序列与分布概览。对应章节：图形审阅背景。



### K13 LANL Earthquake Prediction — 1st place solution

作者：Philipp Singer / The Zoo。检索票数：None；笔记奖牌：竞赛冠军；检查深度：作者完整技术复盘。

来源：https://www.kaggle.com/c/LANL-earthquake-Prediction/discussion/94390

图形分析：用特征分布与KS统计比较训练和测试；少量互补特征；误差与分布一起解释。对应章节：12、17、算法对比。



### K14 VSB_1st_place_solution

作者：mark4h。检索票数：293；笔记奖牌：Gold；检查深度：页面与索引；正文未取得。

来源：https://www.kaggle.com/code/mark4h/vsb-1st-place-solution

图形分析：仅用于高排名信号项目来源登记，未推断未读图形。对应章节：排名样本登记。



### K15 LANL Earthquake Prediction — 9th place solution

作者：mykper。检索票数：None；笔记奖牌：未核实；检查深度：获奖复盘页面；正文未取得。

来源：https://www.kaggle.com/competitions/LANL-Earthquake-Prediction/writeups/mykper-9th-place-solution

图形分析：登记排名复盘来源；不纳入源码图形总结。对应章节：排名样本登记。



## 近两年方法矩阵



### R01 TimeFilter: Patch-Specific Spatial-Temporal Graph Filtration for Time Series Forecasting

ICML，2025。

https://proceedings.mlr.press/v267/hu25ac.html

方法要点：片段级时空图过滤；选择局部依赖。

本项目使用：官方模型实际训练；更小配置、Huber任务适配。



### R02 CATCH: Channel-Aware Multivariate Time Series Anomaly Detection via Frequency Patching

ICLR，2025。

https://arxiv.org/abs/2410.12261

方法要点：频率片段、跨通道掩膜、重建异常分数。

本项目使用：官方核心实际训练；单通道末端质量分数任务适配。



### R03 Adaptive Sampling for Spatiotemporal Anomaly Monitoring in Wireless Sensor Networks

IEEE ISSC accepted / arXiv，2026。

https://arxiv.org/abs/2607.15235

方法要点：KF不确定度、哨兵GLR、邻域唤醒。

本项目使用：主动采集策略依据；未复现该文基准。



### R04 M²AD: Multi-Sensor Multi-System Anomaly Detection through Global Scoring and Calibrated Thresholding

AISTATS，2025。

https://proceedings.mlr.press/v258/alnegheimish25a.html

方法要点：残差全局评分与异构阈值校准。

本项目使用：阈值校准方法调研；未复现。



### R05 HDT: Hierarchical Discrete Transformer for Multivariate Time Series Forecasting

AAAI，2025。

https://ojs.aaai.org/index.php/AAAI/article/view/32057

方法要点：向量量化离散表征与层级预测。

本项目使用：VQ融合精简设计依据；本项目VQ不是HDT。



### R06 Finding Time Series Anomalies Using Granular-Ball Vector Data Description

AAAI，2026。

https://ojs.aaai.org/index.php/AAAI/article/view/39722

方法要点：密度驱动粒球与最近原型异常描述。

本项目使用：粒化方案设计依据；未复现GBOC。



### R07 Learn hybrid prototypes for multivariate time series anomaly detection

ICLR，2025。

https://proceedings.iclr.cc/paper_files/paper/2025/hash/8514a5203b87cba5e440bd62ab18f2b4-Abstract-Conference.html

方法要点：点、片段、周期多尺度异常与原型。

本项目使用：多尺度原型调研；未复现。



### R08 An Anomaly Node Detection Method for Wireless Sensor Networks Based on Deep Metric Learning with Fusion of Spatial–Temporal Features

Sensors 25(10):3033，2025。

https://pmc.ncbi.nlm.nih.gov/articles/PMC12114998/

方法要点：无线传感器时空关系与异常判别。

本项目使用：WSN专向相关工作；未复现。



### R09 A Novel Spatiotemporal Correlation Anomaly Detection Method Based on Time-Frequency-Domain Feature Fusion and a Dynamic Graph Neural Network in Wireless Sensor Network

arXiv preprint，2025。

https://arxiv.org/abs/2503.00036

方法要点：时频特征融合、动态图异常分析。

本项目使用：WSN专向相关工作；未复现；预印本。



### R10 Efficient edge intelligence for onboard data anomaly classification in wireless structural health monitoring using knowledge distillation on low-cost IoT nodes

Structural Health Monitoring，2025。

https://doi.org/10.1177/14759217251349533

方法要点：边缘端知识蒸馏、结构监测异常。

本项目使用：SHM边缘部署调研；未复现。



### R11 Distributed edge intelligence for structural dynamic response estimation using knowledge distillation and data fusion

Engineering Structures 335:120406，2025。

https://doi.org/10.1016/j.engstruct.2025.120406

方法要点：分布式边缘结构响应分析。

本项目使用：SHM协同监测调研；未复现。



### R12 Smart adaptive trigger sensing powered by edge intelligence and digital twin for energy-efficient wireless Structural Health Monitoring

Mechanical Systems and Signal Processing，2025。

https://www.sciencedirect.com/science/article/pii/S0888327025012385

方法要点：部分观测下自适应触发与成本。

本项目使用：主动感知相关工作；未复现。



### R13 ASOCIDA: adaptive self-optimizing approach for anomaly detection and collaborative isolation in wireless sensor networks

Ad Hoc Networks，2025。

https://www.sciencedirect.com/science/article/pii/S1570870525002070

方法要点：无线节点协同与异常检测。

本项目使用：WSN专向相关工作；未复现。



### R14 Adaptive edge intelligence for rapid structural condition assessment using a wireless smart sensor network

Engineering Structures 326:119520，2025。

https://www.sciencedirect.com/science/article/pii/S0141029624020820

方法要点：GPR与统计过程控制；节点独立运算和多节点协同。

本项目使用：主动感知及SHM边缘计算调研；未复现。



### R15 WSN-Based Multi-Sensor System for Structural Health Monitoring

Sensors 25(14):4407，2025。

https://www.mdpi.com/1424-8220/25/14/4407

方法要点：无线多传感器集成、结构健康监测采集链。

本项目使用：多源设备与数据链设计调研；未复现。



## 本版图形决策

连续变量采用小提琴与箱体叠加，尾部不删。演化采用同时间轴小多图。时空估计并排展示均值与标准差。经验相关与假设核分开。算法比较显示每个种子。压缩同时计算载荷与模型开销。

## 写作参考

版式与章节组织参考桌面科技报告.pdf，共39页。理论段落采用目标、模型、变量定义和作用解释；实验段落采用设置、图表结果和研究含义。中文宋体，英文Times New Roman，正文12pt，标题16/14pt。

