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
