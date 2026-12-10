> **2026-12-01 模型更新：** 当前代码已改为 V7 深度因果时序卷积网络。最新网络结构、训练部署与对比见 [深度网络报告](docs/deep_model_comparison/README.md)。本文中的 V6 / OS-ELM / 浅层模型说明为历史描述；硬件与协议内容请结合新版核对。

> **2026-11-30长期监测更新：`monitor_v6_dual_timescale`。** 节点已接入快/慢时间记忆、可离线训练的门控映射和受保护在线输出层；正常基准仍唯一。权重、协方差与基准现在写入NVS并跨重启恢复，不再每次断电重新标定。无可信离线权重时明确使用未预训练的工程回退模式。训练数据审核、录制要求、导出部署和保存间隔见[长期模型说明](LONG_TERM_MODEL_CN.md)；旧版本验证报告不代表本版本的实机结果。

> **2026-11-24策略更新：当前固件为`oselm_v5_single_baseline`。** 每个传感器启动建立唯一正常参考；切SR/带宽不切换基准、不收集候选基准；振动先扫描频带再标定，频率加入第7维特征。下文涉及分档基准、候选审批、周期参考带宽复核和6维振动模型的描述属于旧版。当前流程、参数及限制以[唯一基准详解](SENSOR_ADAPTIVE_ACQUISITION_CN.md)为准；验证结果见[SINGLE_BASELINE_VALIDATION.json](SINGLE_BASELINE_VALIDATION.json)。

# 节点端自适应采集：当前策略oselm_v4

节点1–15已统一使用OS-ELM非线性在线预测、20秒频率证据有效期、按SR隔离的振动基准、参考档复核及有限采样裕量。

完整实现、参数、状态与烧录验证说明见[OS_ELM_V4_CN.md](OS_ELM_V4_CN.md)。

重新生成的[框图及复现实例](docs/adaptive_sampling/README_CN.md)包含节点总流程、WTVB02调频流程、OS-ELM内部结构，提供PNG与SVG。

服务端不处理采集决策。温湿度和水浸固定1000ms读取；SGF、倾角和振动分别独立学习；无线上报按网页设置固定调度。

2026-11-05新增：[HWT901B滤波带宽控制](HWT_BANDWIDTH_CONTROL_CN.md)。节点4–6按学习需求选择5/20/98 Hz，带读回、迟滞及分带宽基准保护；它不是内部采样率调节。需重新烧录对应节点，并使用新版看板。

设备需按各自编号烧录后生效。启动串口应出现`LEARNING,version=oselm_v4,model=OS_ELM,hidden=12`。仅刷新网页不会更新ESP32固件。

旧策略的说明和问题核查已保存在[frequency_v3历史目录](docs/adaptive_sampling/archive_frequency_v3/NODE_LEARNING_CN.md)，用于回顾此前实现。
