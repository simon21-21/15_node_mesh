# V9：合并新增节点 10–15

在原有节点 1–9 的基础上，本版本合并了两位协作者的节点类型：

| 节点 ID | PlatformIO 环境 | 传感器 |
|---:|---|---|
| 10–12 | `node_temphum_1/2/3` | WTVB02 + FST100-2001 温湿度 |
| 13–15 | `node_water_1/2/3` | WTVB02 + SGF 距离 + FST100-2113A 水浸 |

当前固件使用协议 V3：传感器线上载荷由 76 字节压缩为 38 字节，并切换到 SF7 / 500 kHz / CR 4/5。协议版本和射频参数均已改变，因此必须将 15 个节点和网关全部重新烧录，旧固件不能与当前网络混用。

## 烧录

```bash
pio run -e node_temphum_1 -t upload
pio run -e node_temphum_2 -t upload
pio run -e node_temphum_3 -t upload
pio run -e node_water_1 -t upload
pio run -e node_water_2 -t upload
pio run -e node_water_3 -t upload
pio run -e gateway -t upload
```

所有 15 个节点的采样周期在 0.5/1/3 秒三档间自适应：显著变化或读取失败时切到 0.5 秒，连续稳定后依次回到 1 秒和 3 秒。上报周期不再跟随采样变化，而是严格保持网页为该节点选择的 0.5/1/3 秒固定周期。无线截止时刻只读取最新完整样本，更快采样产生的中间值不会排队上报。采样任务、无线主循环和 30 秒墨水屏刷新任务相互独立，固定上报周期保存在节点 NVS 中。Dashboard 下发配置后以节点 `ConfigAck` 为准显示是否生效。
