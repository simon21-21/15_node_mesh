#include "SensorDrivers.h"
#include "Protocol.h"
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
uint32_t millis() { return clockMs; }
void delay(uint32_t ms) { clockMs += ms; }

ModbusRtuMaster::ModbusRtuMaster(HardwareSerial& serial, int rx, int tx, int dir)
    : serial_(serial), rxPin_(rx), txPin_(tx), directionPin_(dir) {}

bool ModbusRtuMaster::readHoldingRegisters(uint8_t slave, uint16_t start,
    uint16_t count, uint16_t* output, uint32_t) {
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

bool ModbusRtuMaster::readInputRegisters(uint8_t, uint16_t, uint16_t,
                                       uint16_t*, uint32_t) { return false; }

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
}

int main() {
  driverTests();
  wireTests();
  std::cout << "WTVB driver and V4 codec tests passed (legacy="
            << Config::WTVB_LEGACY_FORMAT << ")\n";
}
