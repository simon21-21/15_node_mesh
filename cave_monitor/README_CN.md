# CAVE / 洞穴风险监测

双击 **start.cmd**，在浏览器打开 http://127.0.0.1:8790 。需要已有 Python 3.10+；前端不需要 npm、ROS 或外部 CDN，Three.js 已随项目提供。

## 已实现

- 从实际三份 ROS bag 的 /riskmap_lio/cloud_registered 提取地图。2,746 帧中每 4 帧采样，约 321 万个点经体素与离群过滤，生成 30,060 个显示点，轨迹邻域清理后保留 27,770 个点。单位米，保留 camera_init 局部坐标，未声称测绘级真值。
- 15 个固定节点主要靠墙初始化，少量位于内侧与内部；类型分组与现有 NODE_MAP.csv 一致。可编辑 XYZ、类型、估计半径、初始风险、启用状态，支持 Shift 拖动节点、导入导出 JSON 与浏览器保存。
- 白色六边形柱表示空间风险估计：节点归一化风险分数乘以径向衰减核。它是可视化的局部假设，不是单个传感器直接观测到的空间风险真值。所有节点的初值独立可调。
- 旋转、平移、缩放、俯视、顶部点云开关、路线开关、影像开关与全屏。实例化六边形和 Web Worker 规划降低主线程开销；渲染跟随显示器刷新率，实际 FPS 在侧栏显示。
- Theta*、Informed RRT*、BIT* 三种代表性规划器，真正执行搜索、视线检查、RRT 重连与 BIT 顶点/边队列；后两者有限预算，失败会明确显示 Theta* 回退。它们是经典文献算法的轻量实现，不把本演示声称为 2026 最新 SOTA 比较，也不将有限预算结果称为最优解。
- 风险优先、平衡估计任务完成时间的贪心任务分配，1 台 UAV 与 1 台 UGV。空中红色路线，地面白色虚线。高风险目标按各自可达层就近设置访问点；离目标超过 1.4 米的可达点不接受。
- 3 组 64 秒演示，分别设置独立空地起点与 4/5/4 个风险点。风险曲线错峰、非线性上升，13 秒后规划；平台到达后显示带示意框、类型与置信度的悬浮图像。
- 1920×1080 / 30 FPS 的 Canvas 视频录制，包含英文阶段说明、节点标号和图像贴图。不需要屏幕/摄像头权限。浏览器能编码的格式优先 WebM。

## 真实数据接入

先在上一级原工程中按原来的方式启动采集：

    python tools/gateway_dashboard.py --serial-port COM7 --no-browser

将 COM7 改为实际网关串口。在本界面侧栏下方将“数据源”选为“真实网关”，地址默认 http://127.0.0.1:8765。服务端通过只读 /api/snapshot 桥接，最大 10 Hz，不更改串口、阈值、硬件类型或固件。原系统 risks[].score 是 **0–100**，界面转换成 0–1。显示类型属于前端配置，不修改物理传感器。

原采集的 0.5/1/3 秒上报频率保持不变；10 Hz 是快照读取频率，不能创造额外测量。15 秒没有新更新时间的节点标为未知并退出规划。网关断开时明确显示未连接，淡化缓存图层，不将演示值冒充真实测量。当前设备并未连接，本轮验证使用接口夹具，尚未做真实串口联调。

静态在线预览能运行地图、规划、编辑和演示；访问本机网关和保存视频需使用本地 server.py（浏览器跨源和 HTTPS 限制使在线页面无法直接调用本机 HTTP 网关）。

## 机器人图像接口

本地 REST 接口：POST /api/evidence，Content-Type: application/json：

    {
      "nodeId": 6,
      "image_base64": "<JPEG 或 PNG 的 base64，不含 data: 前缀>",
      "mime": "image/jpeg",
      "caption": "现场检测结果",
      "confidence": 0.91,
      "simulated": false
    }

实时模式读取事件并将贴图挂到对应节点。置信度由外部检测器提供，前端不生成检测结果。GET /api/evidence 返回最近 100 个事件；服务端重启后事件内存清空。上传文件位于 runtime/evidence，默认不加入 Git。

浏览器内也可调用：

    window.CaveMonitor.updateNode(6, { risk: 0.88 });
    window.CaveMonitor.addEvidence({nodeId:6,url:'assets/inspection-1.jpg',simulated:true});

updateNode 用于外部适配器；若保持演示模式，演示序列会继续控制风险，请先切换手动调试。接口暂不向无人机或无人车发送动作命令。

## 地图与规划适用范围

navigation.json 使用 0.22 米 XY 网格。assets/site-constraints.json 记录按点云轮廓设置的场地边界、整高隔墙和左侧洞口。U 型通道与中间区域只能经洞口连接，两类平台均不得穿墙，无人机不得越顶。无人机沿地形保持 1.10 米离地高度，上限 1.50 米；地面模型中心距地面 0.13 米。未知的外部区域阻塞。

地面高度来自点云纵向低分位数近似，场地边界是按点云设置的演示几何约束，尚未实测标定。当前为 2.5D 几何路线，没有车辆运动学、飞行动力学或两平台间的同步避碰，不能将前端路径直接作为实机控制指令。演示中两条路线各用 40 秒完成，这是显示节奏，不是实际速度指令。风险表示待核验的目标，不自动作为几何障碍。

算法计时显示的是当前浏览器本次计算时间，不是论文对比结论。planner-validation.json 是本机单次确定性验证的记录，不能用于统计显著性或 SOTA 排名。

## 重新提取地图

scripts/extract_map.py 需要 numpy、scipy、rosbags、Pillow；依赖可用 pip 安装。脚本优先使用本机临时包目录，也支持普通 Python 环境。原始 bag 与参考截图不随在线前端上传。

    python scripts/extract_map.py --source "C:\\Data\\Philosophy\\小论文-agent\\flight_records\\handheld_capture\\20260911_234122_05eafa09"

## 验证

    node tests/planners.mjs
    python tests/test_server.py

包括四目标覆盖、唯一分配、独立细粒度碰撞检查、无风险不出路径、网关百分制分数、非法上游/非法证据拒绝、图像回传及录制字节保存。

## 文献与依赖

- Theta*: Nash et al., AAAI 2007, https://ocs.aaai.org/Library/AAAI/2007/aaai07-187.php
- Informed RRT*: Gammell et al., IROS 2014, https://arxiv.org/abs/1404.2334
- BIT*: Gammell et al., ICRA 2015, https://arxiv.org/abs/1405.5848
- Three.js r180, MIT License, https://threejs.org/ 。许可随 dist/vendor/THREE-LICENSE.txt 提供。


## 三组演示与示意检测

右栏“演示场景”可以选择 01 洞口协同、02 两端出发、03 内外核验。每组 64 秒，分别设置无人机/无人车起点、4 或 5 个风险点和不同的最终风险值。风险使用不同起始时刻、持续时间及曲率的非线性增长；默认设置下，同组跨越 0.45 风险阈值的时间差小于 2 秒。初始风险仍可用节点滑块调整。

悬浮图像在平台到达对应访问点后显示。已删除地面图像平面。框/分割多边形、类型和置信度均为示意，不运行检测模型；图片本身来自采集视频。点击悬浮图可放大。图像 API 也支持 defect、defect_en、confidence 和 annotation；box 使用归一化 [x,y,width,height]，polygon 使用归一化二维坐标列表。

“录制演示”录制当前所选场景，分别保存为 recordings/cave-inspection-demo-west.webm、cave-inspection-demo-opposite.webm、cave-inspection-demo-inside.webm。浏览器选用 MP4 时后缀相应变化，三组不会互相覆盖。需重启 server.py 才能使用新的分场景保存接口。

场景参数在 dist/scenarios.js。重建通行图执行 python scripts/configure_navigation.py；原提取通行图保留于 data/navigation-reconstruction.json。若重新运行 extract_map.py，先按新提取数据更新此备份，再应用拓扑配置。

新增验证：node tests/demo-scenarios.mjs。验证三组与三算法的全部组合、目标覆盖、起点、隔墙、逐段通行性及连续离地高度，结果见 demo-validation.json。
