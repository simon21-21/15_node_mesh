#include "AdaptiveAcquisition.h"

namespace {
bool reached(uint32_t now,uint32_t deadline) { return static_cast<int32_t>(now-deadline) >= 0; }
}

bool AdaptiveAcquisition::vibrationScoreReady() const {
  return models_[0].ready() && (Config::WTVB_LEGACY_FORMAT || rateVerified_);
}

void AdaptiveAcquisition::selectVibrationContext() {
  if (!rateVerified_ || appliedSr_ >= 10 || modelSr_ == appliedSr_) return;
  // Only temporal state changes: reference, scale and learning count survive.
  models_[0].measurementChanged();modelSr_=appliedSr_;
}

bool AdaptiveAcquisition::setVibrationRate(uint8_t sr,const char* reason) {
  rateVerified_=sensors_.setWtvb02Sampling(Config::WTVB02_ADDRESS,sr,Config::MODBUS_TIMEOUT_MS);
  const uint32_t changed=millis();
  nextRateAttemptMs_=changed+(rateVerified_ ? 1000 : 5000);
  Serial.printf("VRATE,policy=%s,reason=%s,request_sr=%u,verified=%u,baseline=single_startup\n",
      Config::ACQUISITION_VERSION,reason,sr,rateVerified_);
  if (!rateVerified_) { appliedSr_=255;nextProbeMs_=nextRateAttemptMs_;return false; }
  appliedSr_=sr;selectVibrationContext();lastRateChangeMs_=changed;
  settling_=2;rateSettleUntilMs_=changed+Config::WTVB_RATE_SETTLE_MS;
  frequency_.breakSequence();poll_[0]=Config::ACQUISITION_POLL_MIN_MS[0];next_[0]=changed+poll_[0];
  return true;
}

bool AdaptiveAcquisition::prepareVibrationBaseline(uint32_t now) {
  // Discovery is independent of the learned model. No baseline is accepted
  // from an arbitrarily narrow power-on SR. Nominal bands are not calibration.
  const bool automatic=Config::WTVB_BAND_LOW_HZ == 0;
  const uint8_t discovery[]={9,Config::WTVB_REFERENCE_CODE,2,0};
  const unsigned phases=automatic ? 4 : 1;
  if (startupPhase_ < phases) {
    const uint8_t sr=automatic ? discovery[startupPhase_] : Config::WTVB_REFERENCE_CODE;
    if (appliedSr_ != sr) { setVibrationRate(sr,"startup_discovery");return false; }
    if (!startupPhaseEntered_) {
      startupPhaseEntered_=true;startupPhaseStartMs_=now;startupValidSamples_=0;return false;
    }
    if (now-startupPhaseStartMs_ >= Config::WTVB_BAND_SCAN_DURATION_MS && startupValidSamples_ >= 3) {
      ++startupPhase_;startupPhaseEntered_=false;
    }
    return false;
  }
  const float f=frequency_.hz(now);
  bandLow_=automatic ? (f > 0 ? 0.5f*f : Learning::WTVB_LOW[9-Config::WTVB_FALLBACK_SR]) : Config::WTVB_BAND_LOW_HZ;
  bandHigh_=automatic ? (f > 0 ? 1.5f*f : Learning::WTVB_HIGH[9-Config::WTVB_FALLBACK_SR]) : Config::WTVB_BAND_HIGH_HZ;
  vibrationRequestHz_=(f > 0 ? std::max(64.0f,8.0f*f) : 1000.0f)*1.5f;
  const int sr=frequency_.select(vibrationRequestHz_,Config::WTVB_SAMPLES_PER_CYCLE,bandLow_,bandHigh_,now);
  if (sr < 0) { bandLimited_=true;return false; }
  if (appliedSr_ != sr) { setVibrationRate(static_cast<uint8_t>(sr),"startup_measurement");return false; }
  vibrationStartupDone_=true;nextBandScanMs_=now+Config::WTVB_BAND_SCAN_INTERVAL_MS;
  Serial.printf("VBASE,phase=calibration_begin,sr=%u,freq_hz=%.2f,baseline=single_startup\n",appliedSr_,f);
  return true;
}

void AdaptiveAcquisition::updateVibrationRate(uint32_t now) {
  if (Config::WTVB_LEGACY_FORMAT || !rateVerified_ || !reached(now,nextRateAttemptMs_)) return;
  if (!vibrationStartupDone_) { prepareVibrationBaseline(now);return; }
  // Keep the selected startup measurement configuration throughout calibration.
  if (!models_[0].ready()) return;
  const bool automatic=Config::WTVB_BAND_LOW_HZ == 0;
  const float f=frequency_.hz(now);
  const float base=f > 0 ? std::max(64.0f,f*Config::WTVB_SAMPLES_PER_CYCLE) :
      static_cast<float>(Learning::wtvbHz(Config::WTVB_FALLBACK_SR));
  vibrationRequestHz_=base*(1.0f+effectiveDemand(0,now));
  if (automatic) {
    bandLow_=f > 0 ? frequency_.low(now) : Learning::WTVB_LOW[9-Config::WTVB_FALLBACK_SR];
    bandHigh_=f > 0 ? frequency_.high(now) : Learning::WTVB_HIGH[9-Config::WTVB_FALLBACK_SR];
  }
  const bool finishing=bandScan_ && reached(now,bandScanEndMs_) &&
      (probeValidSamples_ >= 3 || now-bandScanStartMs_ >= Config::WTVB_PROBE_MAX_MS);
  if (bandScan_ && !finishing) return;
  if (finishing) bandScan_=false;
  int requested=frequency_.select(vibrationRequestHz_,Config::WTVB_SAMPLES_PER_CYCLE,bandLow_,bandHigh_,now);
  bandLimited_=requested < 0 || (requested >= 0 && (base > Learning::wtvbHz(requested) ||
      vibrationRequestHz_ > Learning::wtvbHz(requested)*1.5f));
  bool starting=false;
  const char* reason=finishing ? "probe_end" : "track";
  if (!finishing && automatic && reached(now,nextRecoveryProbeMs_)) {
    if (frequency_.expired(now) && appliedSr_ != Config::WTVB_FALLBACK_SR) {
      requested=Config::WTVB_FALLBACK_SR;starting=true;reason="frequency_expired";
    } else if (reached(now,nextBandScanMs_) &&
               Learning::wtvbHz(appliedSr_) < Learning::wtvbHz(Config::WTVB_BAND_SCAN_SR)) {
      nextBandScanMs_=now+Config::WTVB_BAND_SCAN_INTERVAL_MS;
      requested=Config::WTVB_BAND_SCAN_SR;starting=true;reason="high_probe";
    }
  }
  if (requested < 0 || requested == appliedSr_) return;
  const bool up=Learning::wtvbHz(requested) > Learning::wtvbHz(appliedSr_);
  if (!up && !starting && !finishing) {
    if (now-lastNormalRateChangeMs_ < 2*Config::WTVB_RATE_HOLD_MS) return;
    for(int code=appliedSr_+1;code<requested;++code) {
      if (Learning::WTVB_LOW[9-code] <= bandLow_ && Learning::WTVB_HIGH[9-code] >= bandHigh_) {
        requested=code;break;
      }
    }
  }
  const uint8_t previous=appliedSr_;
  if (!setVibrationRate(static_cast<uint8_t>(requested),reason)) return;
  if (starting) {
    preScanSr_=previous;bandScan_=true;probeValidSamples_=0;
    bandScanStartMs_=millis();bandScanEndMs_=millis()+Config::WTVB_BAND_SCAN_DURATION_MS;
    nextRecoveryProbeMs_=millis()+10000;
  } else if (!finishing || appliedSr_ != preScanSr_) lastNormalRateChangeMs_=millis();
}
