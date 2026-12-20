> **2026-12-20 空地协同更新**　[方法论文与验证](reports/tunnel_methods/README.md) · [联调说明](JOINT_EXPERIMENT_THEORY_AND_SOP_CN.md) · [第四版视频与可编辑工程](deliverables/联调实验视频_第四版_统一阈值修订/第四版说明.md)。视频、车端点云和大型实验压缩包使用 Git LFS。安装 Git LFS 后，在克隆的仓库中执行 `git lfs pull` 获取原始文件。仅查看代码时可跳过大文件下载。

> **2026-12-10 无人机病害联动：** 新增按无人机附近最近固定节点下发临时加强监测请求，60秒到期、持续病害续期，保留唯一正常基准并保护在线学习。使用方式、参数、软件验证和固件更新要求见 [联动说明](VISUAL_INSPECTION_CONTROL_CN.md)。

> **2026-12-10 同事版本迁移：** 已合入 N17 无人机监听、Jetson/ROS 接收、看板数据集和洞穴展示；保留现有深度网络、唯一基准和 NVS。差异、入口和验证范围见 [迁移说明](COLLEAGUE_MIGRATION_20261210_CN.md)。

> **模型 V7（2026-12-01）：** 已加入端到端训练的 17 层卷积时序网络、时间注意力和受保护在线输出头。见 [网络结构与完整对比](docs/deep_model_comparison/README.md)、[验证记录](DEEP_MONITOR_VALIDATION.json)。真实预训练参数尚待可信录制数据；合成比较权重没有部署。

> **2026-11-30长期监测更新：`monitor_v6_dual_timescale`。** 节点已接入快/慢时间记忆、可离线训练的门控映射和受保护在线输出层；正常基准仍唯一。权重、协方差与基准现在写入NVS并跨重启恢复，不再每次断电重新标定。无可信离线权重时明确使用未预训练的工程回退模式。训练数据审核、录制要求、导出部署和保存间隔见[长期模型说明](LONG_TERM_MODEL_CN.md)；旧版本验证报告不代表本版本的实机结果。

> **2026-11-24策略更新：当前固件为`oselm_v5_single_baseline`。** 每个传感器启动建立唯一正常参考；切SR/带宽不切换基准、不收集候选基准；振动先扫描频带再标定，频率加入第7维特征。下文涉及分档基准、候选审批、周期参考带宽复核和6维振动模型的描述属于旧版。当前流程、参数及限制以[唯一基准详解](SENSOR_ADAPTIVE_ACQUISITION_CN.md)为准；验证结果见[SINGLE_BASELINE_VALIDATION.json](SINGLE_BASELINE_VALIDATION.json)。


## V6 默认射频参数

本版本已将传感器节点、监听端和网关的默认参数设为 `923.0 MHz / 13 dBm`：

```ini
-DRF_PROFILE_APPROVED=1
-DLORA_FREQ_MHZ=923.0
-DRF_TX_POWER_DBM=13
```

所有设备必须使用相同的频率、带宽、扩频因子、编码率和同步字。

# Heltec Vision Master E290-HF：15 个 RS485 传感器节点 + LoRa 自组网

Windows中文工程路径已加入链接兼容处理：公共`extra_scripts`自动使用相对map路径，
可直接点击PlatformIO Build或Upload，无需临时映射英文盘符。首次配置更新可能触发完整重编译。

当前采集策略`oselm_v4`统一用于节点1–15：OS-ELM非线性在线预测、20秒频率有效期、
振动分SR基准及参考档复核、有限采样裕量和缓降；保留单位修正及64点稳健基准。
统一构建15节点及网关：`python tools/build_fleet.py`。详细行为、实机验证及烧录
要求见[节点端采集说明](NODE_LEARNING_CN.md)。修改源码不会自动更新已烧录的设备。

本版本已经按以下实物条件配置：

- E290：`HT-VME290-HF`，SX1262/HT-RA62，硬件频率范围 863~928 MHz。
- A 组 3 个节点：每个节点连接 WTVB02 振动传感器 + SGF 距离传感器。
- B 组 3 个节点：每个节点连接 WTVB02 振动传感器 + HWT901B-485 倾角传感器。
- C 组 3 个节点：每个节点连接 WTVB02 振动 + FST100-2001 温湿度 + FST100-2113A 水浸。
- D 组 3 个节点：每个节点连接 WTVB02 振动 + FST100-2001 温湿度。
- E 组 3 个节点：每个节点连接 WTVB02 振动 + SGF 距离 + FST100-2113A 水浸。
- 1 个同款 E290-HF 纯被动监听端（Node ID 16）。
- 1 个同款 E290-HF 接收端/网关。

## 1. 节点编号和烧录环境

| PlatformIO 环境 | 节点 ID | 传感器组合 |
|---|---:|---|
| `node_distance_1` | 1 | WTVB02 + SGF |
| `node_distance_2` | 2 | WTVB02 + SGF |
| `node_distance_3` | 3 | WTVB02 + SGF |
| `node_hwt901b_1` | 4 | WTVB02 + HWT901B-485 |
| `node_hwt901b_2` | 5 | WTVB02 + HWT901B-485 |
| `node_hwt901b_3` | 6 | WTVB02 + HWT901B-485 |
| `node_environment_1` | 7 | WTVB02 + FST100-2001 + FST100-2113A |
| `node_environment_2` | 8 | WTVB02 + FST100-2001 + FST100-2113A |
| `node_environment_3` | 9 | WTVB02 + FST100-2001 + FST100-2113A |
| `node_temphum_1` / `node_temphum_2` / `node_temphum_3` | 10–12 | WTVB02 + FST100-2001 |
| `node_water_1` / `node_water_2` / `node_water_3` | 13–15 | WTVB02 + SGF + FST100-2113A |
| `node_sniffer` | 16 | LoRa 被动监听 + USB CSV（无 RS485） |
| `gateway` | 240 | LoRa 接收端 + USB CSV |

烧录示例：

```bash
pio run -e node_distance_1 -t upload
pio run -e node_distance_2 -t upload
pio run -e node_distance_3 -t upload
pio run -e node_hwt901b_1 -t upload
pio run -e node_hwt901b_2 -t upload
pio run -e node_hwt901b_3 -t upload
pio run -e node_environment_1 -t upload
pio run -e node_environment_2 -t upload
pio run -e node_environment_3 -t upload
pio run -e node_temphum_1 -t upload
pio run -e node_water_1 -t upload
pio run -e node_sniffer -t upload
pio run -e gateway -t upload
```

节点清单也保存在 `NODE_MAP.csv`。

## 2. 当前射频设置

按当前调试要求，节点 1-15、监听端和网关默认统一使用：

```ini
-DRF_PROFILE_APPROVED=1
-DLORA_FREQ_MHZ=923.0
-DRF_TX_POWER_DBM=13
```

带宽 500 kHz、SF7、编码率 4/5、同步字 `0x12`、前导码 8。所有设备必须完全一致。协议 V4 使用 38 字节定点传感器载荷，速度精度为 0.01 mm/s、频率精度为 0.1 Hz，支持 WTVB02 位移量程。节点 1–15、网关和监听端必须统一烧录 V4，不能混用 V3。单位修正、量程和验证步骤见 [VIBRATION_UNITS_V4_CN.md](VIBRATION_UNITS_V4_CN.md)。

## 3. 为什么改为“路由树”自组网

15 个传感器节点如果采用简单泛洪，每个节点都转发每一包，会迅速产生碰撞。此版本改为：

1. 网关每 60 秒广播一次信标。
2. 节点根据跳数和 RSSI 自动选择父节点。
3. 节点只把数据发送给选定父节点。
4. 只有该父节点继续向网关转发。
5. 路由超过 180 秒未收到信标时失效，节点临时尝试直发网关。
6. 数据包带源节点、下一跳、最后发送者、TTL、跳数和序号；网关按源节点+序号去重。

振动、位移和倾角在节点内独立学习并调度读取。全部15个节点的振动传感器均为WTVB02，支持SR全部10档内部采集率；SGF独立切换高精度/标准/高速测量模式，其逐档Hz未知；倾角仅自适应读取周期。温湿度和水浸取消学习及自适应，默认固定1000ms读取。算法见[节点学习采集说明](NODE_LEARNING_CN.md)，手册及寄存器依据见[协议核对记录](SENSOR_RATE_PROTOCOL_AUDIT_CN.md)。上报按Dashboard设置的0.5/1/3秒固定周期调度，服务端不计算采集档位。每个包汇集各设备最近读数，字段可能来自不同采集时刻，中间样本不会全部进入无线队列。采集、LoRa收发和30秒墨水屏刷新分开运行；接收时间仍受信道及Mesh竞争影响。网页单跳数据包占用估算未包含中继和每15秒的学习状态包，需实测丢包率。

## 4. RS485 接线

V5 默认按已经验证可工作的**自动收发 RS485-TTL 模块**配置，`RS485_AUTO_DIRECTION = true`：

| E290 | 自动收发 RS485-TTL 模块 |
|---|---|
| GPIO48 TX | RXD/DI |
| GPIO47 RX | TXD/RO |
| 3V3 或 5V | 按模块铭牌接 VCC |
| GND | GND |
| — | A 接传感器 A/+ |
| — | B 接传感器 B/- |

自动收发模式不使用 GPIO17，也不要另外控制 DE、`/RE`。

若使用普通 MAX3485、SP3485 等手动方向模块，把 `include/AppConfig.h` 中 `RS485_AUTO_DIRECTION` 改为 `false`，并增加：

| E290 | 普通 RS485 模块 |
|---|---|
| GPIO48 TX | DI |
| GPIO47 RX | RO |
| GPIO17 | DE 与 `/RE` 短接 |

要求：

- 传感器电源负极、RS485 模块 GND、E290 GND 共地。
- 工业传感器使用符合铭牌的独立电源，不由 E290 3V3 供电。
- 一条总线采用干线结构，避免长星形分支。
- 物理总线两端各接 120Ω 终端电阻；短距离台架调试可先不装，现场长线建议安装。
- 只在一处设置总线偏置。
- 普通 5V MAX485 模块的 RO 可能输出 5V，不建议直接接 ESP32-S3。

## 5. 地址和波特率

每个传感器节点使用一条本地 RS485 总线，因此不同节点可以重复使用同一地址；只有同一节点内共享总线的传感器地址必须不同。

### A 组：WTVB02 + SGF

- WTVB02：地址 `0x50`，9600，8N1。
- SGF：地址 `0x01`，9600，8N1。
- SGF 请在面板菜单中把波特率手动设置为 9600。

SGF 读取：功能码 `0x04`，起始寄存器 `0x0000`，数量 2。当前现场版本按已确认的比例修正，将 32 位原始值直接保存到 `distanceMm` 字段，墨水屏再除以 1000 显示为米。

### B 组：WTVB02 + HWT901B-485

WTVB02 和 HWT901B-485 常见出厂地址都为 `0x50`，不能直接同时接在一条总线上。推荐配置：

- WTVB02：保留 `0x50`。
- HWT901B-485：改为 `0x51`。
- 两者都使用 9600，8N1。

地址修改示例：

```text
tools/HWT901B485_change_address_example.ino
```

修改时必须断开 WTVB02 和其他从站，只连接一只待配置的 HWT901B-485。示例依次写入：

- `0x0069 = 0xB588`：解锁。
- `0x001A = 0x0051`：设置地址 0x51。
- 使用新地址写 `0x0000 = 0x0000`：保存。

HWT901B-485 读取保持寄存器 `0x0034~0x003F`；Roll、Pitch、Yaw 分别位于 `0x003D/0x003E/0x003F`，换算为 `raw / 32768 × 180°`。


### C 组：WTVB02 + FST100-2001 + FST100-2113A

- WTVB02：地址 `0x50`，9600，8N1。
- FST100-2001 温湿度：出厂默认地址 `0x01`，9600，8N1；功能码 `0x03`，`0x0000` 为有符号温度/10，`0x0001` 为相对湿度/10。
- FST100-2113A 水浸：出厂默认地址 `0x7B`（123），9600，8N1；功能码 `0x03`，`0x0000` 为原始实时值 0 或 1。说明书未说明 0/1 的干湿对应关系，因此当前代码保留 `leak_raw`。
- 环境节点各次查询之间保留220ms总线间隔，温湿度和水浸固定1000ms读取，失败后等下个周期再读。

## 6. 墨水屏显示

距离节点显示：节点 ID、序号、LoRa/RS485 总状态、父节点和路由跳数、三轴振动速度、SGF 距离，以及两个 RS485 从站的独立状态。距离由报文中的毫米值换算为米，并固定显示三位小数，例如 `3.518 m`；屏幕不再显示三轴振动位移。

倾角节点显示：节点 ID、序号、LoRa/RS485 总状态、父节点和路由跳数、三轴振动速度、Roll/Pitch/Yaw，以及两个 RS485 从站的独立状态。

环境节点显示：三轴振动速度、环境温度、相对湿度、水浸原始值，以及 `V/T/W` 三个 RS485 从站状态。

最后一行采用紧凑状态：

- 距离节点：`RS V:OK D:OK`，其中 `V` 是振动传感器，`D` 是距离传感器。
- 倾角节点：`RS V:OK T:OK`，其中 `T` 是倾角传感器。
- 环境节点：`Leak:0 V:OK T:OK W:OK`，其中 `T` 是温湿度，`W` 是水浸。
- `TO`：超时或响应不足 5 字节。
- `CRC`：CRC 校验错误。
- `ADR`：从站地址不匹配。
- `FC`：功能码不匹配。
- `LEN`：返回字节数错误。
- `EXC`：从站返回 Modbus 异常。
- `ER`：其他错误。
- `--`：尚未完成第一次采样。

网关显示：无线状态、在线节点数（目标 15 个）、累计有效数据包、最近节点、序号、跳数、RSSI 和 SNR。`Packets` 是网关累计接收到并去重后的数据包数，并不是在线节点数。

当前墨水屏每30秒独立刷新；振动、位移和倾角由节点独立模型调节，温湿度和水浸固定1000ms读取；LoRa上报可设置0.5/1/3秒固定周期。

## 7. CSV 保存

网关和监听端通过 USB 串口输出相同的 31 列 CSV。`via_node` 字段表示该副本最后由哪个节点发射，可用于判断是否经过中继。监听端使用当前位置测得的 `rssi_dbm` / `snr_db`，详情见 `SNIFFER_NODE_V10.md`。

电脑运行：

```bash
python -m pip install pyserial
python tools/csv_logger.py --port COM7
```

Linux/macOS 示例：

```bash
python tools/csv_logger.py --port /dev/ttyACM0
```

脚本生成 `sensor_mesh_YYYYMMDD_HHMMSS.csv`，并增加电脑本地时间 `pc_time_iso`。

## 8. 建议的上电调试顺序

1. 单独测试每只 WTVB02、SGF、HWT901B-485、FST100-2001、FST100-2113A 的地址和 9600/8N1。
2. 将三只 HWT901B-485 分别改为 0x51；它们位于不同节点，可使用相同新地址。
3. 先烧录并上电网关。
4. 逐个上电节点 1~15，观察节点屏幕是否获得父节点和跳数。
5. 电脑运行 Dashboard 或 CSV 脚本，确认 15 个节点均持续出现。
6. 最后安装 120Ω 终端、屏蔽层和现场电源，再做长时间丢包测试。

## V7：SGF 共总线调试模式

距离节点改为先读取 SGF，再等待 40 ms 后读取 WTVB。SGF 失败时会在 80 ms 后重试一次。
这样可以排除自动收发 RS485 模块在两个从站之间切换过快的问题。

调试默认：

- 传感器采样：3 秒
- 墨水屏刷新：5 秒
- 串口输出完整 Modbus 十六进制帧

正常 SGF 交互应看到：

```text
MB TX: 01 04 00 00 00 02 71 CB
MB RX: 01 04 04 xx xx xx xx crc_lo crc_hi
RS485,SGF,OK,3.518 m
```

如果显示：

```text
MB RX timeout raw: <none>
```

表示 UART 完全没有收到 SGF 回复。若有十六进制字节但仍超时，请保留整行日志以检查地址、功能码、字节数或 CRC。

调试结束后建议把 `EINK_REFRESH_INTERVAL_MS` 恢复到 30000 ms 或更长。


## V8 新增节点 7-9

新增三套 `WTVB02 + FST100-2001 + FST100-2113A` 节点，环境分别为 `node_environment_1/2/3`，Node ID 7/8/9。网关预期节点数更新为 9。详细参数、地址和烧录命令见 `ENVIRONMENT_NODES_V8.md`。已保持协议 V2 的 `SensorPayload` 字节长度不变，因此现有节点 1-6 无需重刷即可继续与 V8 网关/新节点互通。
