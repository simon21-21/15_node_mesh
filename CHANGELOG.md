## 2026-12-10 无人机病害联动固定节点

- 后台对有效新鲜病害遥测连续确认3次，按无人机XY附近最近固定节点发起60秒临时加强监测请求，持续检出每30秒可续期。
- 支持HTTP拉取和无人机主动推送；关闭网页不影响后台。新增来源配置、停用与执行状态展示。
- 新增InspectionSet/Ack/Status及网关串口命令，复用Mesh转发；请求重试、截止时间、同号去重和节点本地到期。
- 采集需求取本地模型和临时请求的最大值，保留唯一正常基准，外部请求期间禁止相关基准收集和RLS更新；上报临时不慢于500ms。
- 8个固件环境编译通过；主Python67项（默认跳过5项另做C++验证）、宿主C++、深度一致性、HTTP和前端回归见 [联动说明](VISUAL_INSPECTION_CONTROL_CN.md)。未烧录或实机联调。

## 2026-12-10 同事版本兼容迁移

- 增加 N17 无人机被动监听、串口诊断和 Jetson/ROS1 接收模块。
- 合入看板数据集、SQLite 统计、规则标签导出、解析与串口恢复改进；保留实际采集状态显示。
- 同步洞穴监控/巡检模块，新增研究与交付资料。
- 保留现有 TCN、唯一正常基准、节点自适应控制和 NVS；地面规则不下发采集档位。
- 8 个固件环境编译通过；Python、C++、前端及本机 HTTP 回归见 [迁移与验证说明](COLLEAGUE_MIGRATION_20261210_CN.md)。未烧录或进行实机/ROS 联调。

## 2026-12-01 深度时序网络 V7

- 将浅层双时间尺度预测器改为 4 个因果膨胀残差块、17 个卷积层、掩码时间注意力及残差输出头。
- 增加 PyTorch 全网络训练、录制会话审计、优化器断点续训、校准残差与 float32 C++ 参数导出。
- 保留唯一正常基准；切档/长间隔只清空时序上下文；保护在线输出头并使用新 NVS schema/命名空间。
- 新增网络张量/层块结构图（PNG/SVG/PDF）、420 组同工况合成对比与消融，完整保留未获益结果。
- 12 项训练回归、实际 C++ 前向/RLS 一致性、5 组主机 C++ 回归及 7 类固件编译通过；另验证带两个测试权重的固件构建。
- 未部署合成权重，未烧录设备；实测精度、长期漂移、推理耗时和能耗仍待真实实验。

# oselm_v4 - 非线性在线学习与采样策略修正（2026-10-26）

- 修复Windows中文路径普通Build的链接失败：公共post脚本使用相对map参数；统一构建脚本取消临时盘符，并将构建脚本纳入源码校验。

- 12个固定非线性隐藏单元及RLS输出层递推更新，替换三输入线性预测器；振动/SGF/倾角独立学习。
- 连续确认才刷新20秒频率有效期；过期旧高频不再锁定采样下限，支持诊断恢复。
- 振动按SR保存独立基准和OS-ELM状态，新档64条候选须经参考档3条新正常观测复核。
- 启动先回指定参考档（默认1000Hz）；采样请求改为8f基础需求加1–2倍裕量，取消幅值到数万Hz的指数映射。
- 普通降档保持计时与临时探测分离；高频探测、参考档复查使用独立期限。
- 所有15节点共用实现；测量包及状态载荷不增大；新增合成学习/恢复回归及三张PNG/SVG框图。

# frequency_v3 - 全节点振动频率跟踪与频带探索（2026-10-26）

- 取消默认启动频带冻结，连续3个可信带内频率确认后更新目标频带；综合幅值学习需求和8倍频率采样目标，升档不再等待15秒。
- 每30秒尝试8000Hz高频探测，频率持续缺失30秒时复查1000Hz低频段；探测/切档稳定期不训练基准。
- 普通降档保持30秒并逐个可覆盖频带的档位降低；寄存器写后读回，不写SAVE。
- 所有15个节点共用策略及此前修正；新增统一构建、ID核对、固件导出及源码/固件SHA256清单脚本。
- 测量包、固定上报调度、独立SGF/倾角模型及温湿度/水浸固定读取保持现有协议行为。

# 节点端独立在线学习采集控制（2026-10-26）

- 修正异常分数易饱和：5秒预热和64点中位数/MAD稳定标定，剔除频率作为严重度输入，RLS限幅并隔离大异常，分数平滑、需求按实际时间平滑。增加基准、尺度与频带串口诊断，网页改为“异常分数x/100”，故障不再冒充100分。
- 按用户要求取消温湿度、水浸的学习和自适应调度，分别固定1000ms读取；数值变化或读取失败不改变周期，保留故障状态。网页显示固定读取，移除对应偏离分数。
- 核对上传FST与SGF手册，并从WitMotion官网补齐HWT901B-485资料；确认倾角、温湿度和水浸的公开协议未提供内部采样率执行器。
- 接入SGF三档工作模式：0x10写0x0001、0x04读回，模型独立控制；不虚构逐档Hz。距离1.5m对应CSV约1500的现场换算保持。
- 状态载荷扩展至80字节并兼容原75字节，新增实际配置代码；网页分别显示内部Hz、测量模式和读取周期。
- 按实际设备将全部15个节点统一为WTVB02，支持SR寄存器的10档内部采集率，写后读回确认，不周期写入Flash。
- 各物理传感器独立学习正常基准和RLS时序预测器；异常偏离快速提高需求，稳定后缓慢降低。
- WTVB02候选档位必须覆盖目标测量频带，保留MODE；其他传感器内部采集接口等待手册，当前仅独立轮询。
- 电脑后台停用自动采集决策，网页保留固定上报设置并展示节点学习状态、实际内部采集率和读取周期。
- 新增15秒学习状态包与独立_sampling.csv日志，原测量包及31列CSV保持兼容。
- 实现范围、参数依据与验证流程见`NODE_LEARNING_CN.md`；未完成实机兼容性及误报率测试。

# V4 - 振动传感器单位修正（2026-10-13）

- 按 WTVB01 V260508 / WTVB02 V260406 修正速度 /100、频率 /10，覆盖全部15个节点。
- WTVB02 独立驱动读取 DRM 量程，支持 1 μm 和 0.01 μm 位移精度。
- 速度、位移、频率采用无符号寄存器及无线字段，保留完整量程。
- 载荷仍为38字节，协议升到V4，防止新旧缩放语义混用。
- 网关/监听端输出物理单位，网页及墨水屏显示两位小数速度。
- 丢弃 LoRa CRC 错误包，避免损坏的数据参与风险判定。
- 统一烧录与验证见 `VIBRATION_UNITS_V4_CN.md`。

# 监听节点迁移

- 新增 `node_sniffer`（Node ID 16）纯被动监听角色：不发射信标、不响应配置、不中继数据。
- 监听端已升级到当前协议 V3、38 字节紧凑载荷和 31 列 CSV，输出格式与当前网关一致。
- 监听收包与墨水屏刷新分别运行，30 秒全屏刷新不会阻塞 LoRa 主循环。
- 新增监听统计页面及 ROS1 Noetic 串口桥接，桥接消息包含当前版本的上报周期和采样时间。
- 详见 `SNIFFER_NODE_V10.md`。

# V7 - SGF shared-bus debug

- Query SGF before WTVB on distance nodes.
- Add RS485 inter-slave silent gap and one SGF retry.
- Add Modbus hexadecimal frame logging.
- Increase debug sampling/display refresh rates.

# V6

- 默认 LoRa 频率设为 923.0 MHz。
- 默认发射功率设为 13 dBm。
- 默认开启 RF_PROFILE_APPROVED，移除编译期射频参数锁。
- 保留 V5 自动收发 RS485 和 SGF 稳健帧同步逻辑。

# v3 compile compatibility fix

- Replaced assignment from braced initializer lists with explicit field assignments in `MeshRadio.cpp` and `main.cpp`.
- This keeps the project compatible with the ESP32 Arduino toolchain's default GNU C++11 mode.
- Applied the same fix to the gateway duplicate-packet cache to prevent the equivalent error when compiling the gateway environment.

# China deployment review

- Removed the 923.0 MHz / 13 dBm default profile.
- Added a compile-time RF approval gate for China deployment.
- Added RF_COMPLIANCE_CN.md.

# v2 changes

- Confirmed inclination sensor as HWT901B-485 and renamed the driver/configuration example.
- Added six dedicated PlatformIO node environments and node IDs 1 through 6.
- Switched the default radio profile from LF/CN470 example to an HF 923.0 MHz example.
- Reduced the default six-node channel load: SF8, coding rate 4/5, one transmission, 10-second reporting.
- Replaced data flooding with gateway-beacon parent selection and next-hop tree forwarding.
- Added route parent/hop information to the node E-Ink display.
- Added active node count to the gateway E-Ink display.
- Added `via_node` to gateway CSV output.

## v4 - distance display and compact RS485 diagnostics

- Distance-node E-Ink now displays the SGF reading in metres with three decimals, for example `3.518 m`.
- Removed the three-axis displacement row from the node display.
- RS485 status is now shown separately for the vibration and auxiliary sensors:
  - distance node: `RS V:OK D:OK`
  - inclination node: `RS V:OK T:OK`
- Long Modbus errors are mapped to compact screen codes: `TO`, `CRC`, `ADR`, `FC`, `LEN`, `EXC`, `ER`.
- The vibration and second-sensor errors are retained independently, so one successful read no longer hides which device failed.

## v5
- RS485 默认改为自动方向模块模式。
- Modbus 接收改为按地址/功能码/字节数/CRC 搜索有效帧。
- 超时由 400 ms 调整为 500 ms。


## V8
- 新增 Node 7-9: WTVB01 + FST100-2001 温湿度 + FST100-2113A 水浸。
- 新增 PlatformIO 环境 `node_environment_1/2/3`。
- 网关 Active 总数从 6 更新为 9，CSV 新增环境温度、湿度、水浸 raw 三列。
- 保持 Protocol VERSION=2 和 SensorPayload 长度不变，已烧录节点 1-6 无需重刷。
- 环境节点 RS485 查询间隔 220 ms，温湿度/水浸各重试 1 次。
- 合入当前现场 SGF 距离 x1000 修正：`distanceMm = micrometres`。
# V10

- Switch all nodes and the gateway to SF7, 500 kHz, CR 4/5.
- Make sampling independently adaptive across 0.5/1/3 seconds while each node reports at its dashboard-selected fixed 0.5/1/3-second interval.
- Keep only the latest completed sample for reporting; faster intermediate samples are not queued for radio transmission.
- Separate Modbus sampling, LoRa scheduling, and E-Ink refresh into independent ESP32 tasks.
- Replace the 76-byte float wire payload with a 38-byte native-resolution fixed-point payload and bump the mesh protocol to V3.
