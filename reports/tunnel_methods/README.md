# 隧道协同感知　·　复核入口

[论文 PDF](paper.pdf) · [可编辑 Markdown](paper.md) · [HTML 排版](paper.html) · [交互面板截图](comparison.png) · [三维场景截图](dashboard.png)

## 现场演示前如何查看

从项目根目录启动 `python cave_monitor/server.py`，访问 [本地监测页面](http://127.0.0.1:8790/)。右侧顶部“方法对照”独立展示四条归档结果，空间部分在打开时取当前场景快照。下方滑块将振动设为 5、40、75，分别呈现单源、同升无增益、互证。此面板只读，不下发指令。

要复核图 2，保持 Dataset0 长期监测，在第 174600 秒选择 S07。也可运行下方浏览器脚本复现。取消“仅显示局部异常”可看到其他格子。节点诊断报告本节点归属区内差距最大的相邻格。方法对照面板取全场最大的一对，故可能显示 N8。图层开关可比较 GP 与单源 Max，也可单独关闭邻站弧线。

## 实现索引

| 问题 | 入口 | 核对方式 |
| --- | --- | --- |
| 消除面积重复计权，核验帧时效 | [上传端](../../uav_flight_stack/src/cave_lora_uav/scripts/hover_seg_uploader.py) | 新版上传端标记 area_proxy。旧版未标记的质量仍按上报值解释。补传保留图像到达时间，模拟证据禁用控制。 |
| 整数需求与租期 | [调度器](../../tools/visual_inspection.py) · [网关](../../tools/gateway_dashboard.py) | 在快照 inspection.nodes[].policy 下比较 risk_bounds、poll_bounds_ms、worst_cost。旧字段 optimal_period_ms 只作连续参考。 |
| 图上卷积与方差缩减 | [空间模型](../../cave_monitor/dist/spatial-synergy.js) · [三维应用](../../cave_monitor/dist/app.js) | getTheoryState() 查看 gpNodes、synergyNodes，getFieldState() 查看单格 mean、rhoInfo、covered。两个函数均挂在 window.CaveMonitor 上。 |
| 异构协同 | [融合核心](../../tools/sensor_fusion.py) · [分析器](../../tools/risk_analyzer.py) · [网关界面](../../tools/gateway_dashboard/app.js) | 网关使用同节点传感器。三维端在有已确认且未到期的加密租约时加入视觉严重度。Shapley 对每个子集重新估计折扣。单源 Max 保留为报警下限。 |
| 终端一致性 | [机载监听](../../tools/uav_lora_ws/src/cave_lora_uav/scripts/risk_core.py) · [已有固件](../../include/InspectionLease.h) | 机载端沿用轻量信度计算和状态判据，不执行贡献枚举。现有 7 字节租约不变。 |

设备通道按 [NODE_MAP.csv](../../NODE_MAP.csv) 的当前编号分组，轮询范围取自 [AppConfig.h](../../include/AppConfig.h)。更换硬件映射时须同步检查 adjustable_channels 与 POLL_LIMITS_MS。未连接硬件、部署程序、烧录或实发无线指令。控制参数仍需实地标定。

## 重建

在项目根目录运行。前两步只读原始数据，重写论文源数据及前端两份派生资源。图表依赖现有研究环境和本机 nature_style。排版与界面脚本需要 Node.js、marked、Playwright 和 Edge。

```powershell
python reports/tunnel_methods/replay.py
node reports/tunnel_methods/validate.mjs
research/.venv/Scripts/python.exe reports/tunnel_methods/figures.py
$env:NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
node reports/tunnel_methods/print.cjs
node reports/tunnel_methods/check-ui.cjs
```

- [调度与协同源数据](source.json)记录归档帧、49 组纯裂缝输入及 101 组双模态输入。按任务目录和帧号可追溯至两份 mission_summary.json。模拟自变量不代表新拍摄的图像。
- [空间源数据](spatial.json)记录六档尺度、每组误差与有效数、网格、点位及相邻格。报告的高分子集按被留出目标 ≥ 0.35 定义。未把后两天结果用于选参。
- [自动测试](test-log.txt)覆盖 81 项，76 项通过，5 项因缺少宿主 C++ 编译器跳过。另有 6 项监测服务、5 项无人机框架、8 项基线渲染及图模型、离线状态和 Edge 界面测试通过。历史校验脚本对字节敏感，工作区 5 个文本文件为 CRLF，改用临时副本的 Git 索引原始 LF 字节后全部 27 项和 1,277 个覆盖格检查通过。历史数据未修改。

```powershell
$env:PYTHONPATH="$PWD/research/.venv/Lib/site-packages"
python -m unittest discover -s tests
python -m unittest discover -s cave_monitor/tests -p test_server.py
node cave_monitor/tests/graph-fusion.mjs
node --experimental-vm-modules cave_monitor/tests/frontend-state.mjs
node tests/test_single_baseline_frontend.js
```

## 图件检查

[矢量 PDF](figures/pdf) · [可编辑 SVG](figures/svg) · [320 dpi PNG](figures/png) · [落版字号检查](figures/landed.json)

| 面板 | 内容 | 绘制与落版尺寸 | 正文 / 刻度 / 图例字号 |
| --- | --- | --- | --- |
| 1a、1b | 敏感性带、设备轮询阶梯图 | 各 88 × 61 mm，1 倍 | 9.5 / 9 / 8 pt |
| 2 | 风险六边形图 | 180 × 78 mm，1 倍 | 9.5 / 9 / 点号 8.5 pt |
| 3a、3b | 信度、未知质量与贡献曲线 | 各 88 × 61 mm，1 倍 | 9.5 / 9 / 8 pt |

使用 nature_style 并固定画布，防止紧裁改变物理宽度。Arial 正文，PDF TrueType 42，SVG 保留文字。按左右位置引用双图，无额外面板字母。线图蓝、橙区分通道，绿为信度，灰为 Max，浅蓝为情景范围。图 2 使用 viridis 色标、灰色低支撑格、白点和橙色邻格标识，增加坐标与节点编号以便复核。单独图例随同各线图导出。1b 放大了 250–325 ms 轴段，图注明示。所有图件为原创 RGB 矢量，单文件小于 50 MB，无照片或外部底图。逐页渲染复核 6 页中文和图表，未发现裁切或重叠。规格检查结果为严重 0、主要 0、次要 0。

