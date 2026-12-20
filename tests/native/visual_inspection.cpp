#define main existing_units_main
#include "sensor_units.cpp"
#undef main
#include "InspectionLease.h"

static void leaseTests() {
  Learning::InspectionLease lease;
  assert(!lease.apply(1,8,100,60,0));assert(!lease.apply(1,7,101,60,0));assert(!lease.apply(1,7,100,121,0));
  assert(lease.apply(1,7,100,60,0));assert(lease.remaining(0)==60);
  assert(lease.apply(1,7,100,60,20000));assert(lease.remaining(20000)==40);
  assert(!lease.apply(1,1,100,60,20000));
  assert(lease.apply(2,7,100,0,20000));assert(lease.remaining(20000)==0);
  assert(!lease.apply(1,7,100,60,21000)); // old request cannot undo cancellation
  assert(lease.apply(3,7,100,60,0xfffffff0));assert(lease.remaining(0xfffffff0)==60);
  assert(lease.remaining(static_cast<uint32_t>(0xfffffff0u+60000))==0);
  // Bidirectional relax mode (bit 7 = 0x80): lowers demand when local risk < 0.85,
  // but automatically yields to local demand when acute local risk >= 0.85.
  assert(!lease.apply(4,0x80,30,60,100)); // sensor bits cannot be zero
  assert(lease.apply(5,static_cast<uint8_t>(0x80 | 7),30,60,100));
  assert(lease.isRelax(100) && !lease.isBoost(100));
  assert(std::fabs(lease.demand(0,0.70f,100,0.40f)-0.30f)<1e-5f);
  assert(std::fabs(lease.demand(0,0.20f,100,0.10f)-0.20f)<1e-5f);
  assert(std::fabs(lease.demand(0,0.92f,100,0.90f)-0.92f)<1e-5f); // acute safety override
  static_assert(sizeof(Protocol::InspectionSetPayload)==7,"wire");
  static_assert(sizeof(Protocol::InspectionStatusPayload)==10,"wire");
}
static void protectedModelTests() {
  Learning::SamplingModel model;float floor[]={1},normal[]={1000};model.configure(1,floor);
  for(unsigned i=0;i<100;++i) model.observe(normal,1,false);
  assert(model.samples()==0 && !model.ready());
  for(unsigned i=0;i<150;++i) model.observe(normal,1);
  const float reference=model.reference(),scale=model.scale();const auto updates=model.predictorUpdates();
  for(unsigned i=0;i<100;++i) model.observe(normal,1,false);
  assert(model.predictorUpdates()==updates && model.reference()==reference && model.scale()==scale);
}
static void acquisitionTests(bool tilt) {
  simulateEnvironment=false;simulateDistance=!tilt;simulateInclination=tilt;
  simulatedVibrationAnomaly=simulatedTiltAnomaly=simulatedDistanceAnomaly=false;
  simulatedRate=4;simulatedSgfMode=1;simulatedTiltBandwidth=6;clockMs=0;
  HardwareSerial serial;ModbusRtuMaster bus(serial,1,2);SensorDrivers driver(bus);AdaptiveAcquisition acq(driver);
  acq.begin(tilt ? Protocol::NodeKind::Inclinometer : Protocol::NodeKind::Distance,clockMs);
  const unsigned aux=tilt ? 2 : 1;
  for(;clockMs<400000;clockMs+=10) acq.tick(clockMs);
  assert(acq.learningModel(0).ready() && acq.learningModel(aux).ready());
  const float base=acq.learningModel(aux).reference(),scale=acq.learningModel(aux).scale();
  const auto updates=acq.learningModel(aux).predictorUpdates();
  const auto before=acq.status(clockMs);
  Protocol::InspectionSetPayload request{4,7,100,60,42};assert(acq.requestInspection(request,clockMs));
  for(unsigned n=0;n<4500;++n){clockMs+=10;acq.tick(clockMs);}
  const auto boosted=acq.status(clockMs);
  assert(boosted.sensors[0].pollMs==250);assert(boosted.sensors[aux].pollMs==Config::ACQUISITION_POLL_MIN_MS[aux]);
  assert(acq.learningModel(aux).reference()==base && acq.learningModel(aux).scale()==scale);
  assert(acq.learningModel(aux).predictorUpdates()==updates);
  assert(acq.inspectionStatus(clockMs).remainingSeconds>0);
  for(unsigned n=0;n<18000;++n){clockMs+=10;acq.tick(clockMs);}
  assert(acq.inspectionStatus(clockMs).remainingSeconds==0);
  assert(acq.status(clockMs).sensors[aux].pollMs>Config::ACQUISITION_POLL_MIN_MS[aux]);
  assert(acq.learningModel(aux).reference()==base);
  // Removing an external lower bound must never suppress a real local anomaly.
  request.requestId=43;assert(acq.requestInspection(request,clockMs));
  if(tilt) simulatedTiltAnomaly=true;else simulatedDistanceAnomaly=true;
  for(unsigned n=0;n<8000;++n){clockMs+=10;acq.tick(clockMs);}
  assert(acq.inspectionStatus(clockMs).remainingSeconds==0);
  assert(acq.learningModel(aux).risk()>.8f);
  std::cout<<"post-expiry local anomaly sensor="<<aux<<" demand="<<acq.learningModel(aux).demand()
           <<" poll_ms="<<acq.status(clockMs).sensors[aux].pollMs<<" quiet_ms="<<before.sensors[aux].pollMs<<std::endl;
  // Local severity may request an intermediate rate; it must remain the owner
  // after expiry rather than being forced back to a quiet/normal rate.
  assert(acq.status(clockMs).sensors[aux].pollMs<=Config::ACQUISITION_POLL_MIN_MS[aux]+200);
  assert(acq.status(clockMs).sensors[aux].pollMs<before.sensors[aux].pollMs);
  assert(acq.learningModel(aux).reference()==base);
}
int main(){leaseTests();protectedModelTests();acquisitionTests(false);acquisitionTests(true);
  std::cout<<"visual lease retries, cancellation, wrap, normal-baseline protection, real acquisition boost and recovery passed\n";
}
