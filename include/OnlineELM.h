#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace Learning {
// Regularized OS-ELM residual predictor: fixed random nonlinear projection,
// recursively learned output weights. The persistence skip is outside the net.
// A shared inverse correlation matrix permits genuinely coupled multi-output
// prediction. No heap, offline labels, inference SDK, or server is required.
class OnlineELM {
 public:
  static constexpr unsigned HIDDEN=12, WIDTH=HIDDEN+1, INPUTS=15, OUTPUTS=7;
  void reset() {
    *this=OnlineELM();
    for(unsigned i=0;i<WIDTH;++i) inverse_[i][i]=10.0f;
  }
  void project(const float* input,unsigned inputs,float* h) const {
    h[0]=1.0f;
    inputs=std::min(inputs,static_cast<unsigned>(INPUTS));
    const float gain=1.0f/std::sqrt(static_cast<float>(std::max(1u,inputs)));
    for(unsigned j=0;j<HIDDEN;++j) {
      float sum=coefficient(j,INPUTS)*0.25f;
      for(unsigned i=0;i<inputs;++i) sum+=gain*coefficient(j,i)*input[i];
      h[j+1]=std::tanh(sum);
    }
  }
  void predict(const float* h,unsigned outputs,float* residual) const {
    for(unsigned o=0;o<std::min(outputs,static_cast<unsigned>(OUTPUTS));++o) {
      float sum=0;
      for(unsigned j=0;j<WIDTH;++j) sum+=weights_[o][j]*h[j];
      residual[o]=std::isfinite(sum) ? std::max(-8.0f,std::min(8.0f,sum)) : 0;
    }
  }
  bool update(const float* h,const float* target,unsigned outputs,float dt) {
    outputs=std::min(outputs,static_cast<unsigned>(OUTPUTS));
    const float forgetting=std::pow(0.995f,std::max(0.01f,std::min(30.0f,dt)));
    float ph[WIDTH]{},prediction[OUTPUTS]{};
    float denominator=forgetting;
    for(unsigned i=0;i<WIDTH;++i) {
      if (!std::isfinite(h[i])) return false;
      for(unsigned j=0;j<WIDTH;++j) ph[i]+=inverse_[i][j]*h[j];
      denominator+=h[i]*ph[i];
    }
    if (!(denominator > 0.000001f) || !std::isfinite(denominator)) {
      reset(); return false;
    }
    predict(h,outputs,prediction);
    for(unsigned o=0;o<outputs;++o) {
      if (!std::isfinite(target[o])) return false;
      const float error=std::max(-8.0f,std::min(8.0f,target[o]-prediction[o]));
      for(unsigned i=0;i<WIDTH;++i) {
        weights_[o][i]=std::max(-8.0f,std::min(8.0f,
            weights_[o][i]+ph[i]/denominator*error));
      }
    }
    float largest=0;
    for(unsigned i=0;i<WIDTH;++i) {
      for(unsigned j=i;j<WIDTH;++j) {
        const float next=(inverse_[i][j]-ph[i]*ph[j]/denominator)/forgetting;
        if (!std::isfinite(next)) { reset(); return false; }
        inverse_[i][j]=inverse_[j][i]=next;
      }
      inverse_[i][i]=std::max(inverse_[i][i],0.000001f);
      largest=std::max(largest,inverse_[i][i]);
    }
    // Uniform scaling preserves PSD, avoiding unbounded covariance growth
    // under long stationary/low-excitation input without learning the baseline.
    if (largest > 1000) {
      for(auto& row:inverse_) for(float& p:row) p*=1000.0f/largest;
    }
    ++updates_;
    return true;
  }
  uint32_t updates() const { return updates_; }
  float weightNorm() const {
    float sum=0;
    for(const auto& row:weights_) for(float w:row) sum+=w*w;
    return std::sqrt(sum);
  }
 private:
  static uint32_t mix(uint32_t x) {
    x^=x>>16; x*=0x7feb352dUL; x^=x>>15; x*=0x846ca68bUL; return x^(x>>16);
  }
  static float coefficient(unsigned hidden,unsigned input) {
    return static_cast<float>(mix(0x51E17u+(hidden+1)*131u+(input+1)*977u)&65535u)/32767.5f-1.0f;
  }
  float inverse_[WIDTH][WIDTH]{};
  float weights_[OUTPUTS][WIDTH]{};
  uint32_t updates_=0;
};
} // namespace Learning
