#pragma once
#include "LearnedSampling.h"
#include "InspectionLease.h"
#include "VibrationFrequency.h"
#include "InclinationBandwidth.h"
#include "SensorDrivers.h"
#include "Protocol.h"

// One serial bus owner, independent deadlines/models for each physical device.
// WTVB02: internal SR. SGF: precision/standard/speed measurement modes (Hz
// unknown). Tilt: adaptive polling/filter bandwidth. T/H and leak: fixed polling.
class AdaptiveAcquisition {
 public:
  explicit AdaptiveAcquisition(SensorDrivers& sensors) : sensors_(sensors) {}
  void begin(Protocol::NodeKind kind, uint32_t now);
  bool tick(uint32_t now);
  bool requestInspection(const Protocol::InspectionSetPayload& request,uint32_t now);
  Protocol::InspectionStatusPayload inspectionStatus(uint32_t now) const;

  const Protocol::SensorPayload& latest() const { return latest_; }
  Protocol::SamplingStatusPayload status(uint32_t now) const;
  const char* error(unsigned sensor) const { return errors_[sensor]; }
  bool learningActive(unsigned sensor) const { return sensor<3 && active_[sensor]; }
  Learning::SamplingModel& learningModel(unsigned sensor) { return models_[sensor]; }
 private:
  Learning::InspectionLease inspection_;
  bool inspectionAffects(unsigned sensor,uint32_t now) const { return inspection_.affects(sensor,now); }
  bool inspectionBoostAffects(unsigned sensor,uint32_t now) const {
    return inspection_.affects(sensor,now) && inspection_.isBoost(now);
  }
  float effectiveDemand(unsigned sensor,uint32_t now) const {
    return inspection_.demand(sensor,models_[sensor].demand(),now,models_[sensor].risk());
  }
  SensorDrivers& sensors_;
  Protocol::SensorPayload latest_{};
  Learning::SamplingModel models_[3]; // vibration, distance, tilt only
  bool active_[5]{};
  bool success_[5]{};
  bool fault_[5]{};
  uint32_t next_[5]{};
  uint32_t lastGood_[5]{};
  uint32_t lastObserved_[5]{};
  uint16_t poll_[5] = {500,1000,1000,1000,1000};
  char errors_[5][32]{};
  unsigned cursor_ = 0;
  uint32_t busReadyMs_ = 0;
  uint32_t nextProbeMs_ = 0;
  uint32_t lastRateChangeMs_ = 0;
  uint32_t nextRateAttemptMs_ = 0;
  uint8_t appliedSr_ = 255;
  uint8_t mode_ = 255;
  uint8_t settling_ = 0;
  bool rateVerified_ = false;
  bool bandLimited_ = false;
  float bandLow_ = 0.0f;
  float bandHigh_ = 0.0f;
  Learning::VibrationFrequency frequency_;
  uint32_t nextBandScanMs_ = 0;
  uint32_t bandScanEndMs_ = 0;
  uint32_t rateSettleUntilMs_ = 0;
  bool bandScan_ = false;
  unsigned probeValidSamples_ = 0;
  uint32_t bandScanStartMs_ = 0;
  uint32_t lastNormalRateChangeMs_ = 0;
  uint32_t nextRecoveryProbeMs_ = 0;
  uint32_t lastVibrationScoreMs_ = 0;
  uint8_t modelSr_ = 255; // last measurement setting; never a baseline bank
  bool vibrationStartupDone_ = false;
  uint8_t startupPhase_ = 0;
  bool startupPhaseEntered_ = false;
  uint32_t startupPhaseStartMs_ = 0;
  unsigned startupValidSamples_ = 0;
  uint8_t preScanSr_ = 255;
  float vibrationRequestHz_ = 1000;
  uint8_t sgfMode_ = 255;
  uint8_t sgfSettling_ = 0;
  bool sgfModeVerified_ = false;
  uint32_t nextSgfProbeMs_ = 0;
  uint32_t nextSgfAttemptMs_ = 0;
  uint32_t lastSgfChangeMs_ = 0;
  uint8_t tiltBandwidth_ = 255;
  uint8_t tiltModelBandwidth_ = 255;
  uint8_t tiltSettling_ = 0;
  bool tiltBandwidthVerified_ = false;
  uint32_t nextTiltProbeMs_ = 0;
  uint32_t nextTiltAttemptMs_ = 0;
  uint32_t lastTiltNormalChangeMs_ = 0;
  uint32_t tiltSettleUntilMs_ = 0;
  uint32_t lastTiltScoreMs_ = 0;
  void updateVibrationRate(uint32_t now);
  void selectVibrationContext();
  bool vibrationScoreReady() const;
  bool prepareVibrationBaseline(uint32_t now);
  bool setVibrationRate(uint8_t sr, const char* reason);
  void updateDistanceMode(uint32_t now);
  bool tiltScoreReady() const;
  void selectTiltContext();
  void updateTiltBandwidth(uint32_t now);
};
