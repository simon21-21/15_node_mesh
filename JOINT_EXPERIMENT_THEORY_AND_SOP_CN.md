# 空地协同隧道监测联调实验：三大核心理论基础、代码实现与离线部署/烧录 SOP

更新日期：2026-12-10  
适用工程：`heltec_e290_hf_15node_mesh`（15 节点 LoRa Mesh 固定感知网 + 1 架纯激光雷达无人机 UAV-01 + 1 辆地面无人车 UGV-01 + 地面网关与三维风险监测前端）

---

## 现行方法与验证（2026-12-19）

参见[论文与配图](reports/tunnel_methods/paper.pdf)、[可编辑稿](reports/tunnel_methods/paper.md)及[代码与复现入口](reports/tunnel_methods/README.md)。以下首版方法保留供追溯，当前部署与结果解释以新版为准。

- 地面端按检出率与误报率情景得到风险范围，在节点实际装配的设备上枚举整数需求。连续最优值仅供参考。缺失占比、缺失质量、过期、模拟或超距证据不能请求降频。
- 空间场使用图过程卷积构造统一协方差。4 m 是默认绘制上限，信息覆盖按每个格子的后验方差缩减判断。初始尺度为工程假设，Dataset0 的 1.25 倍系数仅用于合成长期回放。
- 节点内分解 Shapley 贡献。缺测报警独立处理，邻站关联弧仅作解释，跨节点信息经 GP 传播一次。打开前端侧栏“方法对照”可查看 4 条归档分割回放、相邻格和交互模拟。

<details>
<summary>2026-12-10 首版推导（历史方案，以下表格与阈值不代表当前现场标定）</summary>

## 第一部分：三大核心学术问题的顶会顶刊理论基础与代码落地

### 1. 无人机/无人车视觉检测结果如何量化为固定节点的检测周期调整策略

#### 1.1 顶会顶刊理论依据
- **视觉损伤严重度指数（VDSI）**：参考 *Automation in Construction* 与 *Computer-Aided Civil and Infrastructure Engineering* 中针对混凝土衬砌裂缝（crack）与剥落（spalling/peeling）的像素级分割定量评估方法，按结构危害权重综合分割面积占比与模型置信度。
- **双向贝叶斯对数几率风险更新（Bayesian Value of Information / Pre-posterior SHM）**：
  - D. Straub, *"Value of information analysis with structural reliability methods"*, **Structural Safety**, 49:75–85, 2014.
  - M. Pozzi & A. Der Kiureghian, *"Assessing the value of information for long-term structural health monitoring"*, **Mechanical Systems and Signal Processing (MSSP)** / SPIE SHM, 2011–2012.
- **风险–能耗凸优化闭式采样周期律（Optimal Risk-Energy Adaptive Sampling in WSN/SHM）**：参考 *IEEE Transactions on Industrial Informatics (TII)* / *IEEE Internet of Things Journal (IoTJ)* 无线传感网事件检测延迟与能耗联合优化模型。

#### 1.2 数学推导（三步闭式量化链路）
1. **步骤一：视觉损伤严重度指数（VDSI）**
   针对 TPSegFormer 分割输出的裂缝占比 $r_c$、剥落占比 $r_p$ 与平均置信度 $c \in [0.5, 1]$，构造非线性饱和严重度指标（剥落对块体坠落风险权重高于细微裂缝，$\lambda_c = 35,\; \lambda_p = 50$）：
   $$S_v = c \cdot \Big(1 - \exp\!\big(-(\lambda_c r_c + \lambda_p r_p)\big)\Big) \in [0, 1]$$

2. **步骤二：双向贝叶斯对数几率后验更新**
   设固定节点当前先验风险为 $p_0 = \text{clip}(r_{\text{node}}, 0.05, 0.95)$，对数几率 $L_0 = \ln\frac{p_0}{1 - p_0}$；视觉检测器标定灵敏度 $\text{TPR} = 0.92$、误报率 $\text{FPR} = 0.05$：
   - **正检出（拍到裂缝或剥落，$r_c \ge 0.2\%$ 或 $r_p \ge 0.2\%$）→ 加密监测（Boost 模式）**：
     $$L_{\text{post}}^+ = L_0 + \eta^+ (0.35 + 0.65\, S_v)\ln\frac{\text{TPR}}{\text{FPR}},\qquad p_{\text{post}} = \sigma(L_{\text{post}}^+)$$
   - **阴性核验（到达高风险点位拍摄到清晰画面，但未检出裂缝与剥落）→ 适度降频（Relax 模式）**：
     $$L_{\text{post}}^- = L_0 + \eta^- c_{\text{clear}}\ln\frac{1-\text{TPR}}{1-\text{FPR}},\qquad p_{\text{post}} = \max\!\big(0.04,\; \sigma(L_{\text{post}}^-)\big)$$
     取 $\eta^- = 0.70 < \eta^+ = 0.95$（体现“视觉仅观测衬砌表观，不能完全替代内部力学监测”的保守工程原则）。

3. **步骤三：风险–能耗凸优化平方根采样律（Closed-Form Optimal Period）**
   最小化单位时间综合代价（单次采样/通信能耗功率 $E_0 / T$ 与风险加权平均检测延迟损失 $\frac{1}{2}\lambda_R p_{\text{post}} T$）：
   $$\min_{T \in [T_{\min}, T_{\max}]} J(T) = \frac{E_0}{T} + \frac{1}{2}\lambda_R \, p_{\text{post}} \, T$$
   令 $\frac{\partial J}{\partial T} = 0$ 得闭式最优采样周期（$E_0 = 0.06\,\text{J},\; \lambda_R = 1.60\,\text{J}\cdot\text{s}^{-2}$）：
   $$T^* = \text{clip}\!\left(\sqrt{\frac{2 E_0}{\lambda_R \, p_{\text{post}}}},\; T_{\min},\; T_{\max}\right)$$
   并由固件既有二次轮询映射 $T = T_{\min} + (T_{\max}-T_{\min})(1-d)^2$ 反解出精确需求百分比 $d^* \in [0, 1]$ 与动态租约时长 $H^* \in [40, 120]\,\text{s}$：
   $$d^* = 1 - \sqrt{\frac{T^* - T_{\min}}{T_{\max} - T_{\min}}}$$

#### 1.3 代码与协议落地（零帧长开销兼容）
- **固件协议**（`include/Protocol.h`、`include/InspectionLease.h`、`src/AdaptiveAcquisition.cpp`、`src/main.cpp`）：
  - 复用 7 字节 `InspectionSetPayload` 的 `sensorMask` 最高位 `bit 7 (0x80, INSPECTION_MODE_RELAX)`：
    - `bit 7 = 0`（**Boost 加密**）：$d_{\text{eff}} = \max(d_{\text{local}}, d^*)$，且高需求时 LoRa 上报临时提速至 500 ms；冻结正常基准与 RLS 权重更新；
    - `bit 7 = 1`（**Relax 降频**）：$d_{\text{eff}} = \min(d_{\text{local}}, d_{\text{cap}})$，LoRa 上报放松至 3000 ms；**内置安全门控**：一旦节点本地突发严重异常（`localRisk >= 0.85`），立即自动解除 Relax 限制恢复高频采集！
- **地面决策引擎**（`tools/visual_inspection.py` 中 `VisualSamplingPolicy` 与 `InspectionCoordinator`）：支持 UAV-01 与 UGV-01 双平台独立跟踪与 `hover_confirmed` 即时闭环下发。

---

### 2. 前端固定节点覆盖范围与同一地块不同网格风险值差异的科学理论基础

#### 2.1 顶会顶刊理论依据
- **非欧几里得流形上的测地线 Matérn-3/2 高斯过程 / 克里金（Geodesic Matérn-3/2 GP）**：
  - C. E. Rasmussen & C. K. I. Williams, *Gaussian Processes for Machine Learning*, MIT Press, 2006.
  - F. Lindgren, H. Rue, J. Lindström, *"An explicit link between Gaussian fields and Gaussian Markov random fields: the stochastic partial differential equation approach"*, **JRSS-B**, 73(4):423–498, 2011.
  - V. Borovitskiy et al., *"Matérn Gaussian Processes on Riemannian Manifolds"*, **NeurIPS 2020**.
- **子模信息增益覆盖与 GP-UCB 不确定度边界**：
  - A. Krause, A. Singh, C. Guestrin, *"Near-Optimal Sensor Placements in Gaussian Processes: Theory, Efficient Algorithms and Empirical Studies"*, **JMLR**, 9:235–284, 2008.
  - N. Srinivas et al., *"Gaussian Process Optimization in the Bandit Setting: No Regret and Experimental Design"*, **ICML 2010** / **IEEE Trans. Information Theory**, 2012.

#### 2.2 数学建模（为什么覆盖范围不同、为什么相邻网格风险值不同）
1. **U 型隧道流形测地线距离 $d_{\mathcal{M}}(x, x_j)$**：在无遮挡隧道六边形通行图上运行 Dijkstra 最短路径，保证空间相关性沿巷道连续传播、**严格不穿透中央岩壁隔墙**。
2. **按物理机理标定的特征空间相关尺度 $\ell_m$**（取代原先无依据的统一 1.0 m 半径）：

   | 节点类型 | 物理感知机理 | 相关尺度 $\ell_m$ | 观测噪声 $\sigma_n$ | 信息覆盖半径 $R_{\text{eff}}$（$\rho_{\text{info}} \ge 0.20$） |
   |---|---|---:|---:|---:|
   | `water`（振动+位移+水浸） | 局域裂隙渗漏场 | 1.35 m | 0.07 | **1.33 m** |
   | `inclination`（振动+倾角） | 支护节段倾覆应力场 | 1.75 m | 0.08 | **1.72 m** |
   | `distance`（振动+位移） | 弹性波与衬砌收敛场 | 1.90 m | 0.08 | **1.87 m** |
   | `environment`（振动+环境） | 洞室微气候扩散场 | 2.40 m | 0.11 | **2.31 m** |
   | `temperature`（振动+温湿度） | 热湿对流扩散场 | 2.60 m | 0.12 | **2.48 m** |

3. **非平稳异构 Matérn-$\frac{3}{2}$ 核与 GP 后验均值/方差**：
   $$K_{ij} = \sqrt{\frac{2\ell_i\ell_j}{\ell_i^2+\ell_j^2}}\left(1 + \frac{\sqrt{3}\,d_{\mathcal{M}}(x_i,x_j)}{\ell_{ij}}\right)\exp\!\left(-\frac{\sqrt{3}\,d_{\mathcal{M}}(x_i,x_j)}{\ell_{ij}}\right),\quad \ell_{ij}=\sqrt{\frac{\ell_i^2+\ell_j^2}{2}}$$
   $$\mu_{\text{post}}(x) = \mu_0 + \mathbf{k}_*(x)^\top(\mathbf{K}+\mathbf{D}_{\sigma_n^2})^{-1}(\mathbf{y}-\mu_0\mathbf{1}),\qquad \rho_{\text{info}}(x) = 1 - \frac{\sigma_{\text{post}}^2(x)}{\sigma_f^2}$$
   - **同一节点不同六边形柱高差异**：严格来自 GP 后验均值 $\mu_{\text{post}}(x)$（吸收本节点及沿隧道可达邻近节点的协同插值）；
   - **柱子明暗与覆盖边界**：由归一化方差缩减（信息覆盖度）$\rho_{\text{info}}(x) \ge \tau_{\text{cov}}$ 决定，重叠区方差被联合压缩，外缘平滑过渡至先验基线。
- **代码落地**：`cave_monitor/dist/spatial-synergy.js` 与 `cave_monitor/dist/app.js`（支持一键切换 **`GP地统计 + DST协同`** 与 **`单源 Max 基线`** 实时对照）。

---

### 3. 不同传感器之间的协同理论基础与前端直观可视化区别

#### 3.1 顶会顶刊理论依据
- **冲突感知改进 Dempster–Shafer 证据理论（Jousselme 距离 + Deng 可信度折扣 + Appriou 非对称 BPA）**：
  - G. Shafer, *A Mathematical Theory of Evidence*, Princeton University Press, 1976.
  - A. Appriou, *"Uncertain data aggregation in classification and tracking processes"*, 1998（单模态常态部分否定建模，避免“无振动否定静态倾覆/渗水”）。
  - C. K. Murphy, *"Combining belief functions when evidence conflicts"*, **Decision Support Systems**, 29(1):1–9, 2000.
  - Y. Deng, W. Shi, Z. Zhu, Q. Liu, *"Combining belief functions based on distance of evidence"*, **Decision Support Systems**, 38(3):489–493, 2004.

#### 3.2 数学建模（节点内异构模态 + 跨节点测地线物理耦合）
1. **辨识框架** $\Theta = \{A\text{ (异常)},\; N\text{ (正常)}\}$，各模态构造非对称基本概率指派（BPA）：
   $$m_k(A) = \alpha_k r_k,\qquad m_k(N) = \alpha_k \beta_{\text{neg},k}(1 - r_k),\qquad m_k(\Theta) = 1 - m_k(A) - m_k(N)$$
2. **跨模态物理耦合矩阵 $C_{ab}$**：位移↔倾角 ($0.92$)、振动↔位移 ($0.90$)、振动↔倾角 ($0.85$)、水浸↔位移/倾角 ($0.82$)、视觉↔力学量 ($0.95$)、温湿度↔力学量 ($0.38\text{--}0.40$)。
3. **Deng 证据距离加权与 Dempster 正交合成**：
   - 计算 Jousselme 距离 $d_J(m_i, m_j)$ 与耦合支持度 $\text{Sup}(m_i) = \sum_{j \ne i} C_{ij}(1 - d_J(m_i, m_j))$，归一化得可信权重 $\text{Crd}_i$ 进行 Shafer 折扣后再行 Dempster 合成；
   - 输出融合置信度 $\text{Bel}(A)$、认知不确定度 $m(\Theta)$、冲突系数 $K$、**协同增益** $\Delta_{\text{syn}} = \text{Bel}(A) - \max_k r_k$，并区分四类状态：
     - **`visual_confirmed`（空地视觉互证，洋红色高亮）**：固定传感器 + UAV/UGV 视觉分割共同确认；
     - **`corroborated`（多源 DST 协同互证，珊瑚红高亮 + 3D 协同耦合弧线）**：≥2 类异构传感器一致升高，$\Delta_{\text{syn}} > 0$ 且 $m(\Theta)$ 显著收敛；
     - **`single_modal`（单源孤立告警，琥珀黄警示圈）**：仅单一模态升高、冲突度 $K$ 高、不确定度高，提示空地平台核验（抑制误报但保留安全告警）；
     - **`baseline`（基线平稳）**。

#### 3.3 前端如何直观看出区别
1. **三维场景中**：
   - 多源互证节点之间亮起 **3D 跨模态协同耦合抛物弧线**（可按图层开关 `多传感器协同耦合弧` 独立显隐）；
   - 节点标签与柱体颜色明确区分 `[DST协同]`（珊瑚红）、`[视觉互证]`（洋红）与 `[单源]`（琥珀黄）；
   - 侧边栏顶部提供 **`GP地统计 + DST协同`** vs **`单源 Max 基线`** 一键对照切换按钮，点击即可直观看到覆盖半径、柱高平滑分布、协同弧线与风险分数的即时变化。
2. **选中节点“理论模型诊断”卡片 & 网关看板节点卡片**：
   - 实时展示 Matérn $\ell_m$、有效半径 $R_{\text{eff}}$、GP 均值±标准差、$\rho_{\text{info}}$、DST `Bel` vs `Max`、协同增益 $\Delta$、冲突 $K$、各模态分项进度条、跨节点协同伙伴及视觉→周期闭环 `VDSI / P_post / T* / Boost|Relax`。

---

</details>

## 第二部分：联调实验系统架构（8–10 固定节点 + 1 UAV + 1 UGV）

```text
[隧道 8~10 固定节点 (选配 ID 1..15)] ── 923MHz LoRa V4 ──┬──▶ [地面网关 E290 N240] ──▶ gateway_dashboard (:8765) ──▶ cave_monitor 3D (:8790)
                                                          │                                 ▲ (视觉核验 Boost/Relax 下行 INSPECT)
                                                          ├──▶ [无人机 E290 N17] ──▶ UAV-01 (右臂已标定 2~3 点: N14/N12/N11)
                                                          │                            └─ TPSegFormer 悬停分割 → POST /api/uav/telemetry
                                                          └──▶ [无人车 E290 N16] ──▶ UGV-01 (U型隧道另一侧: N6/N7/N8/N9)
                                                                                       └─ TPSegFormer 驻停分割 → POST /api/ugv/telemetry
```

- **推荐 10 节点布设方案（覆盖全部 5 类传感器且兼顾双臂协同）**：
  - **洞口与过渡段（2 个）**：`N1`（振动+位移）、`N4`（振动+倾角）
  - **无人机侧（右臂/下臂，4 个）**：`N14`（对应 1 号板，振动+位移+水浸）、`N13`（振动+位移+水浸）、`N12`（对应 2 号板，振动+温湿度）、`N11`（对应 3 号板，振动+温湿度）
  - **无人车侧（U 型隧道另一侧/上臂，4 个）**：`N6`（振动+倾角）、`N7`（振动+环境+水浸）、`N8`（振动+环境+水浸）、`N9`（振动+环境+水浸）
- **人为扰动 3–4 个节点示例**：
  - 无人机侧扰动 2–3 个：如遮挡 `N14` 激光测距（或浸水）+ 敲击/加热 `N12` + 扰动 `N11`（其中可故意设 1 个点位不放裂缝板，用于验证**“无病害 → Relax 适度降频”**！）。
  - 无人车侧扰动 1–2 个：如倾斜 `N6` 超过 2° + 浸水 `N7`（形成 `N6` 倾角 ↔ `N7` 渗漏的跨节点 DST 协同互证！）。

---

## 第三部分：离线准备、烧录、上传与现场联调逐步操作 SOP

> **当前设备均不在线**，以下脚本均已在本机准备就绪并完成离线验证。待设备拿回/上电后按顺序执行即可。

### 阶段 1：固定节点、网关、N16、N17 固件编译与烧录（PC + USB-C）
1. **前提**：在装有 PlatformIO（`pio`）的电脑或 VS Code PlatformIO 终端中，**每个 E290 上电前务必先拧紧 923 MHz 天线**。
2. **双击运行**：`scripts\一键烧录联调节点.cmd`（或 PowerShell 执行 `powershell -ExecutionPolicy Bypass -File scripts\flash_experiment_nodes.ps1`）：
   - 选项 `[1]`：离线预编译全部 18 个固件环境（网关 + N16 + N17 + N1..N15），先确认零编译报错；
   - 选项 `[2]`：按顺序引导插入 USB-C，一键烧录本次推荐 10 固定节点 + 网关 240 + 无人车 N16 + 无人机 N17；
   - 选项 `[3]`：自定义节点编号列表（例如 `-BatchNodes "240,17,16,6,7,8,11,12,14"`）；
   - 烧录 `N16`/`N17` 后脚本会自动通过 115200 串口发送 `PING` 与 `STATUS`，确认返回 `radio=OK`。

### 阶段 2：上传更新代码至无人机（`drone-lidar`）
无人机上电并接入校园网 / Tailscale 后，在本机执行：
```powershell
powershell -ExecutionPolicy Bypass -File uav_flight_stack\sync_to_drone_lidar.ps1
```
- 单条 SSH 连接自动同步并校验全部 14 个文件（含新版 `lidar_inspection_mission.py`、`hover_seg_uploader.py`、`risk_core.py`、`uav_lora_node.py`），自动运行语法检查、LoRa 触发干跑 `--lora-risk-json '{"14":0.88,"11":0.76}'` 及 4/4 单元测试。
- 接入 E290 N17 后，在无人机端校验硬件：
  ```bash
  ~/cave_lora_ws/check_hardware.sh --listen-sec 5
  ```

### 阶段 3：上传更新代码至无人车（UGV）
1. 在本机 `~/.ssh/config` 中配置无人车别名 `Host ugv`（或在命令中直接传 `-HostAlias nvidia@<UGV_IP>`）。
2. 执行一键部署脚本：
   ```powershell
   powershell -ExecutionPolicy Bypass -File ugv_inspection_stack\sync_to_ugv.ps1 -HostAlias ugv
   ```
   - 自动部署 `ugv_inspection_stack/`、`hover_seg_uploader.py`（与无人机共用完全相同的 TPSegFormer 推理引擎）以及 `cave_lora_ws` 的 N16 LoRa 接收与 DST 风险引擎，并自动跑通干跑校验。
3. **现场补齐无人车坐标**：实地测量 U 型隧道另一侧起点与各停靠点坐标后，修改无人车上 `~/ugv_inspection_stack/config/ugv_targets_template.json` 中的 `pose` 与 `assigned_nodes`，并将 `"calibrated": true`。

### 阶段 4：现场联调执行步骤
1. **启动地面站（PC）**：
   - 插入已烧录的网关 E290（Node 240），双击 **`scripts\start_ground_station_joint.cmd`**；
   - 浏览器打开 `http://127.0.0.1:8790`，数据源选择 **`真实网关`**，点击 **`连接`** 与 **`连接无人机`**；
   - 确认顶部模型处于 **`GP地统计 + DST协同`**（可随时切到 `单源 Max 基线` 给专家展示前后对比）。
2. **固定节点上电并稳定基线（约 90 秒）**：
   - 将 8–10 个固定节点沿 U 型隧道两侧布设并上电，在地面看板（`:8765`）确认所有节点 `ONLINE` 且完成 64 点正常基准学习。
3. **启动无人机与无人车待命（LoRa 风险监听模式）**：
   - **无人机端**：先启动 N17 LoRa 接收（仅认领右臂节点 `11,12,14`）：
     ```bash
     python3 ~/cave_lora_ws/src/cave_lora_uav/scripts/uav_lora_node.py --platform uav --assigned-nodes 11,12,14
     ```
     再以 LoRa 触发模式启动飞行框架（`--wait-lora`）：
     ```bash
     bash ~/28com_uav_riskmap/shfiles/lidar_inspection_flight.sh start --wait-lora
     ```
   - **无人车端**：接入 E290 N16 后一键启动：
     ```bash
     FRONTEND_URL=http://<PC_IP>:8790 ASSIGNED_NODES=6,7,8,9 bash ~/ugv_inspection_stack/shfiles/start_ugv_joint_inspection.sh
     ```
4. **人为扰动 3–4 个固定节点并观察全闭环**：
   - 扰动目标节点后，观察：
     1. **LoRa 传输**：地面看板、无人机 `/cave_lora/risk_map_json`、无人车 `/cave_lora/risk_map_json` 同步收到高风险节点编号与 DST 融合分数；
     2. **前端可视化**：三维界面对应区域 GP 风险柱升高；若相邻异构节点同时扰动（如 `N6` 倾角 + `N7` 渗水），立刻出现 **3D 跨模态协同弧线**、`[DST协同]` 标签与正向协同增益 $\Delta_{\text{syn}} > 0$；
     3. **空地出发与检测**：UAV 沿右臂依次悬停检测触发的 2–3 个点位后自动返航降落；UGV 沿 U 型隧道另一侧依次驻停检测后自动返回起点；
     4. **视觉→周期双向闭环验收**：
        - **拍到裂缝/剥落的点位**：地面看板显示 `病害加密 (Boost) · VDSI / P / T*`，网关串口下发 `INSPECT,node,hold,mask(3|7),demand,id`，核对 `IACK` 与 `SCTRL`。逐通道比较 `poll_bounds_ms`，勿将连续参考当成实测值。需求达到 70% 时才请求 500 ms 上报；
        - **阴性且通过降频门控的点位**：地面看板显示 `无病害降频 (Relax) · P / T*`，网关下发 `INSPECT,node,hold,135,demand_cap,id`，节点回复 `IACK` 并安全降低采样与上报频率（同时保持 `localRisk >= 0.85` 紧急突破保护）。
