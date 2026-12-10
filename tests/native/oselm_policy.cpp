#include "LearnedSampling.h"
#include "OnlineELM.h" // Legacy predictor regression; production uses the deep TCN.
#include "VibrationFrequency.h"
#include <cassert>
#include <cmath>
#include <iostream>

static void nonlinearLearning() {
  Learning::OnlineELM model;model.reset();
  auto loss=[&]() {
    float loss=0;
    for(unsigned i=0;i<51;++i) {
      float x[1]={-1+2.0f*i/50},h[Learning::OnlineELM::WIDTH],y[1];
      model.project(x,1,h);model.predict(h,1,y);
      const float target=std::sin(1.8f*x[0])+0.2f*x[0]*x[0];
      loss+=(target-y[0])*(target-y[0]);
    }
    return loss/51;
  };
  const float before=loss();
  for(unsigned n=0;n<4000;++n) {
    const float x[1]={-1+2.0f*((n*47)%401)/400};
    const float target[1]={std::sin(1.8f*x[0])+0.2f*x[0]*x[0]};
    float h[Learning::OnlineELM::WIDTH];model.project(x,1,h);
    assert(model.update(h,target,1,0.5f));
  }
  const float after=loss();
  std::cout << "nonlinear mse before=" << before << " after=" << after << "\n";
  assert(after < before*0.1f && after < 0.01f);
  assert(model.updates() == 4000 && model.weightNorm() > 0.01f);
  // Long low-excitation runs keep covariance and forecasts finite.
  const float zero[1]={0};float h[Learning::OnlineELM::WIDTH];model.project(zero,1,h);
  for(unsigned i=0;i<20000;++i) assert(model.update(h,zero,1,1));
  float prediction[1];model.predict(h,1,prediction);assert(std::isfinite(prediction[0]));
}

static void evidenceExpiry() {
  Learning::VibrationFrequency f;
  const float v[3]={0.5f,0.5f,0.5f},d[3]={5,5,5},high[3]={2000,2000,2000};
  for(unsigned i=0;i<3;++i) f.observe(high,v,d,1,i*100);
  for(unsigned s=1;s<=300;++s) {
    const float read[3]={s%10 ? 50.0f : 1000.0f,s%10 ? 50.0f : 1000.0f,s%10 ? 50.0f : 1000.0f};
    f.observe(read,v,d,1,s*1000);
  }
  assert(!f.fresh(300000) && f.expired(300000) && f.hz(300000) == 0);
  Learning::VibrationFrequency narrow;
  for(unsigned i=0;i<3;++i) narrow.observe(high,v,d,1,100+i*100);
  const float low[3]={50,50,50};
  for(unsigned i=0;i<3;++i) narrow.observe(low,v,d,5,1000+i*100);
  assert(narrow.hz(1500) == 2000); // a 1k SR probe cannot disprove 2k
  Learning::VibrationFrequency gaps;
  for(unsigned i=0;i<3;++i) gaps.observe(high,v,d,1,i*4000);
  assert(!gaps.fresh(8000));
  Learning::VibrationFrequency wrap;
  const uint32_t start=UINT32_MAX-1000;
  for(unsigned i=0;i<3;++i) wrap.observe(high,v,d,1,start+i*100);
  assert(wrap.fresh(start+1000) && !wrap.fresh(start+Learning::VibrationFrequency::TTL_MS+201));
}

static void contextsAndBoundedDemand() {
  const float floors[6]={0.02f,0.02f,0.02f,1,1,1};
  const float normal[6]={0.5f,0.5f,0.5f,5,5,5};
  Learning::SamplingModel model;model.configure(6,floors);
  for(unsigned i=0;i<100;++i) model.observe(normal,1);
  const auto baseline=model.context();
  const unsigned samples=model.samples();
  for(unsigned sr=0;sr<10;++sr) {
    model.measurementChanged();
    assert(model.ready() && model.samples() >= samples);
    for(unsigned f=0;f<6;++f) {
      assert(model.reference(f)==baseline.reference[f]);
      assert(model.scale(f)==baseline.scales[f]);
    }
    for(unsigned i=0;i<40;++i) model.observe(normal,1);
  }
  const float spike[6]={0.5f,0.5f,0.5f,105,5,5};
  for(unsigned i=0;i<3;++i) model.observe(spike,1);
  assert(model.risk() > 0.8f && model.desiredVibrationHz(400) <= 800);
  model.fail();assert(model.desiredVibrationHz(400) == 800);
  // Integrated nonlinear model updates and reference drift remain independent.
  const float floor[1]={2};Learning::SamplingModel observed;observed.configure(1,floor);
  for(unsigned i=0;i<500;++i) {
    const float value[1]={100.0f+std::sin(i*0.1f)};observed.observe(value,0.5f);
  }
  assert(observed.predictorUpdates() > 100 && observed.predictorWeightNorm() > 0.00001f);
  const auto snapshot=observed.context();const float weights=observed.predictorWeightNorm();
  observed.restoreContext(snapshot);assert(observed.predictorWeightNorm() == weights);
}

int main() {
  nonlinearLearning();evidenceExpiry();contextsAndBoundedDemand();
  std::cout << "OS-ELM, expiry and context tests passed\n";
}
