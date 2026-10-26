#include "SensorDrivers.h"
#include "AppConfig.h"
#include <cstdio>

bool SensorDrivers::readWtvb01(uint8_t address, VibrationReading& out,
                               uint32_t timeoutMs) {
  return readWtvbRegisters(address, out, timeoutMs, false);
}

bool SensorDrivers::readWtvb02(uint8_t address, VibrationReading& out,
                               uint32_t timeoutMs) {
  if (!Config::WTVB_LEGACY_FORMAT) {
    const uint32_t now = millis();
    if (!wtvb02RangeKnown_ || wtvb02RangeAddress_ != address ||
        now - wtvb02RangeCheckedMs_ >= Config::WTVB_RANGE_REFRESH_MS) {
      uint16_t mode = 0;
      if (!bus_.readHoldingRegisters(address, 0x2B, 1, &mode, timeoutMs)) {
        wtvb02RangeKnown_ = false;
        snprintf(vibrationError_, sizeof(vibrationError_), "DRM: %.40s", bus_.lastError());
        return false;
      }
      // DRM=0 is the documented default, DRM=1: 60000 um / 1 um,
      // DRM=2: 600 um / 0.01 um. Never silently guess an unknown mode.
      if (mode > 2) {
        wtvb02RangeKnown_ = false;
        snprintf(vibrationError_, sizeof(vibrationError_), "invalid DRM=%u", mode);
        return false;
      }
      wtvb02RangeMode_ = mode;
      wtvb02RangeAddress_ = address;
      wtvb02RangeCheckedMs_ = now;
      wtvb02RangeKnown_ = true;
      delay(5);  // > 3.5 characters at 9600 baud before the next request.
    }
  }
  return readWtvbRegisters(address, out, timeoutMs,
                          !Config::WTVB_LEGACY_FORMAT && wtvb02RangeMode_ == 2);
}

bool SensorDrivers::readWtvbRegisters(uint8_t address, VibrationReading& out,
                                     uint32_t timeoutMs, bool displacementCentiUm) {
  // WTVB01/02 normal-mode map: 0x34..0x46.
  // AX/AY/AZ 0x34..36, VX/VY/VZ 0x3A..3C, TEMP 0x40,
  // DX/DY/DZ 0x41..43, HZX/HZY/HZZ 0x44..46.
  uint16_t r[19]{};
  if (!bus_.readHoldingRegisters(address, 0x34, 19, r, timeoutMs)) {
    snprintf(vibrationError_, sizeof(vibrationError_), "%s", bus_.lastError());
    return false;
  }
  out = {};
  out.displacementCentiUm = displacementCentiUm;
  for (int i = 0; i < 3; ++i) {
    out.accelerationG[i] = signedReg(r[i]) / 32768.0f * 16.0f;
    // Velocity/displacement/frequency are nonnegative amplitudes. Keep all
    // 16 bits: 600 mm/s and 60000 um exceed the int16_t raw range.
    out.velocityMmS[i] = r[6 + i] / (Config::WTVB_LEGACY_FORMAT ? 1.0f : 100.0f);
    out.displacementUm[i] = r[13 + i] / (displacementCentiUm ? 100.0f : 1.0f);
    out.frequencyHz[i] = r[16 + i] / (Config::WTVB_LEGACY_FORMAT ? 1.0f : 10.0f);
  }
  out.temperatureC = signedReg(r[12]) / 100.0f;
  snprintf(vibrationError_, sizeof(vibrationError_), "OK");
  return true;
}

bool SensorDrivers::readSgfDistance(uint8_t address, float& distanceMm,
                                    uint32_t timeoutMs) {
  // SGF: function 0x04, input register 0x0000, 2 registers; value is micrometres.
  uint16_t r[2]{};
  if (!bus_.readInputRegisters(address, 0x0000, 2, r, timeoutMs)) return false;
  const uint32_t micrometres = (static_cast<uint32_t>(r[0]) << 16) | r[1];
  // Field calibration used by the current installation: keep the raw 32-bit
  // SGF value in the payload's distanceMm field; E-Ink divides by 1000 to m.
  distanceMm = static_cast<float>(micrometres);
  return true;
}

bool SensorDrivers::readHwt901B485(uint8_t address, InclinationReading& out,
                                   uint32_t timeoutMs) {
  // HWT901B-485 uses WIT Standard Modbus holding registers. Read AX..Yaw at
  // 0x34..0x3F; Roll/Pitch/Yaw are registers 0x3D/0x3E/0x3F (indices 9..11).
  uint16_t r[12]{};
  if (!bus_.readHoldingRegisters(address, 0x34, 12, r, timeoutMs)) return false;
  out.rollDeg = signedReg(r[9]) / 32768.0f * 180.0f;
  out.pitchDeg = signedReg(r[10]) / 32768.0f * 180.0f;
  out.yawDeg = signedReg(r[11]) / 32768.0f * 180.0f;
  return true;
}


bool SensorDrivers::readFst1002001(uint8_t address,
                                    TemperatureHumidityReading& out,
                                    uint32_t timeoutMs) {
  // FST100-2001: Modbus function 0x03, holding registers:
  // 0x0000 temperature (signed two's-complement, /10 C)
  // 0x0001 relative humidity (unsigned, /10 %RH).
  uint16_t r[2]{};
  if (!bus_.readHoldingRegisters(address, 0x0000, 2, r, timeoutMs)) return false;
  out.temperatureC = signedReg(r[0]) / 10.0f;
  out.humidityPct = static_cast<float>(r[1]) / 10.0f;
  return true;
}

bool SensorDrivers::readFst1002113A(uint8_t address, WaterLeakReading& out,
                                     uint32_t timeoutMs) {
  // FST100-2113A: Modbus function 0x03, holding register 0x0000.
  // The supplied manual states the real-time value is 0 or 1 but does not
  // specify which value means dry/wet, so preserve the raw state.
  uint16_t r[1]{};
  if (!bus_.readHoldingRegisters(address, 0x0000, 1, r, timeoutMs)) return false;
  out.rawState = r[0];
  return true;
}
