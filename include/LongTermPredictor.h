#pragma once
#include "MonitorParameters.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
namespace Learning {
// Causal depthwise-separable residual TCN + masked temporal attention.
// All encoder weights are trained offline; only the 17-wide head uses online RLS.
class LongTermPredictor {
 public:
  static constexpr unsigned HIDDEN=16,WIDTH=17,INPUTS=15,OUTPUTS=7;
  static constexpr unsigned WINDOW=64,CHANNELS=16,MIN_HISTORY=8;
  static constexpr uint32_t SCHEMA=0x4D543201;
  struct State {
    float output[OUTPUTS][WIDTH];
    float covarianceLower[WIDTH*(WIDTH+1)/2];
    uint32_t updates;
  };
  void reset() {
    parameters_=nullptr;updates_=0;resetTemporal();
    for(auto& row:weights_) std::fill(row,row+WIDTH,0);
    for(unsigned i=0;i<WIDTH;++i) { std::fill(inverse_[i],inverse_[i]+WIDTH,0);inverse_[i][i]=10; }
  }
  void attach(const MonitorParameters* parameters) {
    reset();parameters_=parameters;
    if(parameters_) for(unsigned o=0;o<OUTPUTS;++o)
      std::copy(parameters_->output[o],parameters_->output[o]+WIDTH,weights_[o]);
  }
  uint32_t tag() const { return parameters_ ? parameters_->tag : 0; }
  bool pretrained() const { return parameters_ != nullptr; }
  float predictionScale(unsigned i) const { return parameters_ && i<7 ? std::max(.25f,parameters_->predictionScale[i]) : 1; }
  unsigned temporalSamples() const { return count_; }
  bool temporalReady() const { return !parameters_ || count_>=MIN_HISTORY; }
  void resetTemporal() { count_=0;for(auto& row:window_) for(float& x:row) x=0; }
  void project(const float* input,unsigned inputs,float* h) {
    const unsigned d=std::min(7u,inputs>1 ? (inputs-1)/2 : 1u);
    const float dt=inputs>1 ? std::max(.01f,input[2*d]*5) : 1;
    if(dt>10) resetTemporal();
    for(unsigned t=1;t<WINDOW;++t) std::copy(window_[t],window_[t]+15,window_[t-1]);
    std::fill(window_[WINDOW-1],window_[WINDOW-1]+15,0);
    for(unsigned i=0;i<d;++i) {
      window_[WINDOW-1][i]=std::max(-1.f,std::min(1.f,input[i]*.5f));
      window_[WINDOW-1][7+i]=std::max(-1.f,std::min(1.f,input[d+i]*.5f));
    }
    window_[WINDOW-1][14]=std::min(2.f,dt/5);count_=std::min(WINDOW,count_+1);
    std::fill(h,h+WIDTH,0);h[0]=1;
    if(!parameters_) {
      // Explicit linear engineering fallback, never described as trained DL.
      for(unsigned i=0;i<15;++i) h[i+1]=window_[WINDOW-1][i];
      return;
    }
    // Shared scratch: acquisition invokes models sequentially on the main task.
    // Do not call this encoder concurrently from interrupts.
    static float a[WINDOW][CHANNELS],b[WINDOW][CHANNELS],c[WINDOW][CHANNELS];
    for(unsigned t=0;t<WINDOW;++t) for(unsigned o=0;o<CHANNELS;++o) {
      float v=parameters_->stemBias[o];
      for(unsigned i=0;i<15;++i) v+=parameters_->stem[o][i]*window_[t][i];
      a[t][o]=std::max(0.f,v);
    }
    for(unsigned block=0;block<4;++block) {
      const auto& p=parameters_->blocks[block];const unsigned dilation=1u<<block;
      depthwise(a,b,p.depth1,p.depth1Bias,dilation);
      pointwise(b,c,p.point1,p.point1Bias,true);
      depthwise(c,b,p.depth2,p.depth2Bias,dilation);
      pointwise(b,c,p.point2,p.point2Bias,false);
      for(unsigned t=0;t<WINDOW;++t) for(unsigned j=0;j<CHANNELS;++j)
        a[t][j]=std::max(0.f,a[t][j]+.5f*c[t][j]);
    }
    float logits[WINDOW]{},maximum=-1e30f,total=0,pool[16]{};
    const unsigned first=WINDOW-count_;
    for(unsigned t=first;t<WINDOW;++t) {
      float v=0;for(unsigned j=0;j<16;++j) v+=parameters_->attention[j]*a[t][j];
      logits[t]=std::max(-20.f,std::min(20.f,v*.25f));maximum=std::max(maximum,logits[t]);
    }
    for(unsigned t=first;t<WINDOW;++t) { logits[t]=std::exp(logits[t]-maximum);total+=logits[t]; }
    for(unsigned t=first;t<WINDOW;++t) for(unsigned j=0;j<16;++j) pool[j]+=logits[t]/total*a[t][j];
    for(unsigned o=0;o<16;++o) {
      float v=parameters_->embeddingBias[o];
      for(unsigned j=0;j<16;++j) v+=parameters_->embedding[o][j]*pool[j]+parameters_->embedding[o][16+j]*a[WINDOW-1][j];
      h[o+1]=std::tanh(v);
    }
  }
  void predict(const float* h,unsigned outputs,float* residual) const {
    for(unsigned o=0;o<std::min(outputs,OUTPUTS);++o) {
      float y=0;for(unsigned i=0;i<WIDTH;++i) y+=weights_[o][i]*h[i];
      residual[o]=std::isfinite(y) ? std::max(-8.f,std::min(8.f,y)) : 0;
    }
  }
  bool update(const float* h,const float* target,unsigned outputs,float dt) {
    float ph[WIDTH]{},prediction[OUTPUTS]{};
    const float lambda=std::pow(.5f,std::max(.01f,std::min(30.f,dt))/21600);
    const float anchoring=1-std::exp(-std::max(.01f,std::min(30.f,dt))/86400);
    float denominator=lambda;
    for(unsigned i=0;i<WIDTH;++i) {
      if(!std::isfinite(h[i])) return false;
      for(unsigned j=0;j<WIDTH;++j) ph[i]+=inverse_[i][j]*h[j];
      denominator+=h[i]*ph[i];
    }
    if(!(denominator>1e-6f) || !std::isfinite(denominator)) return false;
    predict(h,outputs,prediction);
    for(unsigned o=0;o<std::min(outputs,OUTPUTS);++o) {
      if(!std::isfinite(target[o])) return false;
      const float error=std::max(-8.f,std::min(8.f,target[o]-prediction[o]));
      for(unsigned i=0;i<WIDTH;++i) {
        const float anchor=parameters_ ? parameters_->output[o][i] : 0;
        weights_[o][i]=std::max(-8.f,std::min(8.f,weights_[o][i]+ph[i]/denominator*error+anchoring*(anchor-weights_[o][i])));
      }
    }
    float largest=0;
    for(unsigned i=0;i<WIDTH;++i) {
      for(unsigned j=i;j<WIDTH;++j) {
        const float p=(inverse_[i][j]-ph[i]*ph[j]/denominator)/lambda;
        if(!std::isfinite(p)) return false;
        inverse_[i][j]=inverse_[j][i]=p;
      }
      inverse_[i][i]=std::max(inverse_[i][i],1e-6f);largest=std::max(largest,inverse_[i][i]);
    }
    if(largest>1000) for(auto& row:inverse_) for(float& p:row) p*=1000/largest;
    ++updates_;return true;
  }
  void exportState(State& state) const {
    for(unsigned o=0;o<OUTPUTS;++o) std::copy(weights_[o],weights_[o]+WIDTH,state.output[o]);
    unsigned n=0;for(unsigned i=0;i<WIDTH;++i) for(unsigned j=0;j<=i;++j) state.covarianceLower[n++]=inverse_[i][j];
    state.updates=updates_;
  }
  bool importState(const State& state) {
    for(const auto& row:state.output) for(float x:row) if(!std::isfinite(x) || std::fabs(x)>8.0001f) return false;
    unsigned n=0;for(unsigned i=0;i<WIDTH;++i) for(unsigned j=0;j<=i;++j) {
      const float x=state.covarianceLower[n++];
      if(!std::isfinite(x) || (i==j && !(x>0 && x<=1000.001f))) return false;
    }
    for(unsigned o=0;o<OUTPUTS;++o) std::copy(state.output[o],state.output[o]+WIDTH,weights_[o]);
    n=0;for(unsigned i=0;i<WIDTH;++i) for(unsigned j=0;j<=i;++j) inverse_[i][j]=inverse_[j][i]=state.covarianceLower[n++];
    updates_=state.updates;resetTemporal();return true;
  }
  uint32_t updates() const { return updates_; }
  float weightNorm() const { float s=0;for(const auto& row:weights_) for(float x:row) s+=x*x;return std::sqrt(s); }
 private:
  static void depthwise(const float in[64][16],float out[64][16],const float weights[16][3],const float* bias,unsigned dilation) {
    for(unsigned t=0;t<64;++t) for(unsigned j=0;j<16;++j) {
      float v=bias[j];
      // PyTorch cross-correlation kernel order: oldest tap first.
      for(unsigned k=0;k<3;++k) { const int index=static_cast<int>(t)-static_cast<int>((2-k)*dilation);if(index>=0) v+=weights[j][k]*in[index][j]; }
      out[t][j]=v;
    }
  }
  static void pointwise(const float in[64][16],float out[64][16],const float weights[16][16],const float* bias,bool relu) {
    for(unsigned t=0;t<64;++t) for(unsigned o=0;o<16;++o) {
      float v=bias[o];for(unsigned i=0;i<16;++i) v+=weights[o][i]*in[t][i];
      out[t][o]=relu ? std::max(0.f,v) : v;
    }
  }
  const MonitorParameters* parameters_=nullptr;
  float weights_[7][17]{},inverse_[17][17]{},window_[64][15]{};
  uint32_t updates_=0;unsigned count_=0;
};
}
