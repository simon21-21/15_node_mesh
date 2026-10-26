# esp_nodes：E290 监听节点到 ROS1 Noetic

该包把 `node_sniffer`（Node ID 16）的 31 列 USB CSV 转为 `esp_nodes/SensorNodeData`，发布到 `/esp_nodes/data`。字段已与当前协议 V4 输出同步，包含 `report_interval_ms` 和 `sample_uptime_ms`。`velocity_mm_s` 为实际 mm/s（0.01 精度），`frequency_hz` 为实际 Hz（0.1 精度），不可再次进行寄存器比例换算。

## 部署

```bash
# 将包复制到 catkin 工作区
cp -r esp_nodes ~/fast-lio/src/
cd ~/fast-lio
catkin_make
source devel/setup.bash

roslaunch esp_nodes bridge.launch
rostopic echo /esp_nodes/data -n 1
```

默认串口为 `/dev/ttyACM0`，波特率为 115200。可在启动时覆盖：

```bash
roslaunch esp_nodes bridge.launch port:=/dev/ttyUSB0 baud:=115200
```

需要 `rospy`、ROS 消息生成组件和 pyserial。在 Ubuntu 20.04 / ROS Noetic 上可安装：

```bash
sudo apt install python3-serial
```
