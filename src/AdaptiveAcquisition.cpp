#include "AdaptiveAcquisition.h"
#include <cstdio>
#include <cstring>

namespace {
constexpr uint8_t VALID_MASKS[5] = {1,2,4,24,32};
bool due(uint32_t now, uint32_t deadline) { return static_cast<int32_t>(now-deadline) >= 0; }
}

void AdaptiveAcquisition::begin(Protocol::NodeKind kind, uint32_t now) {
  Serial.printf("LEARNING,version=%s,model=causal_ds_tcn_attention,hidden=%u,warmup_s=%.1f,calibration_samples=%u,baseline=single_startup,vibration_features=7,tilt_control=%s\n",
      Config::ACQUISITION_VERSION,Learning::LongTermPredictor::HIDDEN,
      Learning::WARMUP_SECONDS,Learning::CALIBRATION_SAMPLES,
      Config::HWT_ADAPTIVE_BANDWIDTH ? "adaptive_bandwidth" : "poll_only");
  latest_ = {};
  latest_.nodeKind = static_cast<uint8_t>(kind);
  active_[0] = true; // All nodes: WTVB02
  active_[1] = kind == Protocol::NodeKind::Distance || kind == Protocol::NodeKind::Water;
  active_[2] = kind == Protocol::NodeKind::Inclinometer;
  active_[3] = kind == Protocol::NodeKind::Environment || kind == Protocol::NodeKind::TempHum;
  active_[4] = kind == Protocol::NodeKind::Environment || kind == Protocol::NodeKind::Water;
  const float vibrationFloors[7] = {0.02f,0.02f,0.02f,1,1,1,1};
  const float distanceFloor[1] = {1.0f};
  const float tiltFloors[2] = {0.02f,0.02f};
  models_[0].configure(7, vibrationFloors);
  models_[1].configure(1, distanceFloor);
  models_[2].configure(2, tiltFloors);
  #ifdef NODE_ID
  for(unsigned sensor=0;sensor<3;++sensor) {
    if(active_[sensor]) {
      const bool trained=models_[sensor].initializeTrained(NODE_ID,sensor);
      Serial.printf("MODEL,sensor=%u,source=%s,tag=%lu\n",sensor,
          trained ? "offline_trained" : "untrained_engineering_fallback",
          static_cast<unsigned long>(models_[sensor].modelTag()));
    }
  }
  #endif
  nextTiltProbeMs_=nextTiltAttemptMs_=lastTiltNormalChangeMs_=tiltSettleUntilMs_=now;
  tiltBandwidth_=tiltModelBandwidth_=255;tiltSettling_=0;
  tiltBandwidthVerified_=false;lastTiltScoreMs_=0;
  for (unsigned i = 0; i < 5; ++i) {
    next_[i] = now;
    if (i >= 3) poll_[i] = Config::ACQUISITION_POLL_MIN_MS[i];
    snprintf(errors_[i], sizeof(errors_[i]), "not sampled");
  }
  busReadyMs_ = nextProbeMs_ = nextRateAttemptMs_ = now;
  lastRateChangeMs_ = now;
  nextSgfProbeMs_ = nextSgfAttemptMs_ = lastSgfChangeMs_ = now;
  bandLow_ = Config::WTVB_BAND_LOW_HZ;
  bandHigh_ = Config::WTVB_BAND_HIGH_HZ;
  frequency_.reset();
  bandScan_=false;
  preScanSr_=255;
  nextBandScanMs_=now+Config::WTVB_BAND_SCAN_INTERVAL_MS;
  rateSettleUntilMs_=lastNormalRateChangeMs_=nextRecoveryProbeMs_=now;
  lastVibrationScoreMs_=0;modelSr_=255;
  vibrationStartupDone_=Config::WTVB_LEGACY_FORMAT;
  startupPhase_=0;startupPhaseEntered_=false;startupValidSamples_=0;
  probeValidSamples_=0;
}

bool AdaptiveAcquisition::requestInspection(const Protocol::InspectionSetPayload& request,uint32_t now) {
  if(!inspection_.apply(request.requestId,request.sensorMask,request.demandPercent,request.durationSeconds,now)) return false;
  for(unsigned i=0;i<3;++i) if(active_[i]) {
    const float quiet=1-effectiveDemand(i,now);
    poll_[i]=static_cast<uint16_t>(Config::ACQUISITION_POLL_MIN_MS[i]+
        (Config::ACQUISITION_POLL_MAX_MS[i]-Config::ACQUISITION_POLL_MIN_MS[i])*quiet*quiet);
    // Wake the sole bus owner; no register I/O occurs in the radio task.
    next_[i]=now;
  }
  return true;
}

Protocol::InspectionStatusPayload AdaptiveAcquisition::inspectionStatus(uint32_t now) const {
  Protocol::InspectionStatusPayload out{};out.uptimeMs=now;out.requestId=inspection_.requestId();
  out.remainingSeconds=inspection_.remaining(now);out.sensorMask=inspection_.mask();out.demandPercent=inspection_.percent();
  return out;
}

bool AdaptiveAcquisition::tick(uint32_t now) {
  // Expire individual fields without erasing other devices' fresh samples.
  for (unsigned i = 0; i < 5; ++i) {
    if (active_[i] && success_[i] && now-lastGood_[i] >
        std::max<uint32_t>(3000, 3UL*poll_[i])) {
      latest_.validMask &= ~VALID_MASKS[i];
      fault_[i] = true;
    }
  }
  if (!due(now, busReadyMs_)) return false;
  unsigned selected = 5;
  for (unsigned n = 0; n < 5; ++n) {
    const unsigned i = (cursor_ + n) % 5;
    if (active_[i] && due(now,next_[i])) { selected = i; break; }
  }
  if (selected == 5) return false;
  const unsigned i = selected;
  cursor_ = (i+1)%5;
  float features[Learning::MAX_FEATURES]{};
  bool ok = false;
  if (i == 0) {
    if (!Config::WTVB_LEGACY_FORMAT && due(now,nextProbeMs_)) {
      rateVerified_ = sensors_.readWtvb02Sampling(Config::WTVB02_ADDRESS,
          appliedSr_,mode_,Config::MODBUS_TIMEOUT_MS);
      nextProbeMs_ = millis() + (rateVerified_ ? 30000 : 5000);
      if (rateVerified_) selectVibrationContext();
    }
    VibrationReading v;
    ok = sensors_.readWtvb02(Config::WTVB02_ADDRESS,v,Config::MODBUS_TIMEOUT_MS);
    if (ok) {
      latest_.reserved = v.displacementCentiUm ? Protocol::PAYLOAD_DISPLACEMENT_CENTI_UM : 0;
      memcpy(latest_.accelerationG,v.accelerationG,sizeof(v.accelerationG));
      memcpy(latest_.velocityMmS,v.velocityMmS,sizeof(v.velocityMmS));
      memcpy(latest_.displacementUm,v.displacementUm,sizeof(v.displacementUm));
      memcpy(latest_.frequencyHz,v.frequencyHz,sizeof(v.frequencyHz));
      latest_.sensorTemperatureC = v.temperatureC;
      for (unsigned axis=0;axis<3;++axis) {
        features[axis] = v.velocityMmS[axis];
        features[3+axis] = v.displacementUm[axis];
      }
      if (rateVerified_ && settling_ == 0 && due(millis(),rateSettleUntilMs_)) {
        frequency_.observe(v.frequencyHz,v.velocityMmS,v.displacementUm,appliedSr_,millis());
      }
      const float confirmedFrequency=frequency_.hz(millis());
      // Missing/out-of-band evidence is not a measured zero frequency.
      features[6]=confirmedFrequency > 0 ? confirmedFrequency :
          (models_[0].ready() ? models_[0].reference(6) : 0.0f);
    }
  } else if (i == 1) {
    if (due(now,nextSgfProbeMs_)) {
      sgfModeVerified_ = sensors_.readSgfMode(Config::SGF_ADDRESS,sgfMode_,Config::MODBUS_TIMEOUT_MS);
      nextSgfProbeMs_ = millis() + (sgfModeVerified_ ? 30000 : 5000);
      delay(5);
    }
    float distance = NAN;
    ok = sensors_.readSgfDistance(Config::SGF_ADDRESS,distance,Config::MODBUS_TIMEOUT_MS);
    // Do not impose an unverified 100000 raw-unit limit. The manual example
    // uses um; the user confirmed that the installed sensor uses mm.
    if (ok && std::isfinite(distance) && distance > 0 && distance < 4294967295.0f) {
      latest_.distanceMm = distance;
      features[0] = distance;
    } else ok = false;
  } else if (i == 2) {
    if (Config::HWT_ADAPTIVE_BANDWIDTH && due(now,nextTiltProbeMs_)) {
      tiltBandwidthVerified_=sensors_.readHwt901B485Bandwidth(
          Config::HWT901B_ADDRESS,tiltBandwidth_,Config::MODBUS_TIMEOUT_MS);
      // Start at a reproducible reference; unsupported/external settings must
      // not become an accidental calibration context.
      if (tiltBandwidthVerified_ &&
          ((tiltModelBandwidth_ == 255 && tiltBandwidth_ != Learning::HWT_REFERENCE_BANDWIDTH) ||
           Learning::tiltProfileSlot(tiltBandwidth_) < 0)) {
        tiltBandwidthVerified_=sensors_.setHwt901B485Bandwidth(
            Config::HWT901B_ADDRESS,Learning::HWT_REFERENCE_BANDWIDTH,Config::MODBUS_TIMEOUT_MS);
        tiltBandwidth_=tiltBandwidthVerified_ ? Learning::HWT_REFERENCE_BANDWIDTH : 255;
        tiltSettling_=2;tiltSettleUntilMs_=millis()+Config::HWT_BANDWIDTH_SETTLE_MS;
      }
      nextTiltProbeMs_=millis()+(tiltBandwidthVerified_ ? 30000 : Config::HWT_CONFIG_RETRY_MS);
      if (tiltBandwidthVerified_) selectTiltContext();
      delay(5);
    }
    InclinationReading v;
    ok = sensors_.readHwt901B485(Config::HWT901B_ADDRESS,v,Config::MODBUS_TIMEOUT_MS);
    if (ok) {
      latest_.rollDeg = features[0] = v.rollDeg;
      latest_.pitchDeg = features[1] = v.pitchDeg;
      latest_.yawDeg = v.yawDeg; // telemetry only: heading is not tilt risk
    }
  } else if (i == 3) {
    TemperatureHumidityReading v;
    ok = sensors_.readFst1002001(Config::FST100_2001_ADDRESS,v,Config::MODBUS_TIMEOUT_MS);
    if (ok) {
      latest_.rollDeg = v.temperatureC;
      latest_.pitchDeg = v.humidityPct;
    }
  } else {
    WaterLeakReading v;
    ok = sensors_.readFst1002113A(Config::FST100_2113A_ADDRESS,v,Config::MODBUS_TIMEOUT_MS);
    if (ok && v.rawState <= 1) latest_.yawDeg = static_cast<float>(v.rawState);
    else ok = false;
  }
  const uint32_t completed = millis();
  const float dt = lastObserved_[i] ? (completed-lastObserved_[i])/1000.0f : 1.0f;
  const bool adaptive = i < 3;
  bool scored=false;
  if (adaptive) {
    const bool wasReady = models_[i].ready();
    if (ok && i == 0) {
      const bool settled=settling_ == 0 && due(completed,rateSettleUntilMs_);
      if (settling_ > 0 || !settled) {
        if (settling_ > 0) --settling_;
      } else if (vibrationStartupDone_ && !bandScan_ &&
                 (Config::WTVB_LEGACY_FORMAT || rateVerified_)) {
        const float scoreDt=lastVibrationScoreMs_ ? (completed-lastVibrationScoreMs_)/1000.0f : dt;
        ok=models_[0].observe(features,scoreDt,!inspectionBoostAffects(0,completed));scored=ok;lastVibrationScoreMs_=completed;
      }
      if (ok && settled) {
        if (bandScan_) ++probeValidSamples_;
        if (!vibrationStartupDone_ && startupPhaseEntered_) ++startupValidSamples_;
      }
    } else if (ok && i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH) {
      if (tiltSettling_ > 0 || !due(completed,tiltSettleUntilMs_)) {
        if (tiltSettling_ > 0) --tiltSettling_;
      } else if (tiltBandwidthVerified_) {
        const float scoreDt=lastTiltScoreMs_ ? (completed-lastTiltScoreMs_)/1000.0f : dt;
        ok=models_[2].observe(features,scoreDt,!inspectionBoostAffects(2,completed));scored=ok;lastTiltScoreMs_=completed;
      }
    } else if (ok && i == 1 && sgfSettling_ > 0) --sgfSettling_;
    else if (ok) { ok=models_[i].observe(features,dt,!inspectionBoostAffects(i,completed));scored=ok; }
    if (!ok) models_[i].fail();
    if (!wasReady && models_[i].ready()) {
      const unsigned dimensions = i == 0 ? 7 : i == 1 ? 1 : 2;
      Serial.printf("CALIB,sensor=%u,samples=%u,restarts=%u",i,models_[i].samples(),models_[i].calibrationRestarts());
      for (unsigned f=0;f<dimensions;++f) {
        Serial.printf(",ref%u=%.5f,scale%u=%.5f",f,models_[i].reference(f),f,models_[i].scale(f));
      }
      Serial.printf("\n");
    }
  }
  lastObserved_[i] = completed;
  fault_[i] = !ok;
  if (ok) {
    latest_.validMask |= VALID_MASKS[i];
    lastGood_[i] = completed;
    success_[i] = true;
    snprintf(errors_[i],sizeof(errors_[i]),"OK");
  } else {
    latest_.validMask &= ~VALID_MASKS[i];
    snprintf(errors_[i],sizeof(errors_[i]),"%s",i == 0 ? sensors_.lastVibrationError() : "read/invalid data");
  }
  if (adaptive) {
    const float quiet=1-effectiveDemand(i,completed);
    poll_[i]=static_cast<uint16_t>(Config::ACQUISITION_POLL_MIN_MS[i]+
        (Config::ACQUISITION_POLL_MAX_MS[i]-Config::ACQUISITION_POLL_MIN_MS[i])*quiet*quiet);
  }
  if (i == 0 && (!vibrationStartupDone_ || bandScan_ || settling_ > 0 || !due(completed,rateSettleUntilMs_)))
    poll_[i]=Config::ACQUISITION_POLL_MIN_MS[0];
  if (i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH &&
      (tiltSettling_ > 0 || !due(completed,tiltSettleUntilMs_)))
    poll_[i]=Config::ACQUISITION_POLL_MIN_MS[2];
  next_[i] = completed + poll_[i];
  if (i == 0) {
    if (!ok) {
      frequency_.breakSequence();
    }
    if (ok && settling_ == 0 && due(completed,rateSettleUntilMs_)) updateVibrationRate(completed);
  }
  if (i == 1 && ok && sgfSettling_ == 0) updateDistanceMode(completed);
  if (i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH) {
    if (ok && tiltSettling_ == 0 && due(completed,tiltSettleUntilMs_))
      updateTiltBandwidth(completed);
  }
  // Shared half-duplex bus: serialize I/O, retain independent sensor deadlines.
  busReadyMs_ = millis() + (active_[3] ? Config::ENV_MODBUS_INTER_SENSOR_GAP_MS :
                                                       Config::MODBUS_INTER_SENSOR_GAP_MS);
  latest_.uptimeMs = completed;
  if (adaptive) {
    const unsigned feature = models_[i].dominantFeature();
    Serial.printf("LEARN,sensor=%u,score=%.3f,demand=%.3f,poll_ms=%u,samples=%u,valid=%u,feature=%u,base=%.5f,scale=%.5f,base_z=%.3f,pred_z=%.3f,restarts=%u,scored=%u,context_sr=%u,elm_updates=%lu,elm_weight_norm=%.5f\n",
        i,models_[i].risk(),models_[i].demand(),poll_[i],models_[i].samples(),ok,
        feature,models_[i].reference(feature),models_[i].scale(feature),
        models_[i].baselineZ(),models_[i].predictionZ(),models_[i].calibrationRestarts(),scored,
        i == 0 ? modelSr_ : 255,static_cast<unsigned long>(models_[i].predictorUpdates()),models_[i].predictorWeightNorm());
    if (i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH)
      Serial.printf("TILT,bandwidth_code=%u,bandwidth_hz=%u,context_code=%u,verified=%u,trained=%u,settling=%u\n",
          tiltBandwidth_,Learning::hwtBandwidthHz(tiltBandwidth_),tiltModelBandwidth_,
          tiltBandwidthVerified_,tiltScoreReady(),tiltSettling_ > 0 || !due(millis(),tiltSettleUntilMs_));
  } else {
    Serial.printf("READ,sensor=%u,mode=fixed,poll_ms=%u,valid=%u\n",i,poll_[i],ok);
  }
  return true;
}

Protocol::SamplingStatusPayload AdaptiveAcquisition::status(uint32_t now) const {
  Protocol::SamplingStatusPayload result{};
  result.uptimeMs = now;
  result.vibrationMode = mode_;
  memset(result.appliedSettings,255,sizeof(result.appliedSettings));
  if (rateVerified_) result.appliedSettings[0] = appliedSr_;
  if (sgfModeVerified_) result.appliedSettings[1] = sgfMode_;
  if (Config::HWT_ADAPTIVE_BANDWIDTH && tiltBandwidthVerified_)
    result.appliedSettings[2]=tiltBandwidth_;
  for (unsigned i=0;i<5;++i) {
    auto& state = result.sensors[i];
    if (!active_[i]) continue;
    const float target = i == 0 ? vibrationRequestHz_ : 1000.0f/poll_[i];
    state.requestedMilliHz = static_cast<uint32_t>(target*1000.0f+0.5f);
    state.appliedHz = i == 0 && rateVerified_ ? Learning::wtvbHz(appliedSr_) : 0;
    state.pollMs = poll_[i];
    state.ageMs = success_[i] ? static_cast<uint16_t>(std::min<uint32_t>(65535,now-lastGood_[i])) : 65535;
    const bool adaptive = i < 3;
    state.learnedSamples = adaptive ? models_[i].samples() : 0;
    state.riskPercent = adaptive ? static_cast<uint8_t>(models_[i].risk()*100.0f+0.5f) : 0;
    if (!adaptive) result.appliedSettings[i] = Protocol::SAMPLING_SETTING_FIXED_POLL;
    state.flags = Protocol::SAMPLE_PRESENT |
        (adaptive && models_[i].ready() ? Protocol::SAMPLE_TRAINED : 0) |
        (i == 0 && !Config::WTVB_LEGACY_FORMAT ? Protocol::SAMPLE_INTERNAL : 0) |
        ((i == 0 && rateVerified_) || (i == 1 && sgfModeVerified_) ||
         (i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH && tiltBandwidthVerified_) ? Protocol::SAMPLE_CONFIG_VERIFIED : 0) |
        (fault_[i] ? Protocol::SAMPLE_FAULT : 0) |
        (i == 0 && bandLimited_ ? Protocol::SAMPLE_BAND_LIMITED : 0) |
        ((i == 0 && (!vibrationStartupDone_ || settling_ > 0 || bandScan_ || !due(now,rateSettleUntilMs_))) ||
         (i == 1 && sgfSettling_ > 0) ||
         (i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH &&
          (tiltSettling_ > 0 || !due(now,tiltSettleUntilMs_))) ? Protocol::SAMPLE_SETTLING : 0) |
        (i == 1 ? Protocol::SAMPLE_MEASUREMENT_MODE :
         i == 2 && Config::HWT_ADAPTIVE_BANDWIDTH ? Protocol::SAMPLE_FILTER_BANDWIDTH : 0);
  }
  return result;
}

void AdaptiveAcquisition::updateDistanceMode(uint32_t now) {
  if (!models_[1].ready() || !sgfModeVerified_ || !due(now,nextSgfAttemptMs_)) return;
  // Learned continuous demand is quantized to all three documented SGF modes.
  // Do not label these 5/10/20 Hz: the manual does not specify per-mode rates.
  const uint8_t requested = std::min<unsigned>(2,static_cast<unsigned>(effectiveDemand(1,now)*3));
  if (requested == sgfMode_) return;
  const uint32_t hold = requested > sgfMode_ ? Config::SGF_MODE_HOLD_MS : 2*Config::SGF_MODE_HOLD_MS;
  if (now-lastSgfChangeMs_ < hold && !(inspectionBoostAffects(1,now) && requested>sgfMode_)) return;
  sgfModeVerified_ = sensors_.setSgfMode(Config::SGF_ADDRESS,requested,Config::MODBUS_TIMEOUT_MS);
  // Slow backoff also covers firmware variants that reject high-speed mode.
  nextSgfAttemptMs_ = millis() + 60000;
  if (sgfModeVerified_) {
    sgfMode_ = requested;
    lastSgfChangeMs_ = millis();
    sgfSettling_ = 2;
    nextSgfAttemptMs_ = lastSgfChangeMs_ + Config::SGF_MODE_HOLD_MS;
  } else {
    sgfMode_ = 255;
    nextSgfProbeMs_ = millis()+5000;
  }
}
