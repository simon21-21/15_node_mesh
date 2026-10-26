# V5：按已验证的自动收发 RS485 模块调整

- 默认 `Config::RS485_AUTO_DIRECTION = true`，不再控制 GPIO17。
- 只使用 GPIO47(RX)、GPIO48(TX) 和公共 GND 接自动收发模块。
- Modbus 接收器不再把 UART 中第一批字节直接当作完整响应，而是搜索地址、功能码、字节数及 CRC 均正确的帧。
- 超时改为 500 ms，与已验证的 SGF 单传感器程序一致。
- 普通 MAX485/MAX3485 模块需要把 `RS485_AUTO_DIRECTION` 改为 `false`，并将 DE 与 /RE 短接后连接 GPIO17。
