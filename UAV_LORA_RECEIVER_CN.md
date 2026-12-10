> **新增固定节点联动：** 无人机病害遥测可经地面后台下发最近固定节点的临时加强监测请求；N17仍只监听，不承担控制下行。见 [链路、参数与启用要求](VISUAL_INSPECTION_CONTROL_CN.md)。

> **2026-12-10 迁移说明：** 下文“已烧录”“已部署”和机器地址是同事原环境记录。本次只完成代码迁移、回归与固件编译，未烧录或连接你的 Jetson。当前地面端规则风险只做参考/数据标签，不下发远程 `GEAR`；监听端保留旧 `RISKGEAR_RX` 兼容。实际代码位置、ROS 依赖及脚本硬编码路径说明见 [迁移说明](COLLEAGUE_MIGRATION_20261210_CN.md)。

# 无人机端 LoRa 风险接收与点位告警说明

本模块为 15 节点隧道/洞穴无线传感网络提供**无人机端被动监听节点（Node ID 17）**以及**机载 Jetson NX 接收/风险分析/ROS1 告警桥接程序**。

## 1. 系统架构与通信链路

```text
[传感器节点 1~15] ──(LoRa V4, 923MHz/BW500/SF7/CR4-5/SW=0x12)──▶ [无人机 E290 节点 N17]
                                                                       │ USB-C 串口 (115200)
                                                                       │ /dev/lora_uav (udev 自动映射)
                                                                       ▼
                                                        [Jetson NX: cave_lora_uav]
                                                          ├─ (node_id, seq) 多跳去重
                                                          ├─ 本地 RiskAnalyzer 风险判定
                                                          ├─ 兼听网关 RISKGEAR_RX 风险档位
                                                          └─ 发布 ROS1 话题 / 独立日志输出
```

关键设计特点：
- **纯被动接收，零空口干扰**：无人机 E290 固件（`node_uav_sniffer`，Node ID 17）只收不发、不中继、不发信标，不会干扰洞穴内 15 个节点的树状自组网及地面网关。
- **独立机载风险判定 + 兼听网关档位**：既可在地面站不在线或无人机深入洞穴脱离网关覆盖时，直接根据监听到的节点原始传感器数据（与地面站完全一致的 `risk_config.json` 阈值和逻辑）计算风险等级与异常原因；若地面网关在线并下发了 `RiskGearSet`（500ms 高风险 / 1000ms 关注），无人机端也会同步捕获并上报。
- **多跳副本去重**：被动监听端会同时听到节点直发和中继转发的副本，无人机接收程序按 `(node_id, sequence, sample_uptime_ms)` 去重后再进入风险滑窗，避免重复计数。
- **点位映射**：已知洞穴布局下，输出精确的 `node_id`（1~15）及 `point_name`（`P01`~`P15`，可在 `config/point_map.json` 中自定义备注/区域名称），无需坐标定位即可直接驱动无人机巡检任务。

---

## 2. 无人机 E290 节点固件（已烧录）

- **PlatformIO 环境**：`node_uav_sniffer`（见 `platformio.ini`）
- **节点编号**：`NODE_ID = 17`（与巡检小车监听端 `node_sniffer` 的 16 号区分）
- **协议与射频参数**：Protocol V4 / 923.0 MHz / BW 500 kHz / SF7 / CR 4/5 / SyncWord `0x12` / NetID `0x62A1` / 38 字节 `CompactSensorPayload`
- **墨水屏显示**：`LORA UAV N17`，每 30 秒独立刷新（`Radio:OK`、`Pkts`、`Heard:x/15`、`Last`、`RSSI/SNR`）
- **串口诊断命令**（USB CDC 115200 baud，仅本地串口应答，不触发 LoRa 发射）：
  - `PING` -> `PONG,node=17,radio=OK,freq=923.000,pkts=...,heard=...`
  - `STATUS` -> `STATUS,node=17,role=uav_sniffer,radio=OK,err=OK,freq=923.000,bw=500,sf=7,protocol=V4,...`
  - `HEADER` -> 重新输出 31 列 CSV 表头

重新烧录命令（在本机工程目录执行）：
```powershell
pio run -e node_uav_sniffer -t upload
```

> **注意**：E290 上电前必须先旋紧适配 923 MHz 的 LoRa 天线。

---

## 3. Jetson NX 机载程序部署位置与启动方式

Jetson NX（`nvidia@100.78.101.166`）已部署内容：
- **工作区**：`~/cave_lora_ws`（包含 `esp_nodes` 和 `cave_lora_uav` 两个 ROS1 Noetic 功能包，已完成 `catkin_make` 编译）
- **udev 规则**：`/etc/udev/rules.d/99-heltec-e290-lora.rules`，将 Heltec E290（VID `303a`）自动映射为 `/dev/lora_uav`（权限 `0666`）
- **依赖**：已安装 `python3-serial`
- **配置文件**：
  - 风险阈值：`~/cave_lora_ws/src/cave_lora_uav/config/risk_config.json`
  - 点位映射：`~/cave_lora_ws/src/cave_lora_uav/config/point_map.json`
- **日志目录**：`~/cave_lora_logs/`（自动记录去重后的 CSV 原始遥测与 JSONL 风险告警事件）

### 3.1 ROS1 模式启动（推荐，供无人机飞控/规划/行为树订阅）
```bash
~/cave_lora_ws/start_ros.sh
```
或手动指定串口：
```bash
source /opt/ros/noetic/setup.bash
source ~/cave_lora_ws/devel/setup.bash
roslaunch cave_lora_uav uav_lora.launch port:=/dev/lora_uav
```

### 3.2 独立模式启动（无需 `roscore`，终端直接看告警并保存日志）
```bash
~/cave_lora_ws/start_standalone.sh
```

---

## 4. ROS1 话题接口说明（无人机任务端订阅）

| 话题 | 消息类型 | 说明 |
|---|---|---|
| `/cave_lora/target_point_id` | `std_msgs/UInt8` (latched) | **最简巡检接口**：当前最高优先级风险点位编号（`1`~`15`）；所有点位正常时为 `0` |
| `/cave_lora/active_risk_points` | `std_msgs/UInt8MultiArray` (latched) | 当前所有处于 `warning`/`high` 的点位编号列表（按风险等级和分数从高到低排序） |
| `/cave_lora/risk_alert` | `cave_lora_uav/RiskAlert` | 结构化风险告警（含 `node_id`、`point_name`、`risk_level`、`risk_score`、`reasons[]`、`rssi_dbm`、`hops`、`detail_json`） |
| `/cave_lora/risk_alert_json` | `std_msgs/String` | 与 `RiskAlert` 等价的 JSON 字符串，C++/Python 节点无需依赖自定义 msg 即可直接解析 |
| `/cave_lora/node_status_json` | `std_msgs/String` (1 Hz, latched) | 系统总状态（串口连接状态、E290 射频状态、在线节点数、当前目标点位与各点位风险摘要） |
| `/esp_nodes/data` | `esp_nodes/SensorNodeData` | 去重后的原始 31 列传感器数据包（兼容原有 `esp_nodes` 生态） |

`/cave_lora/risk_alert_json` 示例：
```json
{
  "timestamp": "2026-12-01T16:30:12.345+08:00",
  "node_id": 3,
  "point_name": "P03",
  "zone": "tunnel_point_03",
  "node_kind": 1,
  "node_kind_name": "distance",
  "risk_level": "high",
  "risk_level_code": 2,
  "risk_score": 100.0,
  "reasons": ["距离偏离基准区间"],
  "sequence": 6,
  "hops": 0,
  "rssi_dbm": -65.0,
  "snr_db": 9.5,
  "source": "local_analyzer",
  "sensors": {"distance_mm": 1760.0, "vel_x_mm_s": 1.2, "valid_mask": 3}
}
```

---

## 5. 测试方法（离线自测 + 上机联调）

### 测试一：无传感器节点时的全链路模拟测试（虚拟串口 PTY）
在 Jetson NX 上无需插硬件、无需其他节点在线即可验证串口解析、多跳去重、5 类异常判定和 ROS1 话题发布：

1. **一键自动化独立自测**：
```bash
python3 ~/cave_lora_ws/src/cave_lora_uav/scripts/simulate_serial_test.py --self-test
```
预期输出包含 P03（距离异常）、P07（水浸报警）、P04（倾角偏移）、P12（网关高风险档位）、P01（振动速度偏高）的告警，并以 `RESULT: PASS` 结束。

2. **ROS1 全话题交互测试**（需 3 个终端）：
```bash
# 终端 1：启动虚拟 E290 串口（会打印类似 /dev/pts/3）
python3 ~/cave_lora_ws/src/cave_lora_uav/scripts/simulate_serial_test.py --interactive --loop

# 终端 2：启动 ROS1 节点并绑定到终端 1 打印的虚拟串口
~/cave_lora_ws/start_ros.sh port:=/dev/pts/3

# 终端 3：观察点位和风险告警话题
source /opt/ros/noetic/setup.bash && source ~/cave_lora_ws/devel/setup.bash
rostopic echo /cave_lora/target_point_id
rostopic echo /cave_lora/risk_alert_json
rostopic echo /cave_lora/active_risk_points
```

### 测试二：将 E290 节点接入 Jetson NX 后的硬件连通性检查
1. 旋紧 923 MHz 天线，用具备数据传输能力的 USB-C 线将已烧录的 E290 接到 Jetson NX 的任意 USB 口。
2. 确认 udev 软链已自动生成：
```bash
ls -l /dev/lora_uav /dev/ttyACM*
```
3. 运行硬件自检脚本（验证 USB 串口通信 + SX1262 射频初始化正常）：
```bash
~/cave_lora_ws/check_hardware.sh --listen-sec 5
```
预期结果：`PING reply: PASS`、`STATUS reply: PASS`、`LoRa Radio: OK`、`RESULT: PASS`。同时 E290 墨水屏显示 `LORA UAV N17` 与 `Radio:OK`。

### 测试三：传感器节点上线后的实测与异常触发验证
当至少 1 个已烧录 **V4 固件** 的传感节点（ID 1~15）上电后（网关可开可不开）：
1. 在 Jetson NX 上启动 `~/cave_lora_ws/start_ros.sh`（或 `start_standalone.sh`）。
2. 观察 `/esp_nodes/data` 有对应 `node_id` 数据流入，且 E290 墨水屏 `Pkts` 计数递增、`Heard` 更新。
3. 手动触发异常验证无人机收到对应点位告警：
   - **距离节点（1~3、13~15）**：遮挡或移动 SGF 激光测距目标，使测距偏离 1500~1600 mm 超过 100 mm -> 触发 `high` 风险（`距离偏离基准区间`）。
   - **倾角节点（4~6）**：待上电前 5 包建立安装基准后，倾斜 HWT901B-485 超过 2° -> 触发 `high` 风险（`倾角偏离安装基准`）。
   - **水浸节点（7~9、13~15）**：使 FST100-2113A 探头浸水改变 0/1 状态 -> 立即触发 `high` 风险（`水浸状态偏离启动基准` / `检测到水浸报警状态`）。
   - **振动传感器（全部 1~15）**：敲击/晃动 WTVB02 使速度或加速度超阈值 -> 触发振动告警。
   - **传感器断线测试**：断开任一 RS485 传感器 -> `valid_mask` 不完整，立即触发 `high` 风险（`传感器读取不完整`）。
4. 检查 `/cave_lora/target_point_id` 是否输出触发异常的节点编号（1~15），`/cave_lora/risk_alert_json` 是否包含精确的点位和原因，以及 `~/cave_lora_logs/` 下是否落盘记录。

### 现场阈值与点位名称调整
- 修改风险阈值：直接编辑 `~/cave_lora_ws/src/cave_lora_uav/config/risk_config.json`（支持在 `per_node` 中为单个点位覆盖参数），重启节点即可生效，**无需重新烧录 E290**。
- 修改点位名称/区域备注：编辑 `~/cave_lora_ws/src/cave_lora_uav/config/point_map.json`。

---

## 6. 无人机实时轨迹与裂缝/剥落分割结果回传前端（`cave_monitor`）

无人机端已将 `~/tpsegformer_drone_20261201/camera_live.py`（Swin-T + TPDetailHead TensorRT 裂缝/剥落分割）与 ROS1 定位话题统一接入 `uav_gateway_bridge.py`（端口 `8090`），网关端 `cave_monitor/server.py` 与前端三维界面已打通实时轨迹、实时分割画面和三维缺陷标点。

### 6.1 通信链路与接口
- **无人机端（`100.78.101.166:8090`）**：
  - `camera_live.py`（`:8080` 或前视 D435i `:8000`）实时输出 `/stream.mjpg`、`/latest.jpg` 和 `/status.json`（包含真实的裂缝/剥落像素占比、模型 Softmax 置信度、缺陷框、FPS、推理耗时）。
  - `uav_gateway_bridge.py`（`:8090`）自动订阅 ROS1 位姿话题（按优先级 `/riskmap_lio/odometry` → `/Odometry` → `/mavros/local_position/odom` → `/mavros/local_position/pose` → `/mavros/vision_pose/pose`），记录 `camera_init` 坐标系真实三维轨迹，并在检出裂缝/剥落时按时间/位移节流自动抓拍并关联当前 `(x, y, z)` 位姿。
- **网关端（`cave_monitor/server.py`，默认 `http://127.0.0.1:8790`）**：
  - 代理 `/api/uav/telemetry`、`/api/uav/stream.mjpg`、`/api/uav/latest.jpg`、`/api/uav/captures/<id>.jpg`、`POST /api/uav/capture`、`POST /api/uav/reset_trajectory`；同时支持局域网主动推送 `POST /api/uav/telemetry`。
- **三维前端界面（`cave_monitor/dist`）**：
  - 实时驱动三维场景中的 `UAV-01` 模型移动到真实 `(x, y, z, yaw)`，并绘制青绿色**无人机实时轨迹**（与红色规划路径独立显示，可在“空间图层”中独立开关）。
  - 视口右下角悬浮 **UAV 实时缺陷分割 HUD**：实时播放无人机 MJPEG 分割流、显示裂缝/剥落面积占比、置信度、FPS 与当前位姿；支持一键**抓拍挂点**（将当前实时分割图像贴图钉在三维轨迹对应位置）、**放大**和**清轨迹**。

### 6.2 启动与测试步骤
1. **在无人机 Jetson NX 上启动分割与位姿回传服务**：
   - 使用默认 USB 摄像头 + 真实 ROS1 定位：
     ```bash
     ~/cave_lora_ws/start_uav_stream.sh
     ```
   - 如改用前视 RealSense D435i：
     ```bash
     ~/cave_lora_ws/start_uav_stream.sh --front
     ```
   - 如暂未启动 SLAM/MAVROS、想先演示真实摄像头分割 + 模拟飞行轨迹：
     ```bash
     ~/cave_lora_ws/start_uav_stream.sh --simulate-pose
     ```
   - 如 `camera_live.py` 已在另一终端运行，仅启动位姿与桥接服务：
     ```bash
     ~/cave_lora_ws/start_uav_bridge_only.sh
     ```
2. **在网关电脑上启动前端界面**：
   - 双击 `cave_monitor/start.cmd`（或运行 `python cave_monitor/server.py --open-browser`），浏览器打开 `http://127.0.0.1:8790`（加 `?uav=1` 可打开即自动连接无人机）。
   - 在右侧栏下方 **“无人机实时回传”** 中确认地址为 `http://100.78.101.166:8090`，点击 **“连接无人机”** 即可看到实时裂缝/剥落分割视频、三维轨迹及自动/手动抓拍的三维缺陷贴图。

