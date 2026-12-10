// Component-level counterexample using the actual current firmware headers.
// Synthetic inputs, NOT a hardware measurement or a deployed firmware change.
#include "LearnedSampling.h"
#include "VibrationFrequency.h"
#include <cassert>
#include <cstdio>

int main() {
  const float velocity[3]={0.5f,0.5f,0.5f}, displacement[3]={5,5,5};
  Learning::VibrationFrequency oldFrequency;
  float frequencies[3]={2000,2000,2000};
  for(unsigned n=0;n<3;++n) oldFrequency.observe(frequencies,velocity,displacement,1);
  unsigned missingRun=0,longestMissingRun=0,lowProbeEligible=0;
  for(unsigned n=1;n<=300;++n) {
    for(float& f:frequencies) f=n%10 == 0 ? 1000.0f : 50.0f;
    oldFrequency.observe(frequencies,velocity,displacement,1); // SR=16000 Hz
    if (oldFrequency.missingReadings() == 0) missingRun=0;
    else ++missingRun;
    longestMissingRun=std::max(longestMissingRun,missingRun);
    if (oldFrequency.missingReadings() >= 3 && missingRun >= 30) ++lowProbeEligible;
  }
  const int held=oldFrequency.select(64,8,oldFrequency.low(),oldFrequency.high());
  assert(oldFrequency.hz() == 2000 && lowProbeEligible == 0 && Learning::wtvbHz(held) == 16000);

  const float floors[6]={0.02f,0.02f,0.02f,1,1,1};
  const float normal[6]={0.5f,0.5f,0.5f,5,5,5};
  Learning::SamplingModel model;
  model.configure(6,floors);
  for(unsigned n=0;n<200;++n) model.observe(normal,1.0f);
  float shifted[6]={0.5f,0.5f,0.5f,105,5,5}; // 100 um step in one axis
  for(unsigned n=0;n<3;++n) model.observe(shifted,1.0f);
  Learning::VibrationFrequency band50,band10;
  const float f50[3]={50,50,50},f10[3]={10,10,10};
  for(unsigned n=0;n<3;++n) {
    band50.observe(f50,velocity,displacement,5);
    band10.observe(f10,velocity,displacement,5);
  }
  const auto requested=model.desiredVibrationHz();
  const int candidate50=band50.select(requested,8,band50.low(),band50.high());
  const int candidate10=band10.select(requested,8,band10.low(),band10.high());
  assert(requested > 20000 && Learning::wtvbHz(candidate50) == 4000 && Learning::wtvbHz(candidate10) == 1000);

  Learning::SamplingModel changedFilter;
  changedFilter.configure(6,floors);
  for(unsigned n=0;n<200;++n) changedFilter.observe(normal,1.0f);
  const float zeros[6]{};
  for(unsigned n=0;n<60;++n) changedFilter.observe(zeros,1.0f);
  assert(changedFilter.demand() > 0.3f);
  printf("{\n  \"kind\": \"synthetic_component_audit\",\n"
         "  \"stale_frequency\": {\"seconds\":300,\"retained_hz\":%.1f,\"selected_sampling_hz\":%u,\"longest_missing_run_s\":%u,\"low_probe_eligible_count\":%u},\n"
         "  \"displacement_step_um\":100,\n  \"amplitude_request_hz\":%.1f,\n"
         "  \"candidate_at_50hz\":%u,\n  \"candidate_at_10hz\":%u,\n"
         "  \"filter_shift_example\": {\"score\":%.4f,\"demand\":%.4f,\"request_hz\":%.1f}\n}\n",
         oldFrequency.hz(),Learning::wtvbHz(held),longestMissingRun,lowProbeEligible,
         requested,Learning::wtvbHz(candidate50),Learning::wtvbHz(candidate10),
         changedFilter.risk(),changedFilter.demand(),changedFilter.desiredVibrationHz());
}
