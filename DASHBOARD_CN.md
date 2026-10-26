# Gateway 本地实时数据看板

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

顶部增加“实时监控 / 数据集”切换。实时监控保留现有节点卡片、配置和最近数据；
数据集页面地址为 `http://127.0.0.1:8765/#dataset`。

### 本次采集的数据集页面

- 自动纳入本次收到数据的节点，无需指定五个节点或填写节点清单。节点离线后仍保留其累计数据。
- 显示保存记录数、独立样本数、可训练样本数，以及无效 / 基线建立中记录数。
- 实时直方图默认展示风险分数，标出当前配置中的正常、关注、高风险区间。
  可切换节点、最近 5 / 30 分钟或本次累计、数量 / 百分比，以及全部记录 / 独立样本 / 可训练样本。
- 同一图可切换振动速度、加速度、位移、距离、相对安装基准的倾角偏差、环境温湿度、水浸状态。
  振动指标取三轴绝对值最大值。缺失或无效的该指标不进入对应分布。
  背景表示单指标的风险分数区间，柱色表示综合即时分数区间；其他指标也可能触发风险。
  多节点阈值或水浸基准不同时，选择单个节点查看相应背景区间。
- 实际风险等级另行统计，保留原分析器的多条确认与降级延迟，可能不同于当条记录的分数区间。
  风险原因支持同时保存多个标签。
- 每秒读取后端统计。刷新浏览器不会清零；重启 Python 采集程序开启新会话，不导入历史 CSV。
  原始记录写入后由风险线程逐条关联标签；少量待标注记录会在页面显示，正常退出时处理完已接收记录。

收到第一条数据后，`data` 目录新增以下同名前缀的会话文件（时间戳包含微秒以避免覆盖）：

| 文件 | 内容 |
|---|---|
| `sensor_mesh_时间戳.csv` | 现有原始 CSV 格式 |
| `sensor_mesh_时间戳_labeled.csv` | 完整原始字段及逐条标签 |
| `sensor_mesh_时间戳_session.json` | 本次实际风险配置、节点基线、标签口径和文件位置 |
| `sensor_mesh_时间戳_dataset.sqlite3` | 磁盘统计索引，避免受网页最近记录容量限制 |

页面可下载前三种文件。带标签 CSV 的 `record_id` 对应原始 CSV 的第几条数据记录（不计表头）。
新增标签字段包括：

| 字段 | 含义 |
|---|---|
| `source_epoch` / `is_unique_sample` | 推断的节点启动批次 / 是否为独立样本 |
| `sample_quality` | `ready`、`warming_up`、`invalid`、`unsupported` |
| `training_eligible` | 独立样本，必需传感器数据完整、有限且基线已建立时为 1 |
| `risk_score` / `score_band` | 即时 0–100 分数 / 分数区间 |
| `risk_level` | 带确认和降级延迟的实际等级 |
| `risk_types` / `risk_reasons` | JSON 数组形式的多标签风险类型 / 原因 |
| `baseline_ready` / `angle_baseline` / `leak_baseline` | 当时的基线状态及参考值 |

独立样本按节点 ID、推断启动批次、`sample_uptime_ms` 去重。固件没有硬件启动 ID，
启动批次通过采样时间明显回退且序号从低值重新开始推断；重启、乱序等复杂场景应结合原始字段复核。
“可训练”只表示通过上述数据质量筛选，不代表人工确认的真实风险类别。
规则标签依据当前 `tools/risk_config.json` 和运行时基线生成，会话 JSON 保留配置副本。
标签写入失败会在数据集页面提示，原始采集和原有风险控制继续运行。
`--demo` 产生的会话标记为演示数据，应使用单独的 `--output-dir` 与实测数据区分。

### 实时监控页面

- 顶部显示 gateway 连接状态、串口、在线节点数、累计数据包、预计单跳信道占用率和 CSV 保存位置。
- 节点 1–3 显示振动与距离，节点 4–6 显示振动与姿态角，节点 7–9 显示振动、温湿度和浸水原始值，节点 10–12 为振动与温湿度，节点 13–15 为振动、距离和水浸。
- 每张节点卡固定显示“采样模式：自适应”，并可选择 0.5/1/3 秒固定上报周期。点击“应用”后先显示等待确认，收到节点 ACK 后才显示“已生效”。
- 占用率按 SF7、500 kHz、54 字节单跳数据包估算，不包含 Beacon、配置包和 Mesh 中继。
- 最近 12 秒内收到数据的节点视为在线。
- 无效传感器数据会根据 `valid_mask` 显示为 `—`，不会把占位零值误认为有效测量。
- “最近数据”表保留当前进程内最近 1000 条记录，页面显示最新 40 条；完整数据始终以 CSV 为准。

## 常见问题

- 显示“缺少 pyserial”：重新运行安装命令 `python -m pip install -r requirements-dashboard.txt`。
- 串口无法打开：关闭 PlatformIO Serial Monitor 或其他正在占用该 COM 口的软件。
- 自动发现失败：在页面右上角选择串口后点“连接”，或使用 `--serial-port COMx`。
- 网关屏幕显示 Active 而网页无更新：Active 是网关自身的无线接收统计，并不表示电脑端采集正常。
  查看页面串口状态和 CSV 修改时间；修复版会拒绝节点 ID 不在 1–15、帧字段越界等异常记录，
  并在意外处理错误后显示原因、自动重试，避免网页服务仍运行但采集线程已退出。
- 串口已连接但没有节点：确认 gateway 和节点使用相同 LoRa 参数，并已烧录 `pio run -e gateway -t upload` 对应固件。
