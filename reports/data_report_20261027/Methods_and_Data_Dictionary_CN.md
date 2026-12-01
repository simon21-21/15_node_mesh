# CAVE 数据报告：方法、参数与数据字典

版本：2026-10-27。与24页PDF配套；Data0指Dataset0。本次只读分析未覆盖原始观测、Dataset0、前端、固件或规则配置。

## 1. 来源与分析资格

历史采集为室内/台架与隧道混合，缺逐文件场景映射，不能把全部数据称为隧道实测。原始接收行、唯一采样、有效模态与训练窗口采用不同分母。

- 14份历史CSV共68,891行；不重复计入labeled、SQLite或snapshot副本。
- 两份具protocol_version=4、demo=false元数据的会话，共50,077原始行；它们证明导出格式，不自动证明场景真实性与计量溯源。
- 本次重审34,410唯一事件；33,891行至少一个有效模态，519行全掩码。
- 其他12份共18,814行，单位/协议未核验，保留盘点，不混入主物理量分布。
- 旧labeled合计50,076行，比raw少1行。旧is_unique_sample共35,102、training_eligible共34,944，均是旧规则产物，不能替代本次质量复核。
- Dataset0为96h合成序列，3,274,643观测、4,948无效行、69,120节点分钟窗口；合成时标2026-10-01 UTC起，不与现场时间拼接。
- 本报告未新增训练或真实损伤识别准确率；规则标签不是独立真值。

| 原始文件 | 行数 | 跨度/s | 主分析 | SHA-256前12位 |
| --- | --- | --- | --- | --- |
| sensor_mesh_20260827_164412.csv | 58 | 110.485 | 待核验 | 879861151854 |
| sensor_mesh_20260830_175419.csv | 6 | 75.123 | 待核验 | f76e876e83a3 |
| sensor_mesh_20260830_195428.csv | 10 | 149.786 | 待核验 | 59e56f49f028 |
| sensor_mesh_20260830_201015.csv | 46 | 675.036 | 待核验 | 5cbf54d500c3 |
| sensor_mesh_20260830_202216.csv | 22 | 315.156 | 待核验 | 8f79e19418b0 |
| sensor_mesh_20260909_165245.csv | 440 | 509.655 | 待核验 | 35e5bba39816 |
| sensor_mesh_20260909_180634.csv | 947 | 1027.356 | 待核验 | 4e1657f93b35 |
| sensor_mesh_20260910_222119.csv | 3989 | 481.783 | 待核验 | ed8f3303c93a |
| sensor_mesh_20260921_172103.csv | 44 | 30.539 | 待核验 | 53f2ebf204a8 |
| sensor_mesh_20260921_180218.csv | 50 | 34.634 | 待核验 | c6ea11ba8672 |
| sensor_mesh_20261013_144844.csv | 6139 | 5902.730 | 待核验 | e9e8534d3800 |
| sensor_mesh_20261015_092057.csv | 7063 | 1987.925 | 待核验 | 9e0d64b4543c |
| sensor_mesh_20261015_095415_687304.csv | 10626 | 2344.717 | V4 | c53844f5b8a8 |
| sensor_mesh_20261015_104730_456273.csv | 39451 | 15049.246 | V4 | 35131140b6e3 |


V4两会话跨度分别2344.717s、15049.246s，累计约4.83h，中间有间断；不代表全部节点累计有效时长。合法节点并集为S02/S03/S04/S05/S08/S09/S10/S11/S14/S15；S03仅6条原始记录。

## 2. 数据类型与采集参数

S01–03：WTVB01+SGF；S04–06：WTVB01+HWT901B-485；S07–09：WTVB01+FST100-2001+FST100-2113A；S10–12：WTVB01+FST100-2001；S13–15：WTVB02+SGF+FST100-2113A。完整20个物理通道见data_dictionary.csv。

当前默认采样和上报档位500/1000/3000ms，默认1000ms；稳定3样本后可降频。远程normal/warning/high对应3000/1000/500ms；当前固件收到风险档位后同时更新采样与上报。普通固定上报与本地采样自适应须分开解释。

当前RS485 9600baud、Modbus超时500ms，常规总线间隔40ms、环境节点220ms，环境读取最多2次。当前LoRa默认923MHz/BW500kHz/SF7/CR4-5/13dBm/前导码8/同步字0x12/TTL4，beacon60s、route timeout180s。这些是当前默认，不是每个历史会话已冻结的实参。

本次源uptime相邻正差分：median1.001s、p95=3.001s、max445.786s；PC接收间隔另算。缺发送尝试计数时，长间隔不能严格换算丢包率。UI刷新10Hz、前端检查点300s、视频30fps都不是采样率。

## 3. 分辨率、精度与温度条件

| 量 | 编码/寄存器步长 | 本批精度证据 |
| --- | --- | --- |
| 加速度 | 1/2048g | 缺独立标定；可能含重力 |
| 速度 | 0.01mm/s | 不等于±0.01mm/s精度 |
| 振动位移 | WTVB01 1μm；WTVB02 1或0.01μm | DRM档位历史缺失 |
| 频率 | 0.1Hz | 不是波形采样带宽 |
| 片温 | 0.01°C | 不是环境温度精度 |
| 倾角 | 180/32768°≈0.00549° | 缺安装/动态/磁干扰校准 |
| 环境温湿度 | 0.1°C / 0.1%RH | 缺本批误差曲线 |
| 距离 | 32位整数导出 | 实际物理标尺待核实 |
| 水浸 | 二值状态 | 干湿极性、响应延迟待验证 |
| 时间 | uptime毫秒、PC毫秒级时间戳 | 粒度不代表同步精度 |

SGF驱动把注释称micrometres的32位寄存器直接赋给distanceMm，未缩放。本文沿用字段名统计初始参考差，但在已知距离多点对照前，不把它当作已溯源毫米，不与Dataset0毫米误差直接比较。

历史无温箱设定、预热时间、恒温稳定区间、设备序列号及温补曲线。有效V4环境温度n=13543，min1.5°C、median23°C、p01–p99=19.8–32.8°C、max89.3°C。极值通过宽软件范围仍需核验，不可当成温控设定。

Dataset0温度为T=19+1.8sin(2πt/86400)+0.025x+ε，ε~N(0,0.08²)°C。湿度为65+4sin(2πt/86400+0.8)+6smooth(day;2.4,3.8)exp(-[(x-8.9)²+(y-0.5)²]/5)，噪声σ0.2%RH。其有效温度17.040–21.459°C；模拟时间误差字段固定20ms，不是实测同步精度。

## 4. 边际分布与统计单位

| 来源/通道 | 有效n | min | p01 | median | p99 | max |
| --- | --- | --- | --- | --- | --- | --- |
| V4unique/acc_x_g | 33512 | 0.003418 | 0.003418 | 0.017578 | 0.9917 | 1.022 |
| V4unique/acc_y_g | 33512 | -7.2324 | 0.003906 | 0.022949 | 0.39974 | 12.76 |
| V4unique/acc_z_g | 33512 | 0.00293 | 0.01416 | 0.96582 | 0.99902 | 12.008 |
| V4unique/vel_x_mm_s | 33512 | 0 | 0 | 0 | 307 | 648 |
| V4unique/vel_y_mm_s | 33512 | 0 | 0 | 0 | 333 | 641 |
| V4unique/vel_z_mm_s | 33512 | 0 | 0 | 0 | 268.89 | 639 |
| V4unique/disp_x_um | 33512 | 0 | 0 | 0 | 59.89 | 24576 |
| V4unique/disp_y_um | 33512 | 0 | 0 | 0 | 63.89 | 1351 |
| V4unique/disp_z_um | 33512 | 0 | 0 | 0 | 50 | 24577 |
| V4unique/freq_x_hz | 33512 | 0 | 0 | 0 | 1204 | 2515 |
| V4unique/freq_y_hz | 33512 | 0 | 0 | 0 | 1204 | 4006 |
| V4unique/freq_z_hz | 33512 | 0 | 0 | 0 | 1204 | 4006 |
| V4unique/sensor_temp_c | 33512 | 19.32 | 19.88 | 22.98 | 28.28 | 60.84 |
| V4unique/distance_mm | 11595 | -4470 | -3047 | 174 | 675 | 13849 |
| V4unique/roll_deg | 8491 | -179.98 | -12.832 | -2.455 | 31.058 | 179.98 |
| V4unique/pitch_deg | 8491 | -161.76 | -21.767 | 0 | 7.41 | 177.75 |
| V4unique/yaw_deg | 8491 | -176.99 | -74.127 | 0.065002 | 157.19 | 179.45 |
| V4unique/ambient_temp_c | 13543 | 1.5 | 19.8 | 23 | 32.8 | 89.3 |
| V4unique/relative_humidity_pct | 13543 | 11.7 | 28.5 | 44.9 | 52 | 93.3 |
| V4unique/leak_raw | 13603 | 1 | 1 | 1 | 1 | 1 |
| Dataset0/velocity_x_mm_s | 3269695 | 0.04 | 0.06 | 0.14 | 0.86 | 0.91 |
| Dataset0/relative_distance_mm | 1435496 | -0.349 | -0.166 | 0.108 | 11.035 | 11.337 |
| Dataset0/roll_deg | 425739 | -0.0499 | -0.0204 | 0.6845 | 0.9682 | 0.9977 |
| Dataset0/ambient_temp_c | 1408460 | 17.04 | 17.347 | 19.002 | 21.141 | 21.459 |
| Dataset0/humidity_pct | 1408460 | 60.146 | 60.893 | 65.774 | 71.045 | 72.27 |


V4距离、角度使用每节点/epoch初始参考差；环境量为绝对值。本表为有效行统计，图中ECDF只为绘图降点；p01–p99聚焦不删除尾部。Dataset0高频异常自然产生更多记录，必须区分记录比例与ΣΔt时间权重。

Dataset0周期0.5/1/3/30s对应1619098/762642/858343/34560行。30s仅三个隐藏参考点。训练state0/1/2为33883/428/189；验证13093/2374/1753；测试7462/1401/8417。它是明显未来状态转移压力测试，非IID均衡基准。

## 5. 预处理和异常处理

1. 冻结raw、session、协议、固件、参数和SHA-256；snapshot与原文件哈希一致才复用。
2. node_id在1–15，kind匹配能力，valid bits不得超出能力；有限数和软件范围按通道核验。
3. 振动13通道（含片温）、倾角3通道、环境2通道按寄存器块保持完整；独立模态仍保留。
4. 以(node,inferred epoch,sample_uptime_ms)去重；sequence辅助重启/乱序识别，不单独当作唯一采样或时间。
5. 异常源时钟跳变隔离，保留原行和原因，不污染后续epoch推断。epoch不是硬件boot_id。
6. 行级互斥去向：50077=34410保留+14731重复+875时钟隔离+61身份/位掩码拒绝。保留事件中1163行有部分质量问题；其中可能包含519全掩码行，不可重复相加。
7. 距离以初始有效值差，倾角wrap到[-180°,180°)；初值不是独立健康真值。
8. 结构性不适用留空，故障为unknown；1s接收时间桶带mask/age/line/packets/epoch。输入零仅为带掩码占位，不伪造健康读数。
9. 未对raw做截尾、全局插补、滤波或事后重标注；越界坏数隔离，尖峰/真实变化/仪器漂移分别复核。
10. median/IQR仅训练拟合。尺度下限acc0.002g/vel0.02mm-s/disp1μm/freq0.1Hz/片温0.1°C/距离字段1/倾角0.02°/环境温度0.1°C/湿度0.5%RH/水浸1是数值稳定参数，不是精度。

## 6. Dataset0生成设定

seed2601026；12固定点，S06/S09/S15仅留位置验证，S01/S07/S13哨兵。位置沿用CAVE配置，未进行最优布点。每硬件仅一个boot_id，无搬迁/重启；没有真实无线碰撞、传输延迟或电池模型。

背景振动0.08+0.007sin(t/13700+x)+0.004sin(t/7000+y)。持续源坐标/增长天数/幅值分别为(8.47,3.63)/1.15–2.10/0.58mm-s，(8.91,-0.99)/1.90–3.35/0.72，(2.97,1.43)/2.65–3.95/0.64。空间高斯宽度1.8m，叠加小幅调制。24次短激励每天6次、180–300s，幅值0.07/0.12/0.22、pulse/step轮替，详见events.json。

速度观测噪声σ0.006mm/s后量化0.01；Y/Z固定为X的0.78/0.6，故不能做真实三轴模态辨识。倾角辅助σ0.012°、距离σ0.08mm；无效概率0.0015。S05真倾角day1.6–3.7增到0.95°，S03/S13/S14真位移增到10mm；S04另注入0.7°偏移（day1.15–2.8）、S13注入1mm偏移（day1.8–3.6）。S07/S13/S14于day3.1后wet=1。

ground_truth来自未加仪器偏移的潜在状态；估计器不读取真值。潜在物理量总分按0.2/0.6定义state0/1/2，不是结构失效标签。

## 7. 两套风险规则

定义g(x;a,b)=clip((x-a)/(b-a),0,1)。

Dataset0：
- sv=g(vx;0.18,0.85)；sθ=g(|θobs-bθ|;0.15°,1.10°)；
- sd=g(|Δdobs-bd|;2mm,14mm)；Rnode=max(有效sv,有效saux,wet)；
- 观测分档0.45/0.80，不同于潜在标签0.2/0.6；
- estimates.raw_score在Monitor内计算，未含后加wet，而risk_score含wet，二者差不总是漂移校正量；
- 温湿度被保存，但不直接输入该节点总分。

历史V4：
- 振动max|xyz|：速度20.8–70.1mm/s，加速度0.3–2g，位移500–2000μm；
- 距离1500–1600导出单位为正常，偏离100满分；SGF物理标尺待核验；
- 倾角前5有效样本中位数基线，偏离0.5–2°，最近5样本至少3有效的极差0.3–1°；
- 环境温度正常5–35°C，-10/55°C满分；湿度正常20–80%，5/95%满分；
- 水浸相对启动状态变化满分；读取不完整贡献0.85，此项是质量问题；
- warning最近3次至少2次过0.45，high过0.8立即升级；降级稳定5次且保持10s。

旧risk_score以0–100导出，score_band是瞬时分档，risk_level有滞回。静止含重力1g在0.3–2g函数中得约0.412，不能当作振动故障。旧倾角规则直接角差未wrap，±180°附近需复核。两套阈值均非认证安全限值或坍塌概率；多模态max的误报机会未做真实校准。

## 8. 测点附近与六边形风险计算

只对同物理量振动建模。XY欧氏核Kij=exp(-||pi-pj||²/(2ℓ²))；wq=(K+0.04I)^(-1)kq；
μ(q)=0.08+wqᵀ(y-0.08)；
σ(q)=0.22sqrt(max(0.0025,1-wqᵀkq))；
Rhex(q)=g(μ;0.18,0.85)。

长度候选0.7/1.2/1.8/2.6m，经独立32场合成预试验留位置RMSE选2.6m。nugget0.04是归一核正则，不等于物理观测噪声方差。GP权重允许负值，非正权距离涂色。

六边形半径0.205m、面积0.1092m²、格心距约0.3551m；格心求值是展示近似，不等于该尺度实际空间分辨率。距最近固定点>2.8m不支持；当前前端还要求全部12点known，否则未知。倾角/水浸等节点综合分数不自动扩散到振动区域图。

重新读取隐藏S06/S09/S15与300s帧同刻配对：n3378，MAE0.0352765mm/s、RMSE0.0525649mm/s、名义95%区间实覆盖100%。区间偏保守，相邻时刻自相关，不是3378独立空间试验。

跨墙相关是合成材料假设，导航墙不是振动绝缘层。当前15位置未跑互信息优化；需现场激励、传播/变差函数和独立留位置验证后才能选择物理核与布点。Krause等的最优性结论不能用作本工程最优证明。

## 9. 变采样与反馈全部关键参数

随机游走KF初始m0.08/P0.0001，Q2e-7/s、R0.012²、Δt下限0.5s。z=innovation/sqrt(Ppred+R)，NIS=z²；GLR为k=4/8/16/32后缀窗口(Σz)²/(2k)的最大值。CUSUM=clip(C+min(4,|z|)-0.9,0,40)。

有效观测Rnode>=0.45或GLR>12或CUSUM>8或NIS>16加频到0.5s，保持45s；2m内邻域唤醒15s；降档间隔>=30s；健康时P+Q*3>0.00011选1s，否则3s；哨兵最长1s；wet独立覆盖0.5s。缺包不等于物理高风险。

原始任务每300s检查资格，分数>=0.45、目标冷却10800s；Theta*绕行，UAV/UGV为1/0.7m-s；原始核验时刻=开始+目标沿程/速度+20s，保留64任务/71反馈。

仅同位置/同模态/同单位参考，confidence>=0.9、age<=3s、NIS<=25且参考方差>0才更新偏移。初始b0/P0.09（对应单位平方），偏移Q2e-7单位²/s；参考σ0.02°或0.12mm，残差观测加0.015²deg²或0.1²mm²；接受后保持至少30s。真实变化保留，不归零；图像/检测框不提供计量校准。

全流MAE：S04 0.369397→0.142951°；S13 0.468520→0.166583mm。缺少无反馈随机对照，下降量不是因果收益证明。

最新演示独立1×，UAV下臂、UGV上臂，均左洞口进入；P01–P06是巡检参考点非传感器。3个约95s派生clip不修改原始64任务与数据，反馈无计量参考，accepted=false。94.8%几何覆盖定义为U廊道格心距任一路线<=1.5m，不是实机相机覆盖。

## 10. 窗口、数据结构与训练协议

历史现有视图：1s接收桶×15点×20通道，带mask/age/line/packets/epoch。history32s/horizon3s/stride3s，共2731窗口；train1108/val286/cal514/test823。会话内60/15/10/15%时间回退划分，完整输入/未来目标不跨区，不跨重启上下文；未验证跨隧道/安装泛化。

Dataset0：非重叠60s，train0–172500s、val172800–258900s、test259200–345600s，边界隔离300s；34500/17220/17280窗口，另purged120。所有节点同期归组。

w=Δt，mean=Σwx/Σw，var=Σwx²/Σw-mean²；valid_fraction=ΣvalidΔt/ΣallΔt。右端点近似边界误差最长3s；mean_interval=ΣΔt/records，不当作精确窗口时长/样本数。

默认特征valid_fraction、velocity_mean/max/sd、aux_mean/corrected_mean，带模态单位/掩码。target_*为监督目标；truth、排程和未来反馈禁止作为在线输入。现有60s特征无温湿度/wet，而目标可受wet影响；完整多模态任务须从raw另建版本，避免不可辨识任务或泄漏。

## 11. 关联键与字段

- 历史32列：pc_time_iso/mcu_rx_ms/node_id/node_kind/sequence/via_node/rssi_dbm/snr_db/hops/valid_mask/report_interval_ms/sample_uptime_ms及20物理通道。
- observations：sample_id/time_s/node_id/hardware_id/boot_id/placement_id/sample_interval_s/valid，三轴velocity、relative_distance、roll、温度、湿度、leak_raw、sensor_model、sample_time_uncertainty_ms。
- ground_truth：sample_id/time_s/node_id/true_velocity/true_relative_aux/injected_bias/true_state/label_source，限监督与离线评估。
- estimates：sample_id/node_id/risk_score/raw_score/bias_estimate/posterior_variance/innovation_nis/cusum/next_interval_s/reason；只输出有效固定点，必须以sample_id关联，不与raw逐行对齐。
- features：window_id/start/end/node/split/records/valid_records/valid_fraction/velocity_mean/max/sd/aux_mean/aux_corrected_mean/aux_unit/mean_interval/target_max_state/target_source。
- nodes/events/pilot/splits/sampling_changes/missions/feedback分别保存注册、事件、预试验、划分、控制、任务、校验。
- node_id不等于坐标、hops不等于距离、同硬件不等于同安装；新boot不无条件共享基线。

## 12. 发表前补录和验证

逐文件site_id与场景、安装坐标/方向/误差、设备序列号/DRM/量程、校准/预热、参考器具不确定度、温控/加载日志、独立事件真值、硬件boot_id/同步误差、发送/送达/ACK计数。

用独立日期/位置/事件重复，做同预算固定采样与闭环对照，分别汇报检测延迟、误报/小时、异常覆盖、采集量与成本。统计按会话/事件block bootstrap，不把高度相关逐行数据当作百万次独立试验。

## 13. 主要依据

- [Lu et al. (2026), adaptive sampling](https://arxiv.org/abs/2607.15235)。当前arXiv备注accepted IEEE ISSC2026；本工程改编框架，不引用其性能为本项目结果。
- [Leong et al. (2016 revised), variance-based scheduling](https://arxiv.org/abs/1511.04792)。
- [Rasmussen & Williams (2006), GPML Chapter2](https://gaussianprocess.org/gpml/chapters/RW2.pdf)。
- [Taylor & Kuyatt (1994), NIST TN1297](https://www.nist.gov/pml/nist-technical-note-1297)。
- [Krause et al. (2008), near-optimal GP placement](https://www.jmlr.org/papers/v9/krause08a.html)。
- 本地源码、会话JSON与SHA-256均在audit_summary.json / report_manifest.json列明。

文献核查2026-10-27；数据与图表支持审计、实现和合成行为说明，尚不支持真实坍塌概率、最优布点、跨季节泛化或SOTA性能结论。
