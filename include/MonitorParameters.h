#pragma once
#include <cstdint>
namespace Learning {
// Float32 deployment contract: 17 convolution layers, attention and dense heads.
constexpr unsigned MONITOR_INPUTS=15, MONITOR_CHANNELS=16, MONITOR_BLOCKS=4;
constexpr unsigned MONITOR_WINDOW=64, MONITOR_WIDTH=17;
struct MonitorBlock {
  float depth1[16][3],depth1Bias[16],point1[16][16],point1Bias[16];
  float depth2[16][3],depth2Bias[16],point2[16][16],point2Bias[16];
};
struct MonitorParameters {
  uint32_t tag,node,sensor,dimensions;
  float reference[7],scale[7],predictionScale[7];
  float stem[16][15],stemBias[16];
  MonitorBlock blocks[4];
  float attention[16],embedding[16][32],embeddingBias[16];
  float output[7][17];
};
}
