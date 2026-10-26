# V7 SGF debug changes

- Distance nodes query SGF first, matching the known-good standalone test.
- Adds 40 ms quiet time before querying the second RS485 slave.
- SGF is attempted twice, with an 80 ms retry interval.
- USB serial prints complete Modbus TX/RX frames.
- Debug sampling interval is 3 s and E-Ink refresh interval is 5 s.
- LoRa remains 923.0 MHz / 13 dBm.

After debugging, restore EINK_REFRESH_INTERVAL_MS to 30000 or more.
