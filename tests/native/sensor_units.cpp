#include "SensorDrivers.h"
#include "Protocol.h"
#include "LearnedSampling.h"
#include "AdaptiveAcquisition.h"
#include "LearningStateStore.h"
#include <cassert>
#include <cmath>
#include <cstring>
#include <deque>
#include <iostream>
#include <vector>

struct Reply {
  uint16_t start;
  std::vector<uint16_t> registers;
  bool ok = true;
};
static std::deque<Reply> replies;
static uint32_t clockMs = 0;
TestSerial Serial;
static bool simulateEnvironment = false;
static bool simulatedVibrationFault = false;
static bool simulatedVibrationAnomaly = false;
static bool simulatedFrequencyJitter = false;
static float simulatedVibrationHz = 50;
static bool simulatedHiddenHighBand = false;
static unsigned simulatedVibrationWrites = 0;
static bool simulatedVibrationWriteFailure = false;
static bool simulatedVibrationSilence = false;
static bool simulatedFilterDependent = false;
static bool simulatedIntermittentFrequency = false;
static uint8_t simulatedAnchorRate = 5;
static bool simulatedEnvironmentChange = false;
static bool simulatedEnvironmentFault = false;
static uint8_t simulatedRate = 4;
static bool simulateDistance = false;
static bool simulateInclination = false;
static bool simulatedTiltAnomaly = false;
static bool simulatedTiltReadFailure = false;
static bool simulatedTiltWriteFailure = false;
static uint8_t simulatedTiltBandwidth = 6;
static unsigned simulatedTiltWrites = 0;
static bool simulatedDistanceAnomaly = false;
static bool simulatedSgfWriteFailure = false;
static uint8_t simulatedSgfMode = 1;
static unsigned simulatedSgfWrites = 0;
static std::deque<std::pair<uint16_t,uint16_t>> writes;
uint32_t millis() { return clockMs; }
void delay(uint32_t ms) { clockMs += ms; }

ModbusRtuMaster::ModbusRtuMaster(HardwareSerial& serial, int rx, int tx, int dir)
    : serial_(serial), rxPin_(rx), txPin_(tx), directionPin_(dir) {}

bool ModbusRtuMaster::readHoldingRegisters(uint8_t slave, uint16_t start,
    uint16_t count, uint16_t* output, uint32_t) {
  if (simulateEnvironment || simulateDistance || simulateInclination) {
    std::memset(output,0,count*sizeof(uint16_t));
    if (slave == 0x50) {
      if (start == 0x29) { output[0]=simulatedRate; return true; }
      if (start == 0x07) { output[0]=2; return true; }
      if (start == 0x2B) { output[0]=1; return true; }
      assert(start == 0x34 && count == 19);
      if (simulatedVibrationFault) { std::strcpy(lastError_,"timeout"); return false; }
      for(unsigned i=0;i<3;++i) {
        output[6+i]=simulatedVibrationSilence ? 0 : simulatedVibrationAnomaly ? 500 : 50;
        output[13+i]=simulatedVibrationSilence ? 0 : 5;
        if (simulatedFilterDependent && simulatedRate != simulatedAnchorRate) {
          output[6+i]=simulatedVibrationAnomaly ? 100 : 10;
          output[13+i]=1;
        }
        const float visible=simulatedHiddenHighBand && Learning::wtvbHz(simulatedRate) < 8000 ?
            50 : simulatedVibrationHz;
        output[16+i]=simulatedFrequencyJitter ? static_cast<uint16_t>(100+clockMs%15000) :
            static_cast<uint16_t>(visible*10);
        if (simulatedIntermittentFrequency && Learning::wtvbHz(simulatedRate) >= 16000)
          output[16+i]=clockMs%10000 < 300 ? 10000 : 500;
      }
      output[12]=2300;
      return true;
    }
    if (slave == 0x51) {
      assert(simulateInclination);
      if (start == 0x1F) {
        assert(count==1);output[0]=simulatedTiltBandwidth;return true;
      }
      assert(start==0x34 && count==12);
      if (simulatedTiltReadFailure) return false;
      output[9]=static_cast<uint16_t>(simulatedTiltAnomaly ? 910 : 0); // ~5 degrees
      return true;
    }
    if (slave == 1) {
      assert(start == 0 && count == 2);
      output[0]=simulatedEnvironmentChange ? 400 : 230;
      output[1]=simulatedEnvironmentChange ? 900 : 500;
      return !simulatedEnvironmentFault;
    }
    if (slave == 123) {
      assert(start == 0 && count == 1); output[0]=simulatedEnvironmentChange ? 1 : 0;
      return !simulatedEnvironmentFault;
    }
    assert(false);
  }
  assert(slave == 0x50 && !replies.empty());
  const Reply reply = replies.front();
  replies.pop_front();
  assert(start == reply.start && count == reply.registers.size());
  if (!reply.ok) {
    std::strcpy(lastError_, "timeout/no valid frame");
    return false;
  }
  std::memcpy(output, reply.registers.data(), count * sizeof(uint16_t));
  std::strcpy(lastError_, "OK");
  return true;
}

bool ModbusRtuMaster::readInputRegisters(uint8_t slave, uint16_t start, uint16_t count,
                                       uint16_t* output, uint32_t) {
  if (!simulateDistance) return false;
  assert(slave == 1);
  if (start == 1) { assert(count == 1); output[0]=simulatedSgfMode; return true; }
  assert(start == 0 && count == 2);
  output[0]=0; output[1]=simulatedDistanceAnomaly ? 1800 : 1500;
  return true;
}

bool ModbusRtuMaster::writeMultipleRegisters(uint8_t slave,uint16_t start,
    uint16_t count,const uint16_t* values,uint32_t) {
  assert(simulateDistance && slave == 1 && start == 1 && count == 1 && values[0] <= 2);
  ++simulatedSgfWrites;
  if (simulatedSgfWriteFailure) return false;
  simulatedSgfMode=static_cast<uint8_t>(values[0]);
  return true;
}

bool ModbusRtuMaster::writeSingleRegister(uint8_t slave, uint16_t reg,
                                        uint16_t value, uint32_t) {
  if (simulateEnvironment || simulateDistance || simulateInclination) {
    if (slave == 0x51) {
      assert(simulateInclination && (reg==0x69 || reg==0x1F));
      if (reg==0x1F) {
        ++simulatedTiltWrites;
        if (simulatedTiltWriteFailure) return false;
        assert(value<=6);simulatedTiltBandwidth=static_cast<uint8_t>(value);
      }
      return true;
    }
    assert(slave == 0x50 && (reg == 0x69 || reg == 0x29));
    if (reg == 0x29) {
      assert(value < 10);
      ++simulatedVibrationWrites;
      if (simulatedVibrationWriteFailure) return false;
      simulatedRate=static_cast<uint8_t>(value);
    }
    return true;
  }
  assert(slave == 0x50 && !writes.empty());
  const auto expected = writes.front();
  writes.pop_front();
  assert(reg == expected.first && value == expected.second);
  return true;
}

static void closeTo(float a, float b, float epsilon = 0.0001f) {
  assert(std::fabs(a - b) <= epsilon);
}

static std::vector<uint16_t> sensorRegisters() {
  std::vector<uint16_t> r(19, 0);
  r[0] = 2048; // 1 g
  r[1] = static_cast<uint16_t>(-2048); // -1 g, acceleration stays signed
  r[6] = 79;
  r[7] = 1;
  r[8] = Config::WTVB_LEGACY_FORMAT ? 116 : 60000;
  r[12] = static_cast<uint16_t>(-1234); // -12.34 C
  r[13] = 60000;
  r[14] = 79;
  r[15] = 1;
  r[16] = 441;
  r[17] = 1;
  r[18] = Config::WTVB_LEGACY_FORMAT ? 2000 : 20000;
  return r;
}

static void driverTests() {
  HardwareSerial serial;
  ModbusRtuMaster bus(serial, 1, 2);
  SensorDrivers driver(bus);
  VibrationReading reading;
  replies.push_back({0x34, sensorRegisters()});
  assert(driver.readWtvb01(0x50, reading, 500));
  closeTo(reading.accelerationG[0], 1.0f);
  closeTo(reading.accelerationG[1], -1.0f);
  closeTo(reading.temperatureC, -12.34f);
  closeTo(reading.velocityMmS[0], Config::WTVB_LEGACY_FORMAT ? 79.0f : 0.79f);
  closeTo(reading.velocityMmS[1], Config::WTVB_LEGACY_FORMAT ? 1.0f : 0.01f);
  closeTo(reading.velocityMmS[2], Config::WTVB_LEGACY_FORMAT ? 116.0f : 600.0f);
  closeTo(reading.frequencyHz[0], Config::WTVB_LEGACY_FORMAT ? 441.0f : 44.1f);
  closeTo(reading.displacementUm[0], 60000.0f);
  assert(!reading.displacementCentiUm);

  if (!Config::WTVB_LEGACY_FORMAT) replies.push_back({0x2B, {1}});
  replies.push_back({0x34, sensorRegisters()});
  assert(driver.readWtvb02(0x50, reading, 500));
  closeTo(reading.displacementUm[0], 60000.0f);
  // Range mode is cached: no second mode request on each 0.5 s sample.
  replies.push_back({0x34, sensorRegisters()});
  assert(driver.readWtvb02(0x50, reading, 500));

  if (!Config::WTVB_LEGACY_FORMAT) {
    clockMs += 30000;
    replies.push_back({0x2B, {2}});
    replies.push_back({0x34, sensorRegisters()});
    assert(driver.readWtvb02(0x50, reading, 500));
    assert(reading.displacementCentiUm);
    closeTo(reading.displacementUm[0], 600.0f);
    closeTo(reading.displacementUm[1], 0.79f);
    closeTo(reading.displacementUm[2], 0.01f);

    clockMs += 30000;
    replies.push_back({0x2B, {3}});
    assert(!driver.readWtvb02(0x50, reading, 500));
    assert(std::strstr(driver.lastVibrationError(), "invalid DRM") != nullptr);
    replies.push_back({0x2B, {0}, false});
    assert(!driver.readWtvb02(0x50, reading, 500));
    assert(std::strstr(driver.lastVibrationError(), "DRM:") != nullptr);
    replies.push_back({0x2B, {0}});
    replies.push_back({0x34, sensorRegisters()});
    assert(driver.readWtvb02(0x50, reading, 500));
    assert(!reading.displacementCentiUm);
    closeTo(reading.displacementUm[0], 60000.0f);
  }
  assert(replies.empty());
  if (!Config::WTVB_LEGACY_FORMAT) {
    uint8_t sr=255, mode=255;
    replies.push_back({0x29,{7}});
    replies.push_back({0x07,{2}});
    assert(driver.readWtvb02Sampling(0x50,sr,mode,500));
    assert(sr == 7 && mode == 2);
    writes.push_back({0x69,0xB588});
    writes.push_back({0x29,6});
    replies.push_back({0x29,{6}});
    assert(driver.setWtvb02Sampling(0x50,6,500));
    assert(writes.empty()); // exactly unlock + SR; no Flash SAVE
    writes.push_back({0x69,0xB588});
    writes.push_back({0x29,7});
    replies.push_back({0x29,{6}}); // hardware did not apply the request
    assert(!driver.setWtvb02Sampling(0x50,7,500));
    assert(!driver.setWtvb02Sampling(0x50,10,500));
    assert(replies.empty() && writes.empty());
  }
}

static void learningTests() {
  const float floor[1] = {0.02f};
  Learning::SamplingModel vibration, temperature;
  vibration.configure(1,floor);
  temperature.configure(1,floor);
  for (unsigned i=0;i<100;++i) {
    const float v[1] = {0.5f + (i%2)*0.001f};
    const float t[1] = {23.0f + (i%2)*0.001f};
    assert(vibration.observe(v,0.5f));
    assert(temperature.observe(t,1.0f));
  }
  assert(vibration.ready() && temperature.ready());
  const float normal = vibration.demand();
  const uint16_t temperatureInterval = temperature.intervalMs(1000,3000);
  const float anomaly[1] = {5.0f};
  assert(vibration.observe(anomaly,0.5f));
  assert(vibration.risk() > 0.2f && vibration.risk() < 0.9f && vibration.demand() > normal);
  assert(temperatureInterval == temperature.intervalMs(1000,3000));
  // A persistent offset must not be learned away as a new safe baseline.
  for(unsigned i=0;i<100;++i) vibration.observe(anomaly,0.5f);
  assert(vibration.risk() > 0.9f);
  vibration.fail();
  assert(vibration.intervalMs(250,1000) == 250);
  assert(temperatureInterval == temperature.intervalMs(1000,3000));
  for (unsigned i=0;i<10;++i) {
    const int code = Learning::selectWtvbCode(Learning::WTVB_HZ[i],
                            Learning::WTVB_LOW[i],Learning::WTVB_HIGH[i]);
    assert(code == static_cast<int>(9-i));
    assert(Learning::wtvbHz(static_cast<uint8_t>(code)) == Learning::WTVB_HZ[i]);
  }
  const int constrained = Learning::selectWtvbCode(32000,5,100);
  assert(constrained >= 0);
  assert(Learning::WTVB_LOW[9-constrained] <= 5);
  assert(Learning::WTVB_HIGH[9-constrained] >= 100);
  assert(Learning::selectWtvbCode(32000,0.1f,16000) == -1);
}

static void robustLearningTests() {
  const float floor[1]={1.0f};
  Learning::SamplingModel distance;
  distance.configure(1,floor);
  for(unsigned n=0;n<100;++n) {
    const float value[1]={280.0f+(n%2 ? 1.0f : -1.0f)};
    assert(distance.observe(value,1.0f));
  }
  assert(distance.ready());
  closeTo(distance.reference(),280.0f);
  assert(distance.scale() >= 1.0f && distance.scale() < 2.0f);
  const float moved[1]={300.0f};
  for(unsigned n=0;n<20;++n) distance.observe(moved,1.0f);
  assert(distance.risk() > 0.5f && distance.risk() < 0.9f);
  assert(distance.baselineZ() > 10.0f);
  closeTo(distance.reference(),280.0f); // do not learn a permanent shift away
  const float restored[1]={280.0f};
  for(unsigned n=0;n<30;++n) distance.observe(restored,1.0f);
  assert(distance.risk() < 0.01f);
  distance.fail();
  assert(distance.risk() < 0.01f && distance.demand() == 1.0f);

  // One startup outlier must not inflate the baseline variance for all time.
  Learning::SamplingModel outlier;
  outlier.configure(1,floor);
  for(unsigned n=0;n<100;++n) {
    const float value[1]={n==30 ? 9000.0f : 280.0f+(n%2 ? 1.0f : -1.0f)};
    outlier.observe(value,1.0f);
  }
  assert(outlier.ready() && outlier.scale() < 2.0f);
  assert(outlier.reference() >= 279.0f && outlier.reference() <= 281.0f);

  // A moving target during calibration must not become a wide normal range.
  Learning::SamplingModel startupStep;
  startupStep.configure(1,floor);
  for(unsigned n=0;n<4;++n) startupStep.observe(restored,1.0f);
  assert(startupStep.samples() == 0);
  for(unsigned n=0;n<32;++n) startupStep.observe(restored,1.0f);
  for(unsigned n=0;n<32;++n) startupStep.observe(moved,1.0f);
  assert(!startupStep.ready() && startupStep.calibrationRestarts() == 1);
  for(unsigned n=0;n<32;++n) startupStep.observe(moved,1.0f);
  assert(startupStep.ready());
  closeTo(startupStep.reference(),300.0f);
  closeTo(startupStep.scale(),1.0f);

  // High-rate polling of small stationary noise must not force high demand.
  Learning::SamplingModel fast,slow;
  fast.configure(1,floor); slow.configure(1,floor);
  for(unsigned n=0;n<100;++n) { fast.observe(restored,1.0f); slow.observe(restored,1.0f); }
  for(unsigned n=0;n<1000;++n) {
    const float value[1]={280.0f+(n%2 ? 0.5f : -0.5f)};
    fast.observe(value,0.05f); slow.observe(value,1.0f);
  }
  assert(fast.risk() < 0.01f && slow.risk() < 0.01f);
  assert(fast.demand() < 0.01f && fast.intervalMs(100,3000) > 2900);

  Learning::SamplingModel creeping;
  creeping.configure(1,floor);
  for(unsigned n=0;n<100;++n) creeping.observe(restored,1.0f);
  for(unsigned n=0;n<2000;++n) {
    const float value[1]={280.0f+0.01f*n};
    creeping.observe(value,1.0f);
  }
  assert(creeping.risk() > 0.5f);
  closeTo(creeping.reference(),280.0f); // slow displacement is not learned away
}

static void frequencyTests() {
  Learning::VibrationFrequency tracker;
  const float velocity[3]={0.5f,0.5f,0.5f}, displacement[3]={5,5,5};
  const float low[3]={50,50,50}, high[3]={500,500,500};
  for(unsigned n=0;n<3;++n) tracker.observe(low,velocity,displacement,5); // 1000 Hz
  closeTo(tracker.hz(),50);
  assert(Learning::wtvbHz(tracker.select(64,8,tracker.low(),tracker.high())) == 512);
  tracker.observe(high,velocity,displacement,5);
  closeTo(tracker.hz(),50); // one reading cannot move the tracked band
  tracker.breakSequence();
  for(unsigned n=0;n<3;++n) tracker.observe(high,velocity,displacement,2); // probe
  closeTo(tracker.hz(),500);
  assert(Learning::wtvbHz(tracker.select(64,8,tracker.low(),tracker.high())) == 4000);
  assert(Learning::wtvbHz(tracker.select(32000,8,tracker.low(),tracker.high())) == 32000);
  const float beyond[3]={5000,5000,5000};
  for(unsigned n=0;n<3;++n) tracker.observe(beyond,velocity,displacement,2);
  closeTo(tracker.hz(),500); // out-of-passband output is not credible
  const float silence[3]={0,0,0};
  for(unsigned n=0;n<3;++n) tracker.observe(low,silence,silence,5);
  closeTo(tracker.hz(),500); // near-zero amplitude spectral jitter is ignored
}

static void waitForNormalBaseline(AdaptiveAcquisition& acquisition) {
  for(unsigned n=0;n<48000;++n) {
    acquisition.tick(clockMs);clockMs+=10;
    const auto s=acquisition.status(clockMs).sensors[0];
    if ((s.flags & Protocol::SAMPLE_TRAINED) && !(s.flags & Protocol::SAMPLE_SETTLING) &&
        s.appliedHz <= 1000 && s.riskPercent == 0) return;
  }
  const auto s=acquisition.status(clockMs).sensors[0];
  std::cerr << "baseline timeout hz=" << s.appliedHz << " samples=" << s.learnedSamples
            << " flags=" << unsigned(s.flags) << " risk=" << unsigned(s.riskPercent) << "\n";
  assert(false);
}

static void schedulerTests() {
  if (Config::WTVB_LEGACY_FORMAT) return;
  HardwareSerial serial;
  ModbusRtuMaster bus(serial,1,2);
  SensorDrivers drivers(bus);
  AdaptiveAcquisition acquisition(drivers);
  simulateEnvironment = true;
  acquisition.begin(Protocol::NodeKind::Environment,clockMs);
  for(unsigned step=0;step<12000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  waitForNormalBaseline(acquisition);
  auto status = acquisition.status(clockMs);
  assert((acquisition.latest().validMask & 57) == 57);
  assert(status.sensors[0].appliedHz == Learning::wtvbHz(simulatedRate));
  assert(status.sensors[0].flags & Protocol::SAMPLE_CONFIG_VERIFIED);
  assert(status.sensors[3].learnedSamples == 0 && status.sensors[4].learnedSamples == 0);
  assert(!(status.sensors[3].flags & Protocol::SAMPLE_TRAINED));
  assert(!(status.sensors[4].flags & Protocol::SAMPLE_TRAINED));
  assert(status.appliedSettings[3] == Protocol::SAMPLING_SETTING_FIXED_POLL);
  assert(status.appliedSettings[4] == Protocol::SAMPLING_SETTING_FIXED_POLL);
  assert(status.sensors[3].pollMs == Config::TEMP_HUM_READ_INTERVAL_MS);
  assert(status.sensors[4].pollMs == Config::LEAK_READ_INTERVAL_MS);
  assert(status.sensors[3].appliedHz == 0 && status.sensors[4].appliedHz == 0);
  assert(!(status.sensors[3].flags & Protocol::SAMPLE_INTERNAL));
  // Frequency is now a baseline feature: confirmed frequency changes are
  // anomalies, not a requirement to keep risk zero. Tracker jitter rejection
  // is covered independently in frequencyTests()/evidenceExpiry().
  simulatedVibrationAnomaly = true;
  for(unsigned step=0;step<6000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  status = acquisition.status(clockMs);
  assert(status.sensors[0].riskPercent > 90);
  assert(status.sensors[3].riskPercent == 0 && status.sensors[4].riskPercent == 0);
  assert(status.sensors[0].appliedHz == Learning::wtvbHz(simulatedRate));
  assert(status.sensors[0].flags & Protocol::SAMPLE_TRAINED);
  assert(status.sensors[0].appliedHz <= 8000); // low-band tracking or temporary probe
  // One faulty physical device must not clear another device's valid bits.
  simulatedVibrationFault = true;
  for(unsigned step=0;step<2000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  assert(!(acquisition.latest().validMask & 1));
  assert((acquisition.latest().validMask & 56) == 56);
  status = acquisition.status(clockMs);
  assert(status.sensors[0].flags & Protocol::SAMPLE_FAULT);
  assert(!(status.sensors[3].flags & Protocol::SAMPLE_FAULT));
  // Fixed devices retain their cadence on value changes and communication errors.
  simulatedEnvironmentChange=true;
  for(unsigned step=0;step<1000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  status=acquisition.status(clockMs);
  assert(acquisition.latest().rollDeg == 40 && acquisition.latest().yawDeg == 1);
  assert(status.sensors[3].pollMs == Config::TEMP_HUM_READ_INTERVAL_MS);
  assert(status.sensors[4].pollMs == Config::LEAK_READ_INTERVAL_MS);
  assert(status.sensors[3].learnedSamples == 0 && status.sensors[4].learnedSamples == 0);
  simulatedEnvironmentFault=true;
  for(unsigned step=0;step<1000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  status=acquisition.status(clockMs);
  assert(status.sensors[3].flags & Protocol::SAMPLE_FAULT);
  assert(status.sensors[4].flags & Protocol::SAMPLE_FAULT);
  assert(status.sensors[3].pollMs == Config::TEMP_HUM_READ_INTERVAL_MS);
  assert(status.sensors[4].pollMs == Config::LEAK_READ_INTERVAL_MS);
  assert(!(acquisition.latest().validMask & 56));
  simulatedEnvironmentChange=simulatedEnvironmentFault=false;
  simulateEnvironment = false;
}


static void wireTests() {
  static_assert(sizeof(Protocol::CompactSensorPayload) == 38, "airtime changed");
  static_assert(sizeof(Protocol::MeshHeader) == 16, "header changed");
  Protocol::SensorPayload source{};
  source.nodeKind = static_cast<uint8_t>(Protocol::NodeKind::Water);
  source.validMask = 35;
  source.uptimeMs = 123456;
  source.accelerationG[0] = -1.0f;
  source.sensorTemperatureC = -12.34f;
  source.distanceMm = 1550;
  source.yawDeg = 1;
  // Check every uint16 register value, including >32767 and 0.01 values.
  for (uint32_t raw = 0; raw <= UINT16_MAX; ++raw) {
    source.velocityMmS[0] = raw / 100.0f;
    source.frequencyHz[0] = raw / 10.0f;
    source.displacementUm[0] = static_cast<float>(raw);
    const auto wire = Protocol::encodeSensorPayload(source);
    assert(wire.velocityCentiMmS[0] == raw);
    assert(wire.frequencyDeciHz[0] == raw);
    assert(wire.displacementRaw[0] == raw);
    Protocol::SensorPayload decoded{};
    assert(Protocol::decodeSensorPayload(wire, decoded));
    closeTo(decoded.velocityMmS[0], source.velocityMmS[0]);
    closeTo(decoded.frequencyHz[0], source.frequencyHz[0]);
    closeTo(decoded.displacementUm[0], source.displacementUm[0]);
  }
  source.reserved = Protocol::PAYLOAD_DISPLACEMENT_CENTI_UM;
  source.displacementUm[0] = 0.01f;
  source.displacementUm[1] = 600.0f;
  source.velocityMmS[0] = 0.79f;
  source.frequencyHz[0] = 44.1f;
  const auto wire = Protocol::encodeSensorPayload(source);
  assert(wire.nodeKind == (6 | 0x80));
  Protocol::SensorPayload decoded{};
  assert(Protocol::decodeSensorPayload(wire, decoded));
  assert(decoded.nodeKind == 6 && decoded.reserved == source.reserved);
  closeTo(decoded.velocityMmS[0], 0.79f);
  closeTo(decoded.frequencyHz[0], 44.1f);
  closeTo(decoded.displacementUm[0], 0.01f);
  closeTo(decoded.displacementUm[1], 600.0f);
  closeTo(decoded.distanceMm, 1550.0f);
  closeTo(decoded.yawDeg, 1.0f);
  closeTo(decoded.accelerationG[0], -1.0f);
  closeTo(decoded.sensorTemperatureC, -12.34f);

  uint8_t bytes[Config::MAX_PACKET_BYTES]{};
  const size_t length = Protocol::makePacket(bytes, sizeof(bytes),
      Protocol::PacketType::Data, 13, 240, 42, 4, &wire, sizeof(wire));
  assert(length == 54 && Protocol::validate(bytes, length));
  Protocol::MeshHeader header{};
  std::memcpy(&header, bytes, sizeof(header));
  header.version = 3;
  header.magic = 0x3348534DUL;
  std::memcpy(bytes, &header, sizeof(header));
  assert(!Protocol::validate(bytes, length));

  assert(Protocol::quantizeU16(NAN, 100) == 0);
  assert(Protocol::quantizeU16(-1, 100) == 0);
  assert(Protocol::quantizeU16(1000, 100) == UINT16_MAX);
  Protocol::SamplingStatusPayload status{};
  status.sensors[1].flags=Protocol::SAMPLE_MEASUREMENT_MODE|Protocol::SAMPLE_CONFIG_VERIFIED;
  status.appliedSettings[1]=2;
  const auto statusLength=Protocol::makePacket(bytes,sizeof(bytes),Protocol::PacketType::SamplingStatus,
      1,240,43,4,&status,sizeof(status));
  assert(statusLength == 96 && Protocol::validate(bytes,statusLength));
  Protocol::SamplingStatusPayload decodedStatus{};
  assert(Protocol::decodeSamplingStatus(bytes+sizeof(Protocol::MeshHeader),sizeof(status),decodedStatus));
  assert(decodedStatus.appliedSettings[1] == 2);
  assert(Protocol::decodeSamplingStatus(bytes+sizeof(Protocol::MeshHeader),75,decodedStatus));
  assert(decodedStatus.appliedSettings[1] == 255 && decodedStatus.sensors[1].flags == status.sensors[1].flags);
  assert(!Protocol::decodeSamplingStatus(bytes+sizeof(Protocol::MeshHeader),76,decodedStatus));
}

static void distanceSchedulerTests() {
  if (Config::WTVB_LEGACY_FORMAT) return;
  HardwareSerial serial;
  ModbusRtuMaster bus(serial,1,2);
  SensorDrivers drivers(bus);
  AdaptiveAcquisition acquisition(drivers);
  simulateDistance=true;
  simulatedVibrationFault=simulatedVibrationAnomaly=false;
  acquisition.begin(Protocol::NodeKind::Distance,clockMs);
  for(unsigned step=0;step<12000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  auto status=acquisition.status(clockMs);
  assert((acquisition.latest().validMask & 3) == 3);
  assert(status.appliedSettings[1] == 0 && simulatedSgfMode == 0);
  assert(status.sensors[1].flags & Protocol::SAMPLE_MEASUREMENT_MODE);
  assert(status.sensors[1].flags & Protocol::SAMPLE_CONFIG_VERIFIED);
  assert(status.sensors[1].appliedHz == 0); // no invented Hz for measurement modes
  assert(!(status.sensors[1].flags & Protocol::SAMPLE_INTERNAL));
  simulatedDistanceAnomaly=true;
  for(unsigned step=0;step<6000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  status=acquisition.status(clockMs);
  assert(status.sensors[1].riskPercent > 90);
  assert(status.appliedSettings[1] == 2 && simulatedSgfMode == 2);
  assert(status.sensors[0].riskPercent == 0 && status.sensors[0].pollMs >= 250);
  simulatedSgfWriteFailure=true;
  simulatedDistanceAnomaly=false;
  const unsigned before=simulatedSgfWrites;
  for(unsigned step=0;step<16000;++step) { acquisition.tick(clockMs); clockMs+=10; }
  status=acquisition.status(clockMs);
  assert(simulatedSgfMode == 2 && simulatedSgfWrites-before <= 4);
  assert(status.appliedSettings[1] == 2 || status.appliedSettings[1] == 255);
  assert((acquisition.latest().validMask & 3) == 3);
  simulateDistance=false;
}


static void quietProbeTests() {
  if (Config::WTVB_LEGACY_FORMAT) return;
  HardwareSerial serial;
  ModbusRtuMaster bus(serial,1,2);
  SensorDrivers drivers(bus);
  AdaptiveAcquisition acquisition(drivers);
  simulateEnvironment=simulatedVibrationSilence=true;
  simulatedRate=5;
  acquisition.begin(Protocol::NodeKind::Environment,clockMs);
  bool sawProbe=false,sawRestore=false;
  for(unsigned n=0;n<16000;++n) {
    acquisition.tick(clockMs); clockMs+=10;
    auto s=acquisition.status(clockMs);
    if (s.sensors[0].appliedHz == 8000) sawProbe=true;
    if (sawProbe && s.sensors[0].appliedHz == 1000 &&
        !(s.sensors[0].flags & Protocol::SAMPLE_SETTLING)) sawRestore=true;
  }
  assert(sawProbe && sawRestore);
  assert(acquisition.status(clockMs).sensors[0].riskPercent == 0);
  simulateEnvironment=simulatedVibrationSilence=false;
}


// Integration tests: real scheduling and mocked Modbus, not a duplicate model.
static void uniqueBaselineIntegrationTests() {
  if (Config::WTVB_LEGACY_FORMAT) return;
  HardwareSerial serial;ModbusRtuMaster bus(serial,1,2);SensorDrivers drivers(bus);
  simulateEnvironment=true;simulatedRate=5;simulatedVibrationHz=4000;
  simulatedHiddenHighBand=true;
  simulatedVibrationFault=simulatedVibrationAnomaly=simulatedFrequencyJitter=false;
  AdaptiveAcquisition high(drivers);high.begin(Protocol::NodeKind::Environment,clockMs);
  bool learned=false;unsigned previousSamples=0;
  auto run=[&](unsigned milliseconds) {
    for(unsigned n=0;n<milliseconds/10;++n) {
      high.tick(clockMs);clockMs+=10;
      const auto state=high.status(clockMs).sensors[0];
      if (state.flags & Protocol::SAMPLE_TRAINED) learned=true;
      if (learned) {
        assert(state.flags & Protocol::SAMPLE_TRAINED);
        assert(state.learnedSamples >= previousSamples);
        previousSamples=state.learnedSamples;
      } else {
        // Discovery must not accept an initial 1k-SR baseline for 4k vibration.
        if (state.learnedSamples > 0) assert(state.appliedHz==32000);
      }
    }
  };
  run(120000);
  assert(learned && high.status(clockMs).sensors[0].appliedHz==32000);
  assert(high.status(clockMs).sensors[0].riskPercent < 5);
  // Only frequency changes: V/D remain identical, yet original 4k normal
  // frequency must remain the reference after settling and downshifts.
  simulatedVibrationHz=400;simulatedHiddenHighBand=false;
  run(180000);
  auto state=high.status(clockMs).sensors[0];
  assert(state.riskPercent > 90 && state.appliedHz <= 8000);
  run(180000);assert(high.status(clockMs).sensors[0].riskPercent > 90);
  simulatedVibrationHz=4000;simulatedHiddenHighBand=true;
  run(120000);assert(high.status(clockMs).sensors[0].riskPercent < 5);
  simulateEnvironment=simulatedHiddenHighBand=false;

  // Independent tilt baseline survives 20 -> 5 -> 98 -> 5 Hz bandwidths.
  simulateInclination=true;simulatedTiltBandwidth=6;
  simulatedTiltAnomaly=simulatedTiltReadFailure=simulatedTiltWriteFailure=false;
  simulatedVibrationHz=50;simulatedRate=5;
  AdaptiveAcquisition tilt(drivers);tilt.begin(Protocol::NodeKind::Inclinometer,clockMs);
  bool tiltLearned=false,sawLow=false,sawHigh=false;unsigned tiltSamples=0;
  auto runTilt=[&](unsigned milliseconds) {
    for(unsigned n=0;n<milliseconds/10;++n) {
      tilt.tick(clockMs);clockMs+=10;
      const auto status=tilt.status(clockMs);const auto t=status.sensors[2];
      if (t.flags & Protocol::SAMPLE_TRAINED) tiltLearned=true;
      if (tiltLearned) {
        assert(t.flags & Protocol::SAMPLE_TRAINED);
        assert(t.learnedSamples >= tiltSamples);tiltSamples=t.learnedSamples;
        if (status.appliedSettings[2]==6) sawLow=true;
        if (status.appliedSettings[2]==2) sawHigh=true;
      }
    }
  };
  runTilt(180000);assert(tiltLearned && sawLow);
  simulatedTiltAnomaly=true;runTilt(180000);
  assert(sawHigh && tilt.status(clockMs).sensors[2].riskPercent > 90);
  runTilt(180000);assert(tilt.status(clockMs).sensors[2].riskPercent > 90);
  simulatedTiltAnomaly=false;runTilt(180000);
  assert(tilt.status(clockMs).sensors[2].riskPercent < 5);
  simulatedTiltReadFailure=true;runTilt(5000);
  assert(tilt.status(clockMs).sensors[2].flags & Protocol::SAMPLE_FAULT);
  simulatedTiltReadFailure=false;runTilt(20000);
  assert(tilt.status(clockMs).sensors[2].flags & Protocol::SAMPLE_TRAINED);
  simulateInclination=false;
}

static void durableLearningTests() {
  HardwareSerial serial;ModbusRtuMaster bus(serial,1,2);SensorDrivers drivers(bus);
  Preferences::storage.clear();Preferences::failWrites=false;
  AdaptiveAcquisition a(drivers);a.begin(Protocol::NodeKind::Distance,clockMs);
  float normal[7]={.5f,.5f,.5f,5,5,5,20};
  for(unsigned i=0;i<100;++i) a.learningModel(0).observe(normal,1);
  LearningStateStore store;store.save(a,1,clockMs,true);
  const auto firstUpdates=a.learningModel(0).predictorUpdates();
  for(unsigned i=0;i<10;++i) a.learningModel(0).observe(normal,1);
  store.save(a,1,clockMs,true);
  // Simulate a damaged newest A slot: CRC must fall back to the older B slot.
  auto& newest=Preferences::storage["monitor_v2/s0a"];assert(!newest.empty());newest[20]^=1;
  AdaptiveAcquisition reboot(drivers);reboot.begin(Protocol::NodeKind::Distance,clockMs);
  LearningStateStore recovered;recovered.load(reboot,1);
  assert(reboot.learningModel(0).ready() && reboot.learningModel(0).reference(6)==20);
  assert(reboot.learningModel(0).predictorUpdates()==firstUpdates);
  Preferences::failWrites=true;recovered.save(reboot,1,clockMs,true);
  Preferences::failWrites=false;
  AdaptiveAcquisition again(drivers);again.begin(Protocol::NodeKind::Distance,clockMs);
  LearningStateStore afterFailure;afterFailure.load(again,1);
  assert(again.learningModel(0).ready() && again.learningModel(0).reference(6)==20);
  AdaptiveAcquisition wrongNode(drivers);wrongNode.begin(Protocol::NodeKind::Distance,clockMs);
  LearningStateStore isolated;isolated.load(wrongNode,2);assert(!wrongNode.learningModel(0).ready());
}

int main() {
  driverTests();
  wireTests();
  learningTests();
  robustLearningTests();
  frequencyTests();
  schedulerTests();
  distanceSchedulerTests();
  quietProbeTests();
  uniqueBaselineIntegrationTests();
  durableLearningTests();
  std::cout << "WTVB driver and V4 codec tests passed (legacy="
            << Config::WTVB_LEGACY_FORMAT << ")\n";
}
