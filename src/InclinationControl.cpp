#include "AdaptiveAcquisition.h"

namespace {
bool reached(uint32_t now,uint32_t deadline) { return static_cast<int32_t>(now-deadline) >= 0; }
}

bool AdaptiveAcquisition::tiltScoreReady() const {
  return models_[2].ready() && (!Config::HWT_ADAPTIVE_BANDWIDTH || tiltBandwidthVerified_);
}

void AdaptiveAcquisition::selectTiltContext() {
  if (!tiltBandwidthVerified_ || tiltModelBandwidth_ == tiltBandwidth_) return;
  models_[2].measurementChanged();
  tiltModelBandwidth_=tiltBandwidth_; // bookkeeping only, no reference replacement
}

void AdaptiveAcquisition::updateTiltBandwidth(uint32_t now) {
  if (!Config::HWT_ADAPTIVE_BANDWIDTH || !models_[2].ready() ||
      !tiltBandwidthVerified_ || !reached(now,nextTiltAttemptMs_)) return;
  const uint8_t requested=Learning::selectTiltBandwidth(effectiveDemand(2,now),tiltBandwidth_);
  if (requested == tiltBandwidth_) return;
  const bool up=Learning::hwtBandwidthHz(requested) > Learning::hwtBandwidthHz(tiltBandwidth_);
  if (now-lastTiltNormalChangeMs_ <
      (up ? Config::HWT_BANDWIDTH_UP_HOLD_MS : Config::HWT_BANDWIDTH_DOWN_HOLD_MS) &&
      !(inspectionBoostAffects(2,now) && up)) return;
  tiltBandwidthVerified_=sensors_.setHwt901B485Bandwidth(
      Config::HWT901B_ADDRESS,requested,Config::MODBUS_TIMEOUT_MS);
  const uint32_t changed=millis();
  nextTiltAttemptMs_=changed+(tiltBandwidthVerified_ ? 1000 : Config::HWT_CONFIG_RETRY_MS);
  Serial.printf("TBAND,reason=demand,baseline=single_startup,request_code=%u,bandwidth_hz=%u,verified=%u\n",
      requested,Learning::hwtBandwidthHz(requested),tiltBandwidthVerified_);
  if (!tiltBandwidthVerified_) {
    tiltBandwidth_=255;nextTiltProbeMs_=nextTiltAttemptMs_;return;
  }
  tiltBandwidth_=requested;selectTiltContext();
  tiltSettling_=2;tiltSettleUntilMs_=changed+Config::HWT_BANDWIDTH_SETTLE_MS;
  lastTiltNormalChangeMs_=changed;
  poll_[2]=Config::ACQUISITION_POLL_MIN_MS[2];next_[2]=changed+poll_[2];
}
