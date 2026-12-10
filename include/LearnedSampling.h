#pragma once
#include <cmath>
#include <cstdint>
#include <algorithm>
#include <new>
#include "LongTermPredictor.h"
#include "TrainedMonitor.h"

namespace Learning {
constexpr unsigned MAX_FEATURES = 7;
constexpr unsigned CALIBRATION_SAMPLES = 64;
static_assert(CALIBRATION_SAMPLES >= 8 && CALIBRATION_SAMPLES%2 == 0,
              "calibration needs an even window with two useful halves");
constexpr float WARMUP_SECONDS = 5.0f;
constexpr float NOVELTY_DEADBAND_Z = 3.5f;
constexpr float NOVELTY_SCALE_Z = 6.0f;

// Robust unique normal reference + deep causal TCN residual predictor.
// This is a novelty-driven acquisition controller, NOT a danger probability.
// The reference remains fixed until reboot/recalibration; sustained movement
// must not silently become the new safe installation position.
class SamplingModel {
 public:
  struct Context {
    float reference[MAX_FEATURES]{},scales[MAX_FEATURES]{};
    LongTermPredictor predictor;
    uint16_t samples=0;
  };
  void configure(unsigned dimensions, const float* noiseFloors) {
    // Reinitialize in place: a full deep-model temporary could exhaust task stack.
    this->~SamplingModel();new(this) SamplingModel();
    dimensions_ = std::min(dimensions, MAX_FEATURES);
    for (unsigned i=0;i<dimensions_;++i) {
      floors_[i] = std::max(noiseFloors[i],0.000001f);
    }
    predictor_.reset();
  }

  struct Checkpoint {
    uint32_t schema,tag,dimensions;
    uint16_t samples;
    float reference[7],scales[7];
    LongTermPredictor::State predictor;
  };
  bool initializeTrained(unsigned node,unsigned sensor) {
    const auto* p=trainedMonitor(node,sensor);
    if(!p || p->dimensions != dimensions_ || !p->tag) return false;
    for(unsigned i=0;i<dimensions_;++i)
      if(!std::isfinite(p->reference[i]) || !std::isfinite(p->scale[i]) || p->scale[i]<floors_[i] ||
          !std::isfinite(p->predictionScale[i]) || p->predictionScale[i]<.25f) return false;
    predictor_.attach(p);
    std::copy(p->reference,p->reference+7,reference_);
    std::copy(p->scale,p->scale+7,scales_);
    samples_=64;warmupSeconds_=WARMUP_SECONDS;measurementChanged();return true;
  }
  bool exportCheckpoint(Checkpoint& state) const {
    if(!ready()) return false;
    state={};state.schema=LongTermPredictor::SCHEMA;state.tag=predictor_.tag();
    state.dimensions=dimensions_;state.samples=samples_;
    std::copy(reference_,reference_+7,state.reference);std::copy(scales_,scales_+7,state.scales);
    predictor_.exportState(state.predictor);return true;
  }
  bool importCheckpoint(const Checkpoint& state) {
    if(state.schema!=LongTermPredictor::SCHEMA || state.tag!=predictor_.tag() ||
        state.dimensions!=dimensions_ || state.samples<64) return false;
    for(unsigned i=0;i<dimensions_;++i)
      if(!std::isfinite(state.reference[i]) || !std::isfinite(state.scales[i]) || state.scales[i]<floors_[i]) return false;
    if(!predictor_.importState(state.predictor)) return false;
    std::copy(state.reference,state.reference+7,reference_);std::copy(state.scales,state.scales+7,scales_);
    samples_=state.samples;warmupSeconds_=WARMUP_SECONDS;risk_=0;demand_=0.5f;
    measurementChanged();return true;
  }
  bool pretrained() const { return predictor_.pretrained(); }
  uint32_t modelTag() const { return predictor_.tag(); }

  bool observe(const float* values,float dtSeconds,bool allowLearning=true) {
    for (unsigned i=0;i<dimensions_;++i) {
      if (!std::isfinite(values[i])) { fail(); return false; }
    }
    if (!dimensions_) return false;
    // External confirmed disease must never be learned as a normal baseline.
    if (!allowLearning && !ready()) return true;
    dtSeconds = std::max(0.01f,std::min(dtSeconds,30.0f));
    // Detect a real gap before the network's dt feature is capped at 10 s.
    if(dtSeconds>10 && ready()) measurementChanged();
    if (warmupSeconds_ < WARMUP_SECONDS) {
      warmupSeconds_ += dtSeconds;
      if (warmupSeconds_ < WARMUP_SECONDS) return true;
    }
    if (samples_ < CALIBRATION_SAMPLES) {
      for (unsigned i=0;i<dimensions_;++i) {
        calibration_[i][samples_] = values[i];
        previous_[i] = values[i];
      }
      ++samples_;
      if (ready()) finishCalibration();
      risk_ = 0.0f;
      demand_ = 0.5f;
      return true;
    }

    float input[LongTermPredictor::INPUTS]{},hidden[LongTermPredictor::WIDTH]{},residual[MAX_FEATURES]{};
    float normalized[MAX_FEATURES]{},prior[MAX_FEATURES]{},residualTarget[MAX_FEATURES]{};
    for(unsigned i=0;i<dimensions_;++i) {
      normalized[i]=(values[i]-reference_[i])/scales_[i];
      prior[i]=contextFresh_ ? normalized[i] : (previous_[i]-reference_[i])/scales_[i];
      input[i]=bounded(prior[i])*0.25f;
      input[dimensions_+i]=contextFresh_ ? 0 : bounded(trend_[i]*dtSeconds)*0.25f;
    }
    input[2*dimensions_]=std::min(2.0f,dtSeconds/5.0f);
    predictor_.project(input,2*dimensions_+1,hidden);
    const bool usePrediction=!contextFresh_ && predictor_.temporalReady();
    if (usePrediction) predictor_.predict(hidden,dimensions_,residual);
    float novelty = 0.0f, step = 0.0f;
    bool train=allowLearning;
    lastBaselineZ_ = lastPredictionZ_ = 0.0f;
    for (unsigned i=0;i<dimensions_;++i) {
      const float target=normalized[i],previous=prior[i];
      const float prediction=usePrediction ? bounded(previous+residual[i]) : target;
      const float error = target-prediction;
      const float drift = std::fabs(target);
      const float predictionZ=std::fabs(error)/predictor_.predictionScale(i);
      const float evidence = std::max(drift,predictionZ);
      if (evidence > novelty) { novelty=evidence; dominantFeature_=i; }
      lastBaselineZ_ = std::max(lastBaselineZ_,drift);
      lastPredictionZ_ = std::max(lastPredictionZ_,predictionZ);
      const float innovation = target-previous;
      // No 1/dt noise amplification: faster polling alone must not demand
      // faster polling again. Trend still uses actual dt for the predictor.
      step = std::max(step,std::fabs(innovation));

      train=train && drift <= 6.0f && std::fabs(error) <= 6.0f && predictionZ<=3.5f;
      residualTarget[i]=target-previous;
      trend_[i] = bounded(innovation/dtSeconds);
      previous_[i] = values[i];
    }
    if (train && usePrediction) predictor_.update(hidden,residualTarget,dimensions_,dtSeconds);
    contextFresh_=false;
    if (samples_ < 65535) ++samples_;
    const float instantaneous = scoreFromZ(novelty);
    // One-second EWMA reduces single-frame score spikes. A transient can
    // still request faster acquisition independently of the displayed score.
    risk_ += (1.0f-std::exp(-dtSeconds))*(instantaneous-risk_);
    const float targetDemand = std::max(instantaneous,scoreFromZ(step));
    const float tau = targetDemand > demand_ ? 0.25f : 10.0f;
    demand_ += (1.0f-std::exp(-dtSeconds/tau))*(targetDemand-demand_);
    return true;
  }
  // A measurement configuration change resets temporal prediction only.
  // Frozen reference/scales, sample count, output weights and score survive.
  void measurementChanged() {
    contextFresh_=true;predictor_.resetTemporal();
    std::fill(trend_,trend_+MAX_FEATURES,0.0f);
  }
  // Transport faults request fast reads; they are not 100-point anomalies.
  void fail() { demand_ = 1.0f;measurementChanged(); }
  float risk() const { return risk_; }
  float demand() const { return demand_; }
  bool ready() const { return samples_ >= CALIBRATION_SAMPLES; }
  uint16_t samples() const { return samples_; }
  float reference(unsigned i=0) const { return ready() && i<dimensions_ ? reference_[i] : NAN; }
  float scale(unsigned i=0) const { return ready() && i<dimensions_ ? scales_[i] : NAN; }
  float baselineZ() const { return lastBaselineZ_; }
  float predictionZ() const { return lastPredictionZ_; }
  unsigned dominantFeature() const { return dominantFeature_; }
  unsigned calibrationRestarts() const { return calibrationRestarts_; }
  uint16_t intervalMs(uint16_t minimum,uint16_t maximum) const {
    const float quiet = 1.0f-demand_;
    return static_cast<uint16_t>(minimum+(maximum-minimum)*quiet*quiet);
  }
  float desiredVibrationHz(float measurementFloorHz=1000.0f) const {
    return measurementFloorHz*(1.0f+std::max(0.0f,std::min(1.0f,demand_)));
  }
  uint32_t predictorUpdates() const { return predictor_.updates(); }
  float predictorWeightNorm() const { return predictor_.weightNorm(); }
  Context context() const {
    Context out;
    std::copy(reference_,reference_+MAX_FEATURES,out.reference);
    std::copy(scales_,scales_+MAX_FEATURES,out.scales);
    out.predictor=predictor_;out.samples=samples_;
    return out;
  }
  void restoreContext(const Context& context) {
    std::copy(context.reference,context.reference+MAX_FEATURES,reference_);
    std::copy(context.scales,context.scales+MAX_FEATURES,scales_);
    predictor_=context.predictor;samples_=context.samples;
    warmupSeconds_=WARMUP_SECONDS;contextFresh_=true;
    std::fill(trend_,trend_+MAX_FEATURES,0.0f);
  }
 private:
  static float bounded(float value) { return std::max(-8.0f,std::min(8.0f,value)); }
  static float scoreFromZ(float value) {
    const float excess = std::max(0.0f,value-NOVELTY_DEADBAND_Z);
    return excess/(excess+NOVELTY_SCALE_Z);
  }
  static float median(float* values,unsigned count=CALIBRATION_SAMPLES) {
    std::sort(values,values+count);
    return count%2 ? values[count/2] : (values[count/2-1]+values[count/2])*0.5f;
  }
  void finishCalibration() {
    float work[CALIBRATION_SAMPLES];
    constexpr unsigned half=CALIBRATION_SAMPLES/2;
    for (unsigned i=0;i<dimensions_;++i) {
      std::copy(calibration_[i],calibration_[i]+half,work);
      const float first=median(work,half);
      std::copy(calibration_[i]+half,calibration_[i]+CALIBRATION_SAMPLES,work);
      const float second=median(work,half);
      for (unsigned n=1;n<CALIBRATION_SAMPLES;++n) work[n-1]=calibration_[i][n]-calibration_[i][n-1];
      const float increment=median(work,CALIBRATION_SAMPLES-1);
      for (unsigned n=1;n<CALIBRATION_SAMPLES;++n) {
        work[n-1]=std::fabs(calibration_[i][n]-calibration_[i][n-1]-increment);
      }
      const float noise=std::max(floors_[i],median(work,CALIBRATION_SAMPLES-1)/(0.6745f*1.41421356f));
      if (std::fabs(second-first) > NOVELTY_DEADBAND_Z*noise) {
        // A startup step/trend is not stationary installation noise. Retain
        // the recent half-window and collect again; do not broaden the scale.
        for (unsigned f=0;f<dimensions_;++f) {
          std::copy(calibration_[f]+half,calibration_[f]+CALIBRATION_SAMPLES,calibration_[f]);
        }
        samples_=half;
        ++calibrationRestarts_;
        return;
      }
    }
    for (unsigned i=0;i<dimensions_;++i) {
      std::copy(calibration_[i],calibration_[i]+CALIBRATION_SAMPLES,work);
      reference_[i] = median(work);
      for (unsigned n=0;n<CALIBRATION_SAMPLES;++n) work[n]=std::fabs(calibration_[i][n]-reference_[i]);
      scales_[i] = std::max(floors_[i],median(work)/0.6745f);
    }
  }
  unsigned dimensions_=0,dominantFeature_=0,calibrationRestarts_=0;
  uint16_t samples_=0;
  float warmupSeconds_=0.0f,risk_=0.0f,demand_=0.5f;
  float lastBaselineZ_=0.0f,lastPredictionZ_=0.0f;
  float floors_[MAX_FEATURES]{},reference_[MAX_FEATURES]{},scales_[MAX_FEATURES]{};
  float previous_[MAX_FEATURES]{},trend_[MAX_FEATURES]{};
  float calibration_[MAX_FEATURES][CALIBRATION_SAMPLES]{};
  LongTermPredictor predictor_;
  bool contextFresh_=false;
};

constexpr uint16_t WTVB_HZ[10] = {64,128,256,512,1000,2000,4000,8000,16000,32000};
constexpr float WTVB_LOW[10] = {0.1f,1,1,2,4,8,16,32,64,128};
constexpr float WTVB_HIGH[10] = {32,64,128,256,512,1000,2000,4000,8000,16000};

// All ten SR codes are represented. Only candidates covering the required
// vibration band are eligible. Higher SR is not always better for low frequency.
inline int selectWtvbCode(float desiredHz, float bandLowHz, float bandHighHz) {
  if (!(bandLowHz > 0.0f) || !(bandHighHz >= bandLowHz)) return -1;
  int selected = -1;
  float best = 1e30f;
  for (unsigned i = 0; i < 10; ++i) {
    if (WTVB_LOW[i] > bandLowHz || WTVB_HIGH[i] < bandHighHz) continue;
    const float distance = std::fabs(std::log(WTVB_HZ[i] / std::max(1.0f, desiredHz)));
    if (distance < best) { best = distance; selected = 9 - static_cast<int>(i); }
  }
  return selected;
}
inline uint16_t wtvbHz(uint8_t sr) { return sr < 10 ? WTVB_HZ[9-sr] : 0; }
} // namespace Learning
