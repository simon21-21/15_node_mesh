#pragma once
#include "LearnedSampling.h"

namespace Learning {
// BANDWIDTH (0x1F) is a filter setting, never an internal sample/output rate.
constexpr uint16_t HWT_BANDWIDTH_HZ[7] = {256,188,98,42,20,10,5};
constexpr uint8_t HWT_REFERENCE_BANDWIDTH = 4;
inline uint16_t hwtBandwidthHz(uint8_t code) {
  return code < 7 ? HWT_BANDWIDTH_HZ[code] : 0;
}
inline int tiltProfileSlot(uint8_t code) {
  return code == 6 ? 0 : code == 4 ? 1 : code == 2 ? 2 : -1;
}
// Three deliberately bounded filter choices, with Schmitt thresholds.
inline uint8_t selectTiltBandwidth(float demand,uint8_t current) {
  if (demand >= 0.70f) return 2; // 98 Hz: quicker response
  if (demand <= 0.25f) return 6; // 5 Hz: smoothing
  if (current == 6 && demand < 0.40f) return 6;
  if (current == 2 && demand > 0.55f) return 2;
  return HWT_REFERENCE_BANDWIDTH; // 20 Hz
}

// Normal reference/scales live only in AdaptiveAcquisition::models_[2].
// Bandwidth changes never install a second baseline.
} // namespace Learning
