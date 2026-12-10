> **2026-12-10 视觉联动补充：** 看板后台现可根据真实无人机病害遥测，向最近固定节点请求临时加强监测；新增来源配置、停用、节点确认与剩余时间显示。与地面规则风险标签分开。见 [联动说明](VISUAL_INSPECTION_CONTROL_CN.md)。

> **2026-12-10 更新：** 新增数据集管理和地面规则参考风险，保留节点 `SCTRL` 实际采集档位与基准显示。规则评分不驱动远程切档，标签不等于人工真值。见 [迁移说明](COLLEAGUE_MIGRATION_20261210_CN.md)。

> **2026-11-30长期监测更新：`monitor_v6_dual_timescale`。** 节点已接入快/慢时间记忆、可离线训练的门控映射和受保护在线输出层；正常基准仍唯一。权重、协方差与基准现在写入NVS并跨重启恢复，不再每次断电重新标定。无可信离线权重时明确使用未预训练的工程回退模式。训练数据审核、录制要求、导出部署和保存间隔见[长期模型说明](LONG_TERM_MODEL_CN.md)；旧版本验证报告不代表本版本的实机结果。

> **2026-11-24策略更新：当前固件为`oselm_v5_single_baseline`。** 每个传感器启动建立唯一正常参考；切SR/带宽不切换基准、不收集候选基准；振动先扫描频带再标定，频率加入第7维特征。下文涉及分档基准、候选审批、周期参考带宽复核和6维振动模型的描述属于旧版。当前流程、参数及限制以[唯一基准详解](SENSOR_ADAPTIVE_ACQUISITION_CN.md)为准；验证结果见[SINGLE_BASELINE_VALIDATION.json](SINGLE_BASELINE_VALIDATION.json)。

# Gateway 本地实时数据看板

`oselm_v4`固件按可信频率确定基础需求，异常最多增加2倍裕量。页面显示综合需求、
实际读回Hz及探测/参考档复核/切档状态。未知SR显示“当前档基准待验证”，隐藏该档
异常评分，采集数据仍正常上报。状态每15秒发送，短暂探测可能不会出现在网页快照中，
完整过程看节点串口`VRATE`和`LEARN`。网页不负责采集决策。实现见[OS_ELM_V4_CN.md](OS_ELM_V4_CN.md)。

这个工具会自动查找电脑串口上的 E290-HF gateway，读取 gateway 输出的 CSV 数据，在浏览器中实时显示 1–15 号节点，并同步保存到本地 CSV 文件。

## 启动

先将烧录了 `gateway` 环境的 E290-HF 通过 USB 连接电脑，然后在项目目录运行：

```powershell
python -m pip install -r requirements-dashboard.txt
python tools/gateway_dashboard.py
```

脚本默认使用 115200 波特率自动检查可用串口，并打开：

```text
http://127.0.0.1:8765
```

收到第一条节点数据后，会在项目的 `data` 目录创建：

```text
data/sensor_mesh_YYYYMMDD_HHMMSS.csv
```

每条记录都会附加电脑本地时间 `pc_time_iso`。脚本每写入一行就刷新文件，因此运行中也可以复制 CSV 做分析。

## 常用选项

指定串口：

```powershell
python tools/gateway_dashboard.py --serial-port COM7
```

只启动服务、不自动打开浏览器：

```powershell
python tools/gateway_dashboard.py --no-browser
```

没有硬件时预览界面：

```powershell
python tools/gateway_dashboard.py --demo
```

自定义保存目录和网页端口：

```powershell
python tools/gateway_dashboard.py --output-dir D:\mesh-data --http-port 9000
```

按 `Ctrl+C` 停止采集并关闭文件。

## 界面说明

- 顶部显示 gateway 连接状态、串口、在线节点数、累计数据包、预计单跳信道占用率和 CSV 保存位置。
- 节点 1–3 显示振动与距离，节点 4–6 显示振动与姿态角，节点 7–9 显示振动、温湿度和浸水原始值，节点 10–12 为振动与温湿度，节点 13–15 为振动、距离和水浸。
- 节点卡显示振动、位移、倾角的学习状态和“异常分数x/100”，该分数不是危险概率或距离偏差百分比；预热/标定时显示64点进度，故障或状态过期时显示未评分。WTVB02显示实际内部采样率和频带限制，SGF显示实际模式；HWT901B新增实际滤波带宽5/20/98 Hz及配置未确认/当前档基准待验证/参考复核状态，带宽不显示成内部采样率。温湿度、水浸固定1000ms读取，不参与学习。网页只设置0.5/1/3秒固定上报周期，不参与采集决策。
- 占用率按SF7、500 kHz、54字节单跳数据包估算，不包含Beacon、配置、学习状态包和Mesh中继。
- 最近45秒内收到数据的节点视为在线；内部采集状态每15秒发送一次，超过45秒显示过期。
- 无效传感器数据会根据 `valid_mask` 显示为 `—`，不会把占位零值误认为有效测量。
- “最近数据”表保留当前进程内最近 1000 条记录，页面显示最新 40 条；完整数据始终以 CSV 为准。

## 常见问题

- 显示“缺少 pyserial”：重新运行安装命令 `python -m pip install -r requirements-dashboard.txt`。
- 串口无法打开：关闭 PlatformIO Serial Monitor 或其他正在占用该 COM 口的软件。
- 自动发现失败：在页面右上角选择串口后点“连接”，或使用 `--serial-port COMx`。
- 串口已连接但没有节点：确认 gateway 和节点使用相同 LoRa 参数，并已烧录 `pio run -e gateway -t upload` 对应固件。
