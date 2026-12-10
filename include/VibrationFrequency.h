#pragma once
#include "LearnedSampling.h"

namespace Learning {
class VibrationFrequency {
 public:
  static constexpr uint32_t TTL_MS=20000,MAX_CONFIRM_GAP_MS=3000;
  void reset() { *this=VibrationFrequency(); }
  void observe(const float* frequency,const float* velocity,const float* displacement,
               uint8_t sr,uint32_t now=0) {
    if (sr >= 10) { breakSequence(); return; }
    float highest=0;
    for (unsigned axis=0;axis<3;++axis) {
      const float f=frequency[axis];
      if (std::isfinite(f) && f >= WTVB_LOW[9-sr] && f <= WTVB_HIGH[9-sr] &&
          (velocity[axis] >= 0.04f || displacement[axis] >= 2.0f)) {
        highest=std::max(highest,f);
      }
    }
    if (!(highest > 0)) { breakSequence(); if (missing_ < 255) ++missing_; return; }
    if (!count_ || now-lastCandidateMs_ > MAX_CONFIRM_GAP_MS ||
        std::fabs(highest-candidate_) > candidate_*0.2f) {
      candidate_=highest; count_=1;
    } else {
      candidate_=0.5f*(candidate_+highest);
      if (count_ < 3) ++count_;
    }
    lastCandidateMs_=now;
    if (count_ < 3) return;
    // A narrow reference probe cannot disprove an out-of-band high component.
    if (fresh(now) && candidate_ < hz_ &&
        (hz_ < WTVB_LOW[9-sr] || hz_ > WTVB_HIGH[9-sr])) return;
    hz_=candidate_;lastConfirmedMs_=now;confirmed_=true;missing_=0;
  }
  void breakSequence() { count_=0; candidate_=0; }
  bool fresh(uint32_t now=0) const { return confirmed_ && now-lastConfirmedMs_ < TTL_MS; }
  bool expired(uint32_t now) const { return confirmed_ && !fresh(now); }
  uint32_t ageMs(uint32_t now) const { return confirmed_ ? now-lastConfirmedMs_ : UINT32_MAX; }
  unsigned missingReadings() const { return missing_; }
  float hz(uint32_t now=0) const { return fresh(now) ? hz_ : 0; }
  float low(uint32_t now=0) const { return hz(now)*0.5f; }
  float high(uint32_t now=0) const { return hz(now)*1.5f; }
  int select(float desired,float samplesPerCycle,float low,float high,uint32_t now=0) const {
    const float floor=hz(now)*samplesPerCycle;
    int best=-1, fallback=-1;
    float distance=1e30f;
    for (unsigned i=0;i<10;++i) {
      if (!(low > 0) || WTVB_LOW[i] > low || WTVB_HIGH[i] < high) continue;
      fallback=9-static_cast<int>(i);
      if (WTVB_HZ[i] < floor) continue;
      const float d=std::fabs(std::log(WTVB_HZ[i]/std::max(1.0f,std::max(desired,floor))));
      if (d < distance) { distance=d; best=9-static_cast<int>(i); }
    }
    return best >= 0 ? best : fallback;
  }
 private:
  float hz_=0,candidate_=0;
  unsigned count_=0,missing_=0;
  uint32_t lastCandidateMs_=0,lastConfirmedMs_=0;
  bool confirmed_=false;
};
} // namespace Learning
