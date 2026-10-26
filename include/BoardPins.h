#pragma once
#include <Arduino.h>

// Heltec Vision Master E290 (HT-VME290) pin map.
namespace Pins {
constexpr int LORA_NSS  = 8;
constexpr int LORA_SCK  = 9;
constexpr int LORA_MOSI = 10;
constexpr int LORA_MISO = 11;
constexpr int LORA_RST  = 12;
constexpr int LORA_BUSY = 13;
constexpr int LORA_DIO1 = 14;

constexpr int EINK_MOSI = 1;
constexpr int EINK_SCK  = 2;
constexpr int EINK_CS   = 3;
constexpr int EINK_DC   = 4;
constexpr int EINK_RST  = 5;
constexpr int EINK_BUSY = 6;
constexpr int EINK_POWER = 18;  // "Ve Ctrl" in the official E290 pin-map image.

// Free pins selected for one half-duplex RS485 bus.
constexpr int RS485_DE_RE = 17;
constexpr int RS485_RX    = 47; // ESP32 RX <- transceiver RO
constexpr int RS485_TX    = 48; // ESP32 TX -> transceiver DI
}
