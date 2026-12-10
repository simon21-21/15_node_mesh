#pragma once
#include <Arduino.h>
#include "ModbusRtuMaster.h"

struct VibrationReading {
  float accelerationG[3]{};
  float velocityMmS[3]{};
  float displacementUm[3]{};
  float frequencyHz[3]{};
  float temperatureC = NAN;
  bool displacementCentiUm = false;
};

struct InclinationReading {
  float rollDeg = NAN;
  float pitchDeg = NAN;
  float yawDeg = NAN;
};

struct TemperatureHumidityReading {
  float temperatureC = NAN;
  float humidityPct = NAN;
};

struct WaterLeakReading {
  uint16_t rawState = 0;  // manual defines the real-time value only as 0 or 1
};

class SensorDrivers {
 public:
  explicit SensorDrivers(ModbusRtuMaster& bus) : bus_(bus) {}
  bool readWtvb01(uint8_t address, VibrationReading& out, uint32_t timeoutMs);
  bool readWtvb02(uint8_t address, VibrationReading& out, uint32_t timeoutMs);
  bool readWtvb02Sampling(uint8_t address, uint8_t& sr, uint8_t& mode,
                          uint32_t timeoutMs);
  bool setWtvb02Sampling(uint8_t address, uint8_t sr, uint32_t timeoutMs);
  const char* lastVibrationError() const { return vibrationError_; }
  bool readSgfDistance(uint8_t address, float& distanceMm, uint32_t timeoutMs);
  bool readSgfMode(uint8_t address, uint8_t& mode, uint32_t timeoutMs);
  bool setSgfMode(uint8_t address, uint8_t mode, uint32_t timeoutMs);
  bool readHwt901B485(uint8_t address, InclinationReading& out,
                      uint32_t timeoutMs);
  bool readHwt901B485Bandwidth(uint8_t address,uint8_t& code,uint32_t timeoutMs);
  bool setHwt901B485Bandwidth(uint8_t address,uint8_t code,uint32_t timeoutMs);
  bool readFst1002001(uint8_t address, TemperatureHumidityReading& out,
                      uint32_t timeoutMs);
  bool readFst1002113A(uint8_t address, WaterLeakReading& out,
                       uint32_t timeoutMs);
 private:
  ModbusRtuMaster& bus_;
  char vibrationError_[48] = "not sampled";
  bool wtvb02RangeKnown_ = false;
  uint8_t wtvb02RangeAddress_ = 0;
  uint16_t wtvb02RangeMode_ = 0;
  uint32_t wtvb02RangeCheckedMs_ = 0;
  bool readWtvbRegisters(uint8_t address, VibrationReading& out,
                        uint32_t timeoutMs, bool displacementCentiUm);
  static int16_t signedReg(uint16_t value) { return static_cast<int16_t>(value); }
};
