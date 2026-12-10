#pragma once
#include <cstdint>
#include <algorithm>

// Volatile, bounded request: never changes calibration, model demand or NVS.
namespace Learning {
class InspectionLease {
 public:
  static constexpr uint16_t MAX_SECONDS=120;
  static bool valid(uint8_t mask,uint8_t demand,uint16_t seconds) {
    return mask && !(mask & ~7u) && demand>=1 && demand<=100 && seconds<=MAX_SECONDS;
  }
  bool apply(uint16_t id,uint8_t mask,uint8_t demand,uint16_t seconds,uint32_t now) {
    if(!valid(mask,demand,seconds)) return false;
    // Radio retries must not restart a lease. Same id with altered content is invalid.
    if(seen_ && id==id_) return mask==mask_ && demand==demand_ && seconds==seconds_;
    for(unsigned n=0;n<historySize_;++n) if(history_[n]==id) return false;
    history_[historyCursor_]=id;historyCursor_=(historyCursor_+1)%8;if(historySize_<8) ++historySize_;
    seen_=true;id_=id;mask_=mask;demand_=demand;seconds_=seconds;
    until_=now+static_cast<uint32_t>(seconds)*1000;
    return true;
  }
  uint16_t remaining(uint32_t now) const {
    if(!seen_ || !seconds_ || static_cast<int32_t>(until_-now)<=0) return 0;
    return static_cast<uint16_t>((until_-now+999)/1000);
  }
  bool affects(unsigned sensor,uint32_t now) const {
    return sensor<3 && (mask_ & (1u<<sensor)) && remaining(now);
  }
  float demand(unsigned sensor,float local,uint32_t now) const {
    return affects(sensor,now) ? std::max(local,demand_/100.0f) : local;
  }
  uint16_t requestId() const { return id_; }
  uint8_t mask() const { return mask_; }
  uint8_t percent() const { return demand_; }
 private:
  uint16_t history_[8]{};
  unsigned historySize_=0,historyCursor_=0;
  bool seen_=false;
  uint16_t id_=0,seconds_=0;
  uint8_t mask_=0,demand_=0;
  uint32_t until_=0;
};
}
