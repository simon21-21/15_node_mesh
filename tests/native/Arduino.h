#pragma once
// Minimal host definitions; tests compile the real driver and wire codec.
#include <stdint.h>
#include <stddef.h>
#include <cmath>
class HardwareSerial {};
uint32_t millis();
void delay(uint32_t milliseconds);
