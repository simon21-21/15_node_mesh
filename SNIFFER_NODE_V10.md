# 监听节点（当前项目兼容版）

本项目在 15 个传感器节点和网关之外提供一个纯被动监听角色（Node ID 16），用于安装在巡检小车等移动平台上。它接收当前 LoRa 网络中能直接听到的数据包，并通过 USB 串口输出；不会发送 Beacon、配置确认或中继包，也不加入路由树。

## 配置与兼容性

| 项目 | 当前配置 |
|---|---|
| PlatformIO 环境 | `node_sniffer` |
| 编译宏 | `APP_SNIFFER=1`、`NODE_ID=16` |
| 射频 | 923 MHz / 500 kHz / SF7 / CR 4/5 / 同步字 `0x12` |
| Mesh 协议 | V4 |
| 空中传感器载荷 | 38 字节 `CompactSensorPayload` |
| 串口 | 115200 baud、网关同款 31 列 CSV |
| 墨水屏 | 每 30 秒刷新，使用独立 FreeRTOS 任务 |

监听端必须使用与节点和网关完全相同的射频参数与协议版本。本次振动单位修正将协议升为 V4，节点 1–15、网关与监听端都必须重新烧录。旧版 V2/V3 监听固件不能解析 V4，必须烧录本项目的 `node_sniffer` 环境。CSV 保持 31 列，ROS 桥接直接读取已换算的物理单位，无需再次除以100。

## 烧录与使用

```bash
pio run -e node_sniffer -t upload
pio device monitor -b 115200
```

监听端使用同款 Heltec Vision Master E290-HF，只需连接天线和 USB-C 供电/数据线，不接 RS485 设备。必须先安装适配 923 MHz 的天线，再给设备上电。

串口启动后先输出启动状态和 31 列 CSV 表头，随后每个有效 Data 包输出一行。当前字段包括 `report_interval_ms` 与 `sample_uptime_ms`；可直接复用：

```bash
python tools/csv_logger.py --port <串口>
python tools/gateway_dashboard.py --port <串口>
```

同一逻辑数据可能以直发和中继副本多次出现。这是监听视角的预期行为：`via_node`、`hops`、`rssi_dbm` 和 `snr_db` 描述监听位置实际听到的那次发射。底层会过滤完全相同的重复接收，但不会按 `origin + sequence` 合并不同路径副本；网关仍按逻辑包去重。

## 墨水屏

```text
LORA SNIFFER N16
Radio:OK Pkts:123
Heard:15/15
Last:N12 S42 H1
RSSI -68.0 SNR 9.5
```

- `Pkts`：已解析并输出的数据包副本总数。
- `Heard`：开机后听到过的不同源节点数 / 期望传感器节点数。
- `Last`：最近数据包的源节点、序号与跳数。
- RSSI/SNR：监听端当前位置测得的最近一次链路质量。

墨水屏刷新与 LoRa 收包分离，屏幕全刷不会主动占用监听主循环。SX1262 在监听角色中始终保持接收路径，代码不会调用发送或中继接口。

## ROS1 Noetic

`tools/esp_nodes_ros/esp_nodes` 是同事提供的 ROS1 桥接包的当前格式版本。它解析 31 列 CSV，并在 `/esp_nodes/data` 发布 `esp_nodes/SensorNodeData`；部署步骤见 `tools/esp_nodes_ros/README.md`。
