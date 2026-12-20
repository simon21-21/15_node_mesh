#pragma once
#include <cstdint>
#include <algorithm>

// Volatile, bounded bidirectional visual-inspection lease:
//   - Boost mode (mask bit 7 == 0): visual defect confirmed -> lower bound max(local, demand)
//   - Relax mode (mask bit 7 == 1): visual clear confirmed  -> bounded cap min(local, demand),
//     automatically bypassed if acute local anomaly risk >= RELAX_SAFETY_OVERRIDE_RISK.
// Never changes calibration, normal reference baseline, or NVS.
namespace Learning {
class InspectionLease {
 public:
  static constexpr uint16_t MAX_SECONDS = 120;
  static constexpr uint8_t SENSOR_BITS = 0x07;
  static constexpr uint8_t MODE_RELAX = 0x80;
  static constexpr float RELAX_SAFETY_OVERRIDE_RISK = 0.85f;

  static bool valid(uint8_t mask, uint8_t demand, uint16_t seconds) {
    const uint8_t sensors = mask & SENSOR_BITS;
    return sensors != 0 && !(mask & static_cast<uint8_t>(~(SENSOR_BITS | MODE_RELAX))) &&
           demand >= 1 && demand <= 100 && seconds <= MAX_SECONDS;
  }
  bool apply(uint16_t id, uint8_t mask, uint8_t demand, uint16_t seconds, uint32_t now) {
    if (!valid(mask, demand, seconds)) return false;
    // Radio retries must not restart a lease. Same id with altered content is invalid.
    if (seen_ && id == id_) return mask == mask_ && demand == demand_ && seconds == seconds_;
    for (unsigned n = 0; n < historySize_; ++n) if (history_[n] == id) return false;
    history_[historyCursor_] = id;
    historyCursor_ = (historyCursor_ + 1) % 8;
    if (historySize_ < 8) ++historySize_;
    seen_ = true;
    id_ = id;
    mask_ = mask;
    demand_ = demand;
    seconds_ = seconds;
    until_ = now + static_cast<uint32_t>(seconds) * 1000;
    return true;
  }
  uint16_t remaining(uint32_t now) const {
    if (!seen_ || !seconds_ || static_cast<int32_t>(until_ - now) <= 0) return 0;
    return static_cast<uint16_t>((until_ - now + 999) / 1000);
  }
  bool isRelax(uint32_t now) const {
    return remaining(now) > 0 && (mask_ & MODE_RELAX) != 0;
  }
  bool isBoost(uint32_t now) const {
    return remaining(now) > 0 && (mask_ & MODE_RELAX) == 0;
  }
  bool affects(unsigned sensor, uint32_t now) const {
    return sensor < 3 && (mask_ & (1u << sensor)) && remaining(now);
  }
  float demand(unsigned sensor, float local, uint32_t now, float localRisk = 0.0f) const {
    if (!affects(sensor, now)) return local;
    const float target = demand_ / 100.0f;
    if (mask_ & MODE_RELAX) {
      // Safety gate: acute severe local anomaly always overrides visual relaxation.
      if (localRisk >= RELAX_SAFETY_OVERRIDE_RISK) return local;
      return std::min(local, target);
    }
    return std::max(local, target);
  }
  uint16_t requestId() const { return id_; }
  uint8_t mask() const { return mask_; }
  uint8_t percent() const { return demand_; }
 private:
  uint16_t history_[8]{};
  unsigned historySize_ = 0, historyCursor_ = 0;
  bool seen_ = false;
  uint16_t id_ = 0, seconds_ = 0;
  uint8_t mask_ = 0, demand_ = 0;
  uint32_t until_ = 0;
};
}
