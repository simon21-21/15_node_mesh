// ONE-TIME COMMISSIONING EXAMPLE ONLY.
// HWT901B-485: change Modbus address from factory 0x50 to 0x51.
// Disconnect the WTVB01 and every other RS485 slave while running this sketch.
#include <Arduino.h>
#include "BoardPins.h"
#include "ModbusRtuMaster.h"

HardwareSerial rs485(1);
ModbusRtuMaster mb(rs485, Pins::RS485_RX, Pins::RS485_TX, Pins::RS485_DE_RE);

void setup() {
  Serial.begin(115200);
  mb.begin(9600);
  delay(1000);

  bool ok = true;
  ok &= mb.writeSingleRegister(0x50, 0x0069, 0xB588, 500); // KEY unlock
  ok &= mb.writeSingleRegister(0x50, 0x001A, 0x0051, 500); // IICADDR/Modbus address
  delay(100);
  ok &= mb.writeSingleRegister(0x51, 0x0000, 0x0000, 500); // SAVE_PARAM

  Serial.println(ok ? "HWT901B-485 address changed to 0x51"
                    : mb.lastError());
}

void loop() {}
