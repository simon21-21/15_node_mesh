# V4 振动单位修正与统一更新

本次修正覆盖当前项目的全部15个振动节点，以及网关、监听端、网页显示和ROS数据
消费链路。经用户确认，节点1–15全部使用WTVB02，当前采集统一走WTVB02驱动。其他已确认的温湿度、
倾角、距离、水浸字段换算不变。

依据厂商当前手册：

- [WTVB01 V260508](https://drive.google.com/file/d/195wYp6KGGyFWpZOXn8pne0OqrFcxkC0h/view)：第31页速度、第33–34页频率。
- [WTVB02 V260406，1021X](https://drive.google.com/file/d/1PwecFGv0NpiYZ1MePrrkTg86XitgNd_u/view)：第36页速度、第38–40页位移与量程、第39–40页频率（手册印刷页码）。

## 单位和精度

| 数据 | 节点寄存器换算 | CSV/网页物理单位 | V4空中定点表示 |
|---|---|---|---|
| 速度0x3A–0x3C | 无符号原值 /100 | mm/s | uint16，0.01 mm/s |
| 频率0x44–0x46 | 无符号原值 /10 | Hz | uint16，0.1 Hz |
| WTVB01位移0x41–0x43 | 无符号原值 | μm | uint16，1 μm |
| WTVB02位移DRM=0/1 | 无符号原值 | μm | uint16，1 μm |
| WTVB02位移DRM=2 | 无符号原值 /100 | μm | uint16，0.01 μm |
| 加速度 | int16原值 /32768×16 | g | int16，1/2048 g |
| 芯片温度 | int16原值 /100 | ℃ | int16，0.01 ℃ |

例如原速度寄存器79现在是0.79 mm/s，频率寄存器441现在是44.1 Hz。
速度、位移、频率表示非负幅值，完整16位量程可保留600 mm/s、60000 μm等读数，
不会在原值超过32767时变成负数。

WTVB02首次读取和每30秒读取一次0x2B（DRM）。0是手册原厂默认，按大范围处理；
1是60000 μm/1 μm档；2是600 μm/0.01 μm档。配置读失败或返回未知模式时，本次
振动数据标为读取失败，避免使用猜测的位移单位。节点不写入或改变传感器量程。

空中载荷仍为38字节，完整数据包仍为54字节。位移精度标志保存在载荷nodeKind
最高位，网关解码时去掉该标志。CSV仍为31列，网关、网页、Python风险模块和ROS
直接使用已经换算的物理单位。网页及墨水屏速度显示两位小数。

## 烧录

由于无线字段含义变化，魔数及协议版本改为MSH4/V4，V3报文会被拒绝。必须统一
烧录所有参与通信的设备：

| 设备 | PlatformIO环境 |
|---|---|
| 节点1、2、3 | node_distance_1、node_distance_2、node_distance_3 |
| 节点4、5、6 | node_hwt901b_1、node_hwt901b_2、node_hwt901b_3 |
| 节点7、8、9 | node_environment_1、node_environment_2、node_environment_3 |
| 节点10、11、12 | node_temphum_1、node_temphum_2、node_temphum_3 |
| 节点13、14、15 | node_water_1、node_water_2、node_water_3 |
| 网关240 | gateway |
| 监听端16（如使用） | node_sniffer |

按实际设备串口逐个烧录，例如：

```powershell
pio run -e node_water_1 -t upload --upload-port COM7
pio run -e gateway -t upload --upload-port COM8
```

COM7/COM8仅为示例，必须选择对应设备的真实串口。PlatformIO不在PATH时，在VSCode
PlatformIO界面选择环境和Upload。烧录完重启dashboard，开启新CSV文件，避免旧
窗口和旧单位混用：

```powershell
python tools/gateway_dashboard.py
```

启动串口信息包含`protocol=V4 vibration=v2026`。不要烧录另一个嵌套旧项目目录。

## 实机对照

1. 固定传感器，在厂商上位机记录同一工况的速度、频率和WTVB02量程。
2. 连接本节点，核对MB RX原始寄存器值：79应对应0.79 mm/s，441应对应44.1 Hz。
3. 对照节点屏幕、网关CSV、网页和ROS字段，速度不能再次除以100，频率不能再次除以10。
4. 当前学习采集策略见`NODE_LEARNING_CN.md`，服务端旧risk_config.json不再参与采集控制；
   该文件保留，人工阈值没有被改写。节点需在正常工况下重新学习基准。

只对速度和频率语义已用上位机或对应手册确认是旧版整数单位的单个传感器，在该
节点环境额外加入`-DWTVB_LEGACY_UNITS=1`。默认所有环境均为新版。旧传感器也使用
V4无线协议，上位机和网关不需要猜测传感器型号或再做比例换算。

## 软件回归

在具有MSVC（Developer Command Prompt）、clang++或g++的环境运行：

```powershell
python -m unittest discover -s tests -v
```

原生C++测试使用实际SensorDrivers.cpp和Protocol.h，模拟Modbus回复，遍历完整
uint16数值范围，验证小数精度、超过32767的值、量程切换、失败报告以及V3拒收。
