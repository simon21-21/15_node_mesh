# 2026-12-11 普通多点巡检

小车于北京时间 16:54:47 发出第一个导航目标，16:58:01 完成两个点位的巡检。归档保存第 1 点的分割结果。

| 巡检点 | 到达时间（北京时间） | NX 请求 ID | 裂缝像素 | 剥落像素 |
|---|---|---|---:|---:|
| 1 | 16:57:03 | [`049a7965f47b4c12af33b2f4ea7dabdf`](049a7965f47b4c12af33b2f4ea7dabdf/) | 10028 | 0 |

## 点云底图与小车轨迹

- [trajectory_map.png](trajectory_map.png) 将小车轨迹叠加到本轮定位使用的 `scans1.pcd` 底图上。蓝线前往第 1 点，橙线前往第 2 点，菱形标记下发的导航目标。
- [map.yaml](map.yaml) 和 [map.pgm](map.pgm) 为同一张可复用的二维底图。栅格按本轮 `pcd2pgm` 保存的 `map_radius_filter.pcd` 重建，分辨率为 0.05 m，原点和朝向记录在 YAML 中。
- [scans1.pcd](scans1.pcd) 为归档中的三维点云地图，原始文件位于 `/home/jetson/fast-lio/src/FAST_LIO/PCD/scans1.pcd`。两份文件的 SHA-256 均为 `b14b983b47512fb6482221c93ff238a9d6ba997595b1763ebcd1750b9dcb78b9`。

- [trajectory.csv](trajectory.csv) 包含巡检时段内约 1936 个 FAST-LIO 位姿样本。以最后一个雷达样本近似对应定位进程的关闭时刻，据此对齐小车日志并截取巡检时段。列名带 `approx` 的时间和坐标均为近似值。
- [fast_lio_mat_pre.txt](fast_lio_mat_pre.txt) 为同次定位的原始日志，共 2670 行，包含巡检前后样本。第 1 列是雷达相对时间，第 5–7 列是 FAST-LIO 在 `camera_init` 下的估计 XYZ（米）。
- 叠加图使用重定位日志中记录的平面平移 (0.55, -0.01) m 和偏航 11.8° 将轨迹近似换算到 `map`。`trajectory.csv` 中的 Z 仍属于 `camera_init`，因此当前叠加图只使用 XY。
- [inspection.log](inspection.log) 提取了当轮普通巡检、重定位和定位进程关闭的日志。

## 无人机与小车轨迹的归档格式

建议以同一份 `scans1.pcd` 及其 `map` 坐标系为基准，二维展示复用 `map.pgm` 和 `map.yaml`。两台设备各存一份轨迹 CSV，每行记录 `timestamp_utc,frame_id,x_m,y_m,z_m`。接入无人机时，保留其原始轨迹和到共享 `map` 的坐标变换，再导出同坐标系下的轨迹。二维图使用 XY，三维展示可直接使用完整点云和 XYZ。

两台设备的时间戳需要对齐到同一时钟才能用来同步回放。现有小车样本的时间是事后近似对齐的，适合路线对照。当前归档缺少同次无人机轨迹及其坐标变换，叠加图展示了小车轨迹。

## 第 1 点分割结果

请求 ID 目录内保存了原始相机图 `image.jpg`、类别掩码 `mask.png`、分割叠加图 `overlay.jpg` 和 NX 原始 `result.json`。两端文件以请求 ID 匹配，巡检时间采用小车的 ROS 日志。

[overlay_postprocess.png](049a7965f47b4c12af33b2f4ea7dabdf/overlay_postprocess.png) 用 `mask.png` 选取参考截图所示的试块裂缝，只在这些像素上使用 `overlay.jpg`，其余像素取自 `image.jpg`。输出保留原图的 1280 × 720 分辨率。
