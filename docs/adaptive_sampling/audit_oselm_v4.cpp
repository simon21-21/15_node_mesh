#include "LearnedSampling.h"
#include "VibrationFrequency.h"
#include "VibrationBaselines.h"
#include <cassert>
#include <cstdio>

int main() {
  const float velocity[3]={0.5f,0.5f,0.5f},displacement[3]={5,5,5},high[3]={2000,2000,2000};
  Learning::VibrationFrequency f;
  for(unsigned i=0;i<3;++i) f.observe(high,velocity,displacement,1,i*100);
  for(unsigned s=1;s<=300;++s) {
    const float read[3]={s%10 ? 50.0f : 1000.0f,s%10 ? 50.0f : 1000.0f,s%10 ? 50.0f : 1000.0f};
    f.observe(read,velocity,displacement,1,s*1000);
  }
  assert(f.hz(300000) == 0 && f.expired(300000));
  const float floors[6]={0.02f,0.02f,0.02f,1,1,1};
  const float normal[6]={0.5f,0.5f,0.5f,5,5,5},step[6]={0.5f,0.5f,0.5f,105,5,5},zero[6]{};
  Learning::SamplingModel model;model.configure(6,floors);
  for(unsigned i=0;i<100;++i) model.observe(normal,1);
  Learning::VibrationBaselines bank;bank.reset(floors);bank.captureAnchor(5,model);
  for(unsigned i=0;i<3;++i) model.observe(step,1);
  const float request=model.desiredVibrationHz(400);
  assert(request <= 800);
  for(unsigned i=0;i<100;++i) bank.collect(2,zero,1,false);
  assert(!bank.known(2));
  for(unsigned i=0;i<100;++i) bank.collect(2,zero,1,true);
  assert(!bank.approve(2,3,true) && !bank.approve(5,2,true));
  assert(bank.approve(5,3,true) && bank.load(2,model));
  for(unsigned i=0;i<40;++i) model.observe(zero,1);
  assert(model.risk() < 0.01f && model.reference() == 0);
  printf("{\n  \"version\":\"oselm_v4\",\n  \"kind\":\"synthetic_component_audit\",\n"
         "  \"frequency_after_300s_hz\":%.1f,\n  \"frequency_expired\":true,\n"
         "  \"displacement_step_um\":100,\n  \"requested_hz_at_50hz\":%.2f,\n"
         "  \"post_filter_context_score\":%.5f,\n  \"hidden_units\":%u,\n  \"inverse_matrix_width\":%u\n}\n",
         f.hz(300000),request,model.risk(),Learning::OnlineELM::HIDDEN,Learning::OnlineELM::WIDTH);
}
