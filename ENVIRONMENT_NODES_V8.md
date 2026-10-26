# V8: 新增节点 7-9（温湿度 + 水浸 + 振动）

## 节点环境

- `node_environment_1`: Node ID 7, slot 6
- `node_environment_2`: Node ID 8, slot 7
- `node_environment_3`: Node ID 9, slot 8
- LoRa 与现有网络一致：923.0 MHz / 13 dBm / BW125 / SF8 / CR4/5 / Sync 0x12
- RS485 与当前调通节点一致：9600, 8N1, 自动收发模块，GPIO47 RX / GPIO48 TX

## 三个本地 RS485 从站

同一节点内三个设备共用 A/B 总线，地址必须不同：

| 传感器 | 默认地址 | 功能码/寄存器 | 解析 |
|---|---:|---|---|
| WTVB01 振动 | 0x50 | 0x03, 0x34..0x46 | 沿用现有驱动 |
| FST100-2001 温湿度 | 0x01 | 0x03, 0x0000..0x0001 | 温度 signed /10 C；湿度 unsigned /10 %RH |
| FST100-2113A 水浸 | 0x7B (123) | 0x03, 0x0000 | 原始实时值 0 或 1 |

FST100-2113A 随附说明书没有说明 0/1 分别对应“干/湿”，所以当前固件不擅自反转含义：墨水屏和 CSV 均输出 `leak_raw` 0/1。现场做一次干燥/浸水对照后即可确定映射。

FST100-2001 说明书提示主机轮询间隔/等待应答不要过短，因此环境节点两个从站查询之间使用 220 ms 静默间隔，并为温湿度和水浸各保留一次重试。

## 墨水屏

节点 7-9 典型显示：

```text
N7 VIB+T/H+LEAK
Seq:12 L:OK RS:OK
Route P:240 H:1
Vel: 0 0 0 mm/s
T:25.3C H:61.2%
Leak:0 V:OK T:OK W:OK
```

`T` 状态代表 FST100-2001；`W` 状态代表 FST100-2113A；`V` 代表 WTVB01。

## 网关兼容性

V8 没有改变 `SensorPayload` 的字节长度，也没有改变协议版本 2。环境节点借用原先 Roll/Pitch/Yaw 的三个 float 字节承载环境温度/相对湿度/水浸 raw，因此：

- 已经烧录的节点 1-6 不需要重刷；
- 节点 1-6 仍能作为节点 7-9 的中继；
- 网关建议刷 V8，以显示 `Active:x/9`，并在 CSV 增加 `ambient_temp_c,relative_humidity_pct,leak_raw` 三列。

## 烧录

```bash
pio run -e node_environment_1 -t clean
pio run -e node_environment_1 -t upload

pio run -e node_environment_2 -t clean
pio run -e node_environment_2 -t upload

pio run -e node_environment_3 -t clean
pio run -e node_environment_3 -t upload

pio run -e gateway -t clean
pio run -e gateway -t upload
```

## 电源/接线

FST100-2001 的 RS485 版本：红 V+、黑 GND、绿 RS485-A、白 RS485-B；说明书供电 10-30 VDC。
FST100-2113A：红 DC+、黑 DC-、绿 RS485-A、白 RS485-B；说明书供电 12-30 VDC。
三只传感器的 RS485 A 并联到模块 A，B 并联到模块 B；电源地与 RS485-TTL/ESP32 GND 共参考。
