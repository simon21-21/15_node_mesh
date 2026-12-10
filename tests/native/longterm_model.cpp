#include "LearnedSampling.h"
#include <cassert>
#include <cmath>
#include <iostream>
int main() {
  Learning::SamplingModel model;const float floor[1]={1},normal[1]={1000};model.configure(1,floor);
  for(unsigned i=0;i<150;++i) model.observe(normal,1);
  Learning::SamplingModel::Checkpoint checkpoint{};assert(model.exportCheckpoint(checkpoint));
  Learning::SamplingModel restored;restored.configure(1,floor);
  assert(restored.importCheckpoint(checkpoint));assert(restored.ready());
  assert(restored.reference()==model.reference() && restored.scale()==model.scale());
  assert(restored.predictorUpdates()==model.predictorUpdates());
  const float anomaly[1]={1100};
  for(unsigned i=0;i<300;++i) { restored.observe(anomaly,1);if(i%20==0) restored.measurementChanged(); }
  assert(restored.reference()==1000 && restored.risk()>.9f);
  const auto beforeGapUpdates=restored.predictorUpdates();
  restored.observe(anomaly,20);
  assert(restored.reference()==1000 && restored.risk()>.9f);
  assert(restored.predictorUpdates()==beforeGapUpdates);
  auto corrupt=checkpoint;corrupt.schema^=1;assert(!restored.importCheckpoint(corrupt));
  corrupt=checkpoint;corrupt.tag^=1;assert(!restored.importCheckpoint(corrupt));
  corrupt=checkpoint;corrupt.scales[0]=NAN;assert(!restored.importCheckpoint(corrupt));
  corrupt=checkpoint;corrupt.predictor.output[0][0]=NAN;assert(!restored.importCheckpoint(corrupt));
  assert(restored.reference()==1000 && restored.ready());
  std::cout << "long-term checkpoint and immutable baseline tests passed\n";
}
