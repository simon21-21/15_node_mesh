# LoRa 参数（V10 当前配置）

本版本将所有节点和网关的默认射频参数统一为：

```ini
-DRF_PROFILE_APPROVED=1
-DLORA_FREQ_MHZ=923.0
-DRF_TX_POWER_DBM=13
```

其余 LoRa 参数：

- 带宽：500 kHz
- 扩频因子：SF7
- 编码率：4/5
- Sync Word：0x12
- 前导码：8 symbols
- TCXO：1.8 V

所有节点和网关必须使用完全一致的参数。V10 同时启用协议 V3 的 38 字节压缩传感器载荷，因此旧节点和旧网关必须一起升级。
