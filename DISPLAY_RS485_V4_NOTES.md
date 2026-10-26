# v4 屏幕与 RS485 状态修改

距离节点显示示例：

```text
N1 VIB+DIST
Seq:6 L:OK RS:OK
Route P:240 H:1
Vel: 0 0 0 mm/s
Distance: 3.518 m
RS V:OK D:OK
```

最后一行含义：

- `V`：WTVB01 振动传感器。
- `D`：SGF 距离传感器。
- `T`：HWT901B-485 倾角传感器。
- `OK`：本轮读取成功。
- `TO`：超时或收到的 Modbus 响应少于 5 字节。
- `CRC/ADR/FC/LEN/EXC/ER`：分别表示 CRC、地址、功能码、长度、Modbus 异常或其他错误。
