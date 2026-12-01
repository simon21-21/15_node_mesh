#include <Arduino.h>
#include <Preferences.h>
#include <cmath>
#include <cstring>
#include "AppConfig.h"
#include "BoardPins.h"
#include "EInkUi.h"
#include "MeshRadio.h"
#include "ModbusRtuMaster.h"
#include "Protocol.h"
#include "SensorDrivers.h"

#if !defined(APP_NODE_DISTANCE) && !defined(APP_NODE_INCLINOMETER) && \
    !defined(APP_NODE_ENVIRONMENT) && !defined(APP_NODE_TEMPHUM) && \
    !defined(APP_NODE_WATER) && !defined(APP_GATEWAY) && !defined(APP_SNIFFER)
#error "Select one PlatformIO environment"
#endif

static HardwareSerial gRs485Serial(1);
static ModbusRtuMaster gModbus(
    gRs485Serial, Pins::RS485_RX, Pins::RS485_TX,
    Config::RS485_AUTO_DIRECTION ? -1 : Pins::RS485_DE_RE);
static SensorDrivers gSensors(gModbus);
static MeshRadio gMesh;
static EInkUi gUi;
static bool gRadioOk = false;
static uint16_t gSequence = 0;

static bool validReportInterval(uint16_t intervalMs) {
  for (uint8_t i = 0; i < Config::REPORT_INTERVAL_GEAR_COUNT; ++i) {
    if (Config::REPORT_INTERVAL_GEARS_MS[i] == intervalMs) return true;
  }
  return false;
}

static bool sequenceNewer(uint16_t candidate, uint16_t current) {
  return static_cast<int16_t>(candidate - current) > 0;
}

static void copyVibration(const VibrationReading& v, Protocol::SensorPayload& p) {
  p.reserved = v.displacementCentiUm ? Protocol::PAYLOAD_DISPLACEMENT_CENTI_UM : 0;
  memcpy(p.accelerationG, v.accelerationG, sizeof(p.accelerationG));
  memcpy(p.velocityMmS, v.velocityMmS, sizeof(p.velocityMmS));
  memcpy(p.displacementUm, v.displacementUm, sizeof(p.displacementUm));
  memcpy(p.frequencyHz, v.frequencyHz, sizeof(p.frequencyHz));
  p.sensorTemperatureC = v.temperatureC;
}

#if defined(APP_NODE_DISTANCE) || defined(APP_NODE_INCLINOMETER) || \
    defined(APP_NODE_ENVIRONMENT) || defined(APP_NODE_TEMPHUM) || defined(APP_NODE_WATER)
struct RouteState {
  bool valid = false;
  uint8_t parent = Config::GATEWAY_ID;
  uint8_t hops = 0xFF;
  uint16_t beaconSequence = 0;
  float parentRssi = -200.0f;
  uint32_t lastBeaconMs = 0;
};
static RouteState gRoute;

struct DataSeenKey { uint8_t origin = 0; uint8_t type = 0; uint16_t sequence = 0; };
static DataSeenKey gDataSeen[48]{};
static size_t gDataSeenCursor = 0;

static bool markDataNew(uint8_t origin, uint8_t type, uint16_t sequence) {
  for (const auto& key : gDataSeen) {
    if (key.origin == origin && key.type == type && key.sequence == sequence) return false;
  }
  DataSeenKey& slot = gDataSeen[gDataSeenCursor];
  slot.origin = origin;
  slot.type = type;
  slot.sequence = sequence;
  gDataSeenCursor = (gDataSeenCursor + 1) % (sizeof(gDataSeen) / sizeof(gDataSeen[0]));
  return true;
}

struct NodeRuntimeState {
  Protocol::SensorPayload latest{};
  bool haveSample = false;
  uint16_t reportIntervalMs = 1000;
  uint16_t sampleIntervalMs = 1000;
  uint8_t adaptiveSampleGear = Config::REPORT_INTERVAL_DEFAULT_GEAR;
  bool remoteRiskGearActive = false;
  bool immediateReportRequested = false;
  uint32_t scheduleRevision = 0;
  uint32_t sampleRevision = 0;
  char vibrationError[32] = "--";
  char auxiliaryError[32] = "--";
  char thirdError[32] = "--";
};
static NodeRuntimeState gNodeState;
static portMUX_TYPE gNodeStateMux = portMUX_INITIALIZER_UNLOCKED;
static Preferences gPreferences;

static uint16_t activeReportInterval() {
  portENTER_CRITICAL(&gNodeStateMux);
  const uint16_t interval = gNodeState.reportIntervalMs;
  portEXIT_CRITICAL(&gNodeStateMux);
  return interval;
}

static bool routeIsValid(uint32_t now) {
  if (gRoute.valid && now - gRoute.lastBeaconMs > Config::ROUTE_TIMEOUT_MS) {
    gRoute.valid = false;
  }
  return gRoute.valid;
}

static void handleBeacon(ReceivedMeshPacket& packet, const Protocol::MeshHeader& h) {
  if (h.origin != Config::GATEWAY_ID || h.nextHop != Config::BROADCAST_ID ||
      h.payloadLength != sizeof(Protocol::BeaconPayload)) return;

  const uint8_t candidateHops = static_cast<uint8_t>(h.hops + 1);
  if (candidateHops > Config::MAX_ROUTE_HOPS) return;

  const bool fresh = !gRoute.valid || sequenceNewer(h.sequence, gRoute.beaconSequence);
  const bool sameEpochBetter = gRoute.valid && h.sequence == gRoute.beaconSequence &&
      (candidateHops < gRoute.hops ||
       (candidateHops == gRoute.hops && packet.rssi > gRoute.parentRssi + 3.0f));
  const bool update = fresh || sameEpochBetter;
  if (!update) return;

  gRoute.valid = true;
  gRoute.parent = h.lastSender;
  gRoute.hops = candidateHops;
  gRoute.beaconSequence = h.sequence;
  gRoute.parentRssi = packet.rssi;
  gRoute.lastBeaconMs = millis();

  // Relay only a newly selected/better route beacon. This builds a tree and avoids
  // every node forwarding every copy of every data packet.
  if (h.ttl > 0) gMesh.relay(packet, NODE_ID, Config::BROADCAST_ID);
}

static void sendConfigAck(uint16_t requestId, Protocol::ReportMode mode,
                          uint16_t intervalMs, Protocol::ConfigStatus status) {
  Protocol::ConfigAckPayload ack{};
  ack.requestId = requestId;
  ack.reportMode = static_cast<uint8_t>(mode);
  ack.status = static_cast<uint8_t>(status);
  ack.intervalMs = intervalMs;
  const uint32_t now = millis();
  const uint8_t nextHop = routeIsValid(now) ? gRoute.parent : Config::GATEWAY_ID;
  uint8_t bytes[Config::MAX_PACKET_BYTES]{};
  const size_t length = Protocol::makePacket(
      bytes, sizeof(bytes), Protocol::PacketType::ConfigAck, NODE_ID, nextHop,
      ++gSequence, Config::MESH_INITIAL_TTL, &ack, sizeof(ack));
  if (length) gRadioOk = gMesh.send(bytes, length);
}

static void applyConfig(const Protocol::ConfigSetPayload& config) {
  const auto mode = static_cast<Protocol::ReportMode>(config.reportMode);
  const bool valid = mode == Protocol::ReportMode::Fixed &&
                     validReportInterval(config.intervalMs);
  if (!valid) {
    sendConfigAck(config.requestId, mode, config.intervalMs,
                  Protocol::ConfigStatus::Invalid);
    return;
  }

  portENTER_CRITICAL(&gNodeStateMux);
  gNodeState.remoteRiskGearActive = false;
  gNodeState.reportIntervalMs = config.intervalMs;
  ++gNodeState.scheduleRevision;
  portEXIT_CRITICAL(&gNodeStateMux);
  gPreferences.putUShort("period", config.intervalMs);
  Serial.printf("CONFIG,APPLIED,sampling=adaptive,report=fixed,interval_ms=%u,request=%u\n",
                config.intervalMs, config.requestId);
  sendConfigAck(config.requestId, mode, config.intervalMs,
                Protocol::ConfigStatus::Applied);
}

static void sendRiskGearAck(uint16_t requestId, uint16_t intervalMs,
                            Protocol::ConfigStatus status) {
  Protocol::RiskGearAckPayload ack{};
  ack.requestId = requestId;
  ack.status = static_cast<uint8_t>(status);
  ack.intervalMs = intervalMs;
  const uint8_t nextHop = routeIsValid(millis()) ? gRoute.parent : Config::GATEWAY_ID;
  uint8_t bytes[Config::MAX_PACKET_BYTES]{};
  const size_t length = Protocol::makePacket(
      bytes, sizeof(bytes), Protocol::PacketType::RiskGearAck, NODE_ID, nextHop,
      ++gSequence, Config::MESH_INITIAL_TTL, &ack, sizeof(ack));
  if (length) gRadioOk = gMesh.send(bytes, length);
}

static void applyRiskGear(const Protocol::RiskGearSetPayload& gear) {
  if (!validReportInterval(gear.intervalMs)) {
    sendRiskGearAck(gear.requestId, gear.intervalMs, Protocol::ConfigStatus::Invalid);
    return;
  }
  uint8_t sampleGear = 0;
  while (sampleGear + 1 < Config::REPORT_INTERVAL_GEAR_COUNT &&
         Config::REPORT_INTERVAL_GEARS_MS[sampleGear] != gear.intervalMs) {
    ++sampleGear;
  }
  portENTER_CRITICAL(&gNodeStateMux);
  gNodeState.remoteRiskGearActive = true;
  gNodeState.adaptiveSampleGear = sampleGear;
  gNodeState.sampleIntervalMs = gear.intervalMs;
  gNodeState.reportIntervalMs = gear.intervalMs;
  gNodeState.immediateReportRequested = true;
  ++gNodeState.scheduleRevision;
  portEXIT_CRITICAL(&gNodeStateMux);
  Serial.printf("RISKGEAR,APPLIED,sample_ms=%u,report_ms=%u,request=%u\n",
                gear.intervalMs, gear.intervalMs, gear.requestId);
  sendRiskGearAck(gear.requestId, gear.intervalMs, Protocol::ConfigStatus::Applied);
}

static void processNodeTraffic() {
  ReceivedMeshPacket packet;
  while (gMesh.poll(packet)) {
    Protocol::MeshHeader h{};
    memcpy(&h, packet.bytes, sizeof(h));
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::Beacon)) {
      handleBeacon(packet, h);
      continue;
    }
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::ConfigSet) &&
        h.origin == Config::GATEWAY_ID && h.nextHop == Config::BROADCAST_ID &&
        h.payloadLength == sizeof(Protocol::ConfigSetPayload) &&
        markDataNew(h.origin, h.type, h.sequence)) {
      Protocol::ConfigSetPayload config{};
      memcpy(&config, packet.bytes + sizeof(h), sizeof(config));
      if (h.ttl > 0) gMesh.relay(packet, NODE_ID, Config::BROADCAST_ID);
      if (config.targetNode == NODE_ID) applyConfig(config);
      continue;
    }
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::RiskGearSet) &&
        h.origin == Config::GATEWAY_ID && h.nextHop == Config::BROADCAST_ID &&
        h.payloadLength == sizeof(Protocol::RiskGearSetPayload) &&
        markDataNew(h.origin, h.type, h.sequence)) {
      Protocol::RiskGearSetPayload gear{};
      memcpy(&gear, packet.bytes + sizeof(h), sizeof(gear));
      if (h.ttl > 0) gMesh.relay(packet, NODE_ID, Config::BROADCAST_ID);
      if (gear.targetNode == NODE_ID) applyRiskGear(gear);
      continue;
    }
    if ((h.type != static_cast<uint8_t>(Protocol::PacketType::Data) &&
         h.type != static_cast<uint8_t>(Protocol::PacketType::ConfigAck) &&
         h.type != static_cast<uint8_t>(Protocol::PacketType::RiskGearAck)) ||
        h.origin == NODE_ID || h.nextHop != NODE_ID ||
        !markDataNew(h.origin, h.type, h.sequence)) {
      continue;
    }
    const uint32_t now = millis();
    if (!routeIsValid(now) || h.ttl == 0) continue;
    if (gRoute.parent == h.lastSender || gRoute.parent == h.origin ||
        gRoute.parent == NODE_ID) continue;
    gMesh.relay(packet, NODE_ID, gRoute.parent);
  }
}

static void sendPayload(const Protocol::SensorPayload& payload) {
  const uint32_t now = millis();
  const uint8_t nextHop = routeIsValid(now) ? gRoute.parent : Config::GATEWAY_ID;
  uint8_t packet[Config::MAX_PACKET_BYTES]{};
  Protocol::CompactSensorPayload compact = Protocol::encodeSensorPayload(payload);
  const uint16_t intervalMs = activeReportInterval();
  uint8_t gear = 0;
  while (gear + 1 < Config::REPORT_INTERVAL_GEAR_COUNT &&
         Config::REPORT_INTERVAL_GEARS_MS[gear] != intervalMs) ++gear;
  compact.validMask = static_cast<uint8_t>(
      (compact.validMask & Protocol::SENSOR_VALID_MASK) |
      ((gear & 0x03) << Protocol::REPORT_GEAR_SHIFT));
  const size_t length = Protocol::makePacket(packet, sizeof(packet),
      Protocol::PacketType::Data, NODE_ID, nextHop, ++gSequence,
      Config::MESH_INITIAL_TTL, &compact, sizeof(compact));
  for (uint8_t i = 0; i < Config::TX_REPEAT_COUNT; ++i) {
    if (length) gRadioOk = gMesh.send(packet, length);
    if (i + 1 < Config::TX_REPEAT_COUNT) {
      delay(Config::TX_REPEAT_GAP_MS + random(0, 80));
    }
  }
}

static uint8_t expectedValidMask(uint8_t nodeKind) {
  using namespace Protocol;
  switch (static_cast<NodeKind>(nodeKind)) {
    case NodeKind::Distance:
      return VALID_VIBRATION | VALID_DISTANCE;
    case NodeKind::Inclinometer:
      return VALID_VIBRATION | VALID_INCLINATION;
    case NodeKind::Environment:
      return VALID_VIBRATION | VALID_ENV_TEMPERATURE |
             VALID_ENV_HUMIDITY | VALID_WATER_LEAK;
    case NodeKind::TempHum:
      return VALID_VIBRATION | VALID_ENV_TEMPERATURE | VALID_ENV_HUMIDITY;
    case NodeKind::Water:
      return VALID_VIBRATION | VALID_DISTANCE | VALID_WATER_LEAK;
    default:
      return 0;
  }
}

static bool changedBy(float current, float previous, float threshold) {
  if (isnan(current) != isnan(previous)) return true;
  return !isnan(current) && fabsf(current - previous) >= threshold;
}

static bool payloadChanged(const Protocol::SensorPayload& current,
                           const Protocol::SensorPayload& previous) {
  if (current.nodeKind != previous.nodeKind || current.validMask != previous.validMask) {
    return true;
  }
  if (current.validMask & Protocol::VALID_VIBRATION) {
    for (uint8_t i = 0; i < 3; ++i) {
      if (changedBy(current.accelerationG[i], previous.accelerationG[i],
                    Config::CHANGE_ACCELERATION_G) ||
          changedBy(current.velocityMmS[i], previous.velocityMmS[i],
                    Config::CHANGE_VELOCITY_MM_S) ||
          changedBy(current.displacementUm[i], previous.displacementUm[i],
                    Config::CHANGE_DISPLACEMENT_UM) ||
          changedBy(current.frequencyHz[i], previous.frequencyHz[i],
                    Config::CHANGE_FREQUENCY_HZ)) return true;
    }
    if (changedBy(current.sensorTemperatureC, previous.sensorTemperatureC,
                  Config::CHANGE_SENSOR_TEMP_C)) return true;
  }
  if ((current.validMask & Protocol::VALID_DISTANCE) &&
      changedBy(current.distanceMm, previous.distanceMm,
                Config::CHANGE_DISTANCE_MM)) return true;
  if (current.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::Inclinometer) &&
      (current.validMask & Protocol::VALID_INCLINATION)) {
    if (changedBy(current.rollDeg, previous.rollDeg, Config::CHANGE_ANGLE_DEG) ||
        changedBy(current.pitchDeg, previous.pitchDeg, Config::CHANGE_ANGLE_DEG) ||
        changedBy(current.yawDeg, previous.yawDeg, Config::CHANGE_ANGLE_DEG)) return true;
  }
  if ((current.validMask & Protocol::VALID_ENV_TEMPERATURE) &&
      changedBy(current.rollDeg, previous.rollDeg,
                Config::CHANGE_AMBIENT_TEMP_C)) return true;
  if ((current.validMask & Protocol::VALID_ENV_HUMIDITY) &&
      changedBy(current.pitchDeg, previous.pitchDeg,
                Config::CHANGE_HUMIDITY_PCT)) return true;
  if ((current.validMask & Protocol::VALID_WATER_LEAK) &&
      current.yawDeg != previous.yawDeg) return true;
  return false;
}

static void runNode() {
  static bool scheduleInitialized = false;
  static uint32_t nextSample = 0;
  static Protocol::SensorPayload lastPayload{};
  static bool haveSample = false;
  static uint8_t stableSamples = 0;
  static uint32_t seenScheduleRevision = 0;
  static char lastVibrationError[32] = "--";
  static char lastAuxiliaryError[32] = "--";
  static char lastThirdError[32] = "--";

  const uint32_t now = millis();
  portENTER_CRITICAL(&gNodeStateMux);
  const uint32_t scheduleRevision = gNodeState.scheduleRevision;
  portEXIT_CRITICAL(&gNodeStateMux);
  if (scheduleInitialized && scheduleRevision != seenScheduleRevision) {
    nextSample = now;
    seenScheduleRevision = scheduleRevision;
  }
  if (!scheduleInitialized) {
    nextSample = now + Config::NODE_STARTUP_DELAY_MS +
                 static_cast<uint32_t>(NODE_SLOT_INDEX) * Config::NODE_SLOT_SPACING_MS;
    scheduleInitialized = true;
  }
  if (static_cast<int32_t>(now - nextSample) < 0) {
    delay(2);
    return;
  }
  Protocol::SensorPayload payload{};
  payload.uptimeMs = now;

#if defined(APP_NODE_DISTANCE)
  // Read SGF first. The standalone program that is known to work also starts
  // with SGF on an idle bus. Previously WTVB was queried first and the SGF
  // request followed immediately; some automatic-direction converters/slaves
  // need a longer silent interval when switching to another address.
  payload.nodeKind = static_cast<uint8_t>(Protocol::NodeKind::Distance);
  float distanceMm = NAN;
  bool distanceOk = false;
  for (uint8_t attempt = 0; attempt < Config::SGF_READ_ATTEMPTS; ++attempt) {
    distanceOk = gSensors.readSgfDistance(Config::SGF_ADDRESS, distanceMm,
                                           Config::MODBUS_TIMEOUT_MS);
    if (distanceOk) break;
    if (attempt + 1 < Config::SGF_READ_ATTEMPTS) {
      delay(Config::SGF_RETRY_DELAY_MS);
    }
  }
  if (distanceOk) {
    payload.distanceMm = distanceMm;
    payload.validMask |= Protocol::VALID_DISTANCE;
    strlcpy(lastAuxiliaryError, "OK", sizeof(lastAuxiliaryError));
    Serial.printf("RS485,SGF,OK,%.3f m\n", distanceMm / 1000.0f);
  } else {
    strlcpy(lastAuxiliaryError, gModbus.lastError(), sizeof(lastAuxiliaryError));
    Serial.printf("RS485,SGF,FAIL,%s\n", lastAuxiliaryError);
  }

  delay(Config::MODBUS_INTER_SENSOR_GAP_MS);

  VibrationReading vibration;
  const bool vibOk = gSensors.readWtvb02(Config::WTVB_ADDRESS, vibration,
                                         Config::MODBUS_TIMEOUT_MS);
  if (vibOk) {
    copyVibration(vibration, payload);
    payload.validMask |= Protocol::VALID_VIBRATION;
    strlcpy(lastVibrationError, "OK", sizeof(lastVibrationError));
    Serial.println("RS485,WTVB,OK");
  } else {
    strlcpy(lastVibrationError, gSensors.lastVibrationError(), sizeof(lastVibrationError));
    Serial.printf("RS485,WTVB,FAIL,%s\n", lastVibrationError);
  }
#elif defined(APP_NODE_INCLINOMETER)
  // The inclination nodes keep WTVB first, but still leave a proper quiet gap
  // before addressing HWT901B-485 on the same RS485 pair.
  VibrationReading vibration;
  const bool vibOk = gSensors.readWtvb02(Config::WTVB_ADDRESS, vibration,
                                         Config::MODBUS_TIMEOUT_MS);
  if (vibOk) {
    copyVibration(vibration, payload);
    payload.validMask |= Protocol::VALID_VIBRATION;
    strlcpy(lastVibrationError, "OK", sizeof(lastVibrationError));
  } else {
    strlcpy(lastVibrationError, gSensors.lastVibrationError(), sizeof(lastVibrationError));
  }

  delay(Config::MODBUS_INTER_SENSOR_GAP_MS);

  payload.nodeKind = static_cast<uint8_t>(Protocol::NodeKind::Inclinometer);
  InclinationReading tilt;
  const bool secondOk = gSensors.readHwt901B485(
      Config::HWT901B_ADDRESS, tilt, Config::MODBUS_TIMEOUT_MS);
  if (secondOk) {
    payload.rollDeg = tilt.rollDeg;
    payload.pitchDeg = tilt.pitchDeg;
    payload.yawDeg = tilt.yawDeg;
    payload.validMask |= Protocol::VALID_INCLINATION;
    strlcpy(lastAuxiliaryError, "OK", sizeof(lastAuxiliaryError));
  } else {
    strlcpy(lastAuxiliaryError, gModbus.lastError(), sizeof(lastAuxiliaryError));
  }
#elif defined(APP_NODE_ENVIRONMENT)
  // Environment nodes: FST100-2001 temperature/humidity + FST100-2113A leak
  // + WTVB vibration on one automatic-direction RS485 bus. The supplied
  // FST100-2001 manual recommends polling/response timing of at least 200 ms,
  // so this branch uses the longer ENV_MODBUS_INTER_SENSOR_GAP_MS.
  payload.nodeKind = static_cast<uint8_t>(Protocol::NodeKind::Environment);

  TemperatureHumidityReading th;
  bool thOk = false;
  for (uint8_t attempt = 0; attempt < Config::ENV_SENSOR_READ_ATTEMPTS; ++attempt) {
    thOk = gSensors.readFst1002001(Config::FST100_2001_ADDRESS, th,
                                  Config::MODBUS_TIMEOUT_MS);
    if (thOk) break;
    if (attempt + 1 < Config::ENV_SENSOR_READ_ATTEMPTS) delay(Config::ENV_RETRY_DELAY_MS);
  }
  if (thOk) {
    // Reuse the existing Roll/Pitch bytes to keep the v2 payload wire layout unchanged.
    payload.rollDeg = th.temperatureC;
    payload.pitchDeg = th.humidityPct;
    payload.validMask |= Protocol::VALID_ENV_TEMPERATURE | Protocol::VALID_ENV_HUMIDITY;
    strlcpy(lastAuxiliaryError, "OK", sizeof(lastAuxiliaryError));
    Serial.printf("RS485,FST100-2001,OK,T=%.1fC,H=%.1f%%\n", th.temperatureC, th.humidityPct);
  } else {
    strlcpy(lastAuxiliaryError, gModbus.lastError(), sizeof(lastAuxiliaryError));
    Serial.printf("RS485,FST100-2001,FAIL,%s\n", lastAuxiliaryError);
  }

  delay(Config::ENV_MODBUS_INTER_SENSOR_GAP_MS);

  WaterLeakReading leak;
  bool leakOk = false;
  for (uint8_t attempt = 0; attempt < Config::ENV_SENSOR_READ_ATTEMPTS; ++attempt) {
    leakOk = gSensors.readFst1002113A(Config::FST100_2113A_ADDRESS, leak,
                                     Config::MODBUS_TIMEOUT_MS);
    if (leakOk) break;
    if (attempt + 1 < Config::ENV_SENSOR_READ_ATTEMPTS) delay(Config::ENV_RETRY_DELAY_MS);
  }
  if (leakOk) {
    payload.yawDeg = static_cast<float>(leak.rawState);
    payload.validMask |= Protocol::VALID_WATER_LEAK;
    strlcpy(lastThirdError, "OK", sizeof(lastThirdError));
    Serial.printf("RS485,FST100-2113A,OK,RAW=%u\n", leak.rawState);
  } else {
    strlcpy(lastThirdError, gModbus.lastError(), sizeof(lastThirdError));
    Serial.printf("RS485,FST100-2113A,FAIL,%s\n", lastThirdError);
  }

  delay(Config::ENV_MODBUS_INTER_SENSOR_GAP_MS);

  VibrationReading vibration;
  const bool vibOk = gSensors.readWtvb02(Config::WTVB_ADDRESS, vibration,
                                         Config::MODBUS_TIMEOUT_MS);
  if (vibOk) {
    copyVibration(vibration, payload);
    payload.validMask |= Protocol::VALID_VIBRATION;
    strlcpy(lastVibrationError, "OK", sizeof(lastVibrationError));
    Serial.println("RS485,WTVB,OK");
  } else {
    strlcpy(lastVibrationError, gSensors.lastVibrationError(), sizeof(lastVibrationError));
    Serial.printf("RS485,WTVB,FAIL,%s\n", lastVibrationError);
  }
#elif defined(APP_NODE_TEMPHUM)
  // Imported WJT nodes: WTVB02 + FST100-2001 temperature/humidity.
  payload.nodeKind = static_cast<uint8_t>(Protocol::NodeKind::TempHum);
  TemperatureHumidityReading th;
  const bool thOk = gSensors.readFst1002001(
      Config::FST100_2001_ADDRESS, th, Config::MODBUS_TIMEOUT_MS);
  if (thOk) {
    payload.rollDeg = th.temperatureC;
    payload.pitchDeg = th.humidityPct;
    payload.validMask |= Protocol::VALID_ENV_TEMPERATURE | Protocol::VALID_ENV_HUMIDITY;
    strlcpy(lastAuxiliaryError, "OK", sizeof(lastAuxiliaryError));
  } else {
    strlcpy(lastAuxiliaryError, gModbus.lastError(), sizeof(lastAuxiliaryError));
  }

  delay(Config::ENV_MODBUS_INTER_SENSOR_GAP_MS);
  VibrationReading vibration;
  const bool vibOk = gSensors.readWtvb02(Config::WTVB_ADDRESS, vibration,
                                         Config::MODBUS_TIMEOUT_MS);
  if (vibOk) {
    copyVibration(vibration, payload);
    payload.validMask |= Protocol::VALID_VIBRATION;
    strlcpy(lastVibrationError, "OK", sizeof(lastVibrationError));
  } else {
    strlcpy(lastVibrationError, gSensors.lastVibrationError(), sizeof(lastVibrationError));
  }
#else
  // Imported WXF nodes: WTVB02 + SGF distance + FST100-2113A water leak.
  payload.nodeKind = static_cast<uint8_t>(Protocol::NodeKind::Water);
  float distanceMm = NAN;
  const bool distanceOk = gSensors.readSgfDistance(
      Config::SGF_ADDRESS, distanceMm, Config::MODBUS_TIMEOUT_MS);
  if (distanceOk) {
    payload.distanceMm = distanceMm;
    payload.validMask |= Protocol::VALID_DISTANCE;
    strlcpy(lastAuxiliaryError, "OK", sizeof(lastAuxiliaryError));
  } else {
    strlcpy(lastAuxiliaryError, gModbus.lastError(), sizeof(lastAuxiliaryError));
  }

  delay(Config::MODBUS_INTER_SENSOR_GAP_MS);
  WaterLeakReading leak;
  const bool leakOk = gSensors.readFst1002113A(
      Config::FST100_2113A_ADDRESS, leak, Config::MODBUS_TIMEOUT_MS);
  if (leakOk) {
    payload.yawDeg = static_cast<float>(leak.rawState);
    payload.validMask |= Protocol::VALID_WATER_LEAK;
    strlcpy(lastThirdError, "OK", sizeof(lastThirdError));
  } else {
    strlcpy(lastThirdError, gModbus.lastError(), sizeof(lastThirdError));
  }

  delay(Config::MODBUS_INTER_SENSOR_GAP_MS);
  VibrationReading vibration;
  const bool vibOk = gSensors.readWtvb02(Config::WTVB02_ADDRESS, vibration,
                                         Config::MODBUS_TIMEOUT_MS);
  if (vibOk) {
    copyVibration(vibration, payload);
    payload.validMask |= Protocol::VALID_VIBRATION;
    strlcpy(lastVibrationError, "OK", sizeof(lastVibrationError));
  } else {
    strlcpy(lastVibrationError, gSensors.lastVibrationError(), sizeof(lastVibrationError));
  }
#endif

  const bool sampleChanged = haveSample && payloadChanged(payload, lastPayload);
  const bool allSensorsValid =
      (payload.validMask & expectedValidMask(payload.nodeKind)) ==
      expectedValidMask(payload.nodeKind);
  portENTER_CRITICAL(&gNodeStateMux);
  uint8_t sampleGear = gNodeState.adaptiveSampleGear;
  const uint16_t reportIntervalMs = gNodeState.reportIntervalMs;
  const bool remoteRiskGearActive = gNodeState.remoteRiskGearActive;
  portEXIT_CRITICAL(&gNodeStateMux);

  // In fixed-report mode acquisition adapts locally. A gateway risk gear
  // overrides both timers until a normal ConfigSet returns control locally.
  if (remoteRiskGearActive) {
    stableSamples = 0;
  } else if (!allSensorsValid || sampleChanged) {
    stableSamples = 0;
    sampleGear = 0;
  } else if (++stableSamples >= Config::ADAPTIVE_STABLE_SAMPLES) {
    stableSamples = 0;
    if (sampleGear + 1 < Config::REPORT_INTERVAL_GEAR_COUNT) ++sampleGear;
  }
  const uint16_t sampleIntervalMs =
      Config::REPORT_INTERVAL_GEARS_MS[sampleGear];

  lastPayload = payload;
  haveSample = true;
  portENTER_CRITICAL(&gNodeStateMux);
  gNodeState.latest = payload;
  gNodeState.haveSample = true;
  gNodeState.adaptiveSampleGear = sampleGear;
  gNodeState.sampleIntervalMs = sampleIntervalMs;
  ++gNodeState.sampleRevision;
  strlcpy(gNodeState.vibrationError, lastVibrationError,
          sizeof(gNodeState.vibrationError));
  strlcpy(gNodeState.auxiliaryError, lastAuxiliaryError,
          sizeof(gNodeState.auxiliaryError));
  strlcpy(gNodeState.thirdError, lastThirdError,
          sizeof(gNodeState.thirdError));
  portEXIT_CRITICAL(&gNodeStateMux);

  // Only the latest completed sample is retained. If sampling is faster than
  // reporting, intermediate samples are overwritten and never queued on air.
  nextSample = now + sampleIntervalMs;
  Serial.printf("TIMING,sample_ms=%u,report_ms=%u,sample_mode=%s,report_mode=%s,changed=%u,valid=%u\n",
                 sampleIntervalMs, reportIntervalMs,
                 remoteRiskGearActive ? "RISK" : "AUTO",
                 remoteRiskGearActive ? "RISK" : "FIXED",
                 sampleChanged, allSensorsValid);
}

static void sensorTask(void*) {
  for (;;) runNode();
}

static Protocol::NodeKind configuredNodeKind() {
#if defined(APP_NODE_DISTANCE)
  return Protocol::NodeKind::Distance;
#elif defined(APP_NODE_INCLINOMETER)
  return Protocol::NodeKind::Inclinometer;
#elif defined(APP_NODE_TEMPHUM)
  return Protocol::NodeKind::TempHum;
#elif defined(APP_NODE_WATER)
  return Protocol::NodeKind::Water;
#else
  return Protocol::NodeKind::Environment;
#endif
}

static void nodeDisplayTask(void*) {
  for (;;) {
    NodeRuntimeState snapshot;
    portENTER_CRITICAL(&gNodeStateMux);
    snapshot = gNodeState;
    portEXIT_CRITICAL(&gNodeStateMux);
    gUi.showNode(NODE_ID, configuredNodeKind(), snapshot.latest, gSequence,
                 gRadioOk, routeIsValid(millis()), gRoute.parent, gRoute.hops,
                 snapshot.vibrationError, snapshot.auxiliaryError,
                 snapshot.thirdError);
    vTaskDelay(pdMS_TO_TICKS(Config::EINK_REFRESH_INTERVAL_MS));
  }
}

static void runNodeRadio() {
  static bool initialized = false;
  static uint32_t nextReport = 0;
  static uint16_t scheduledPeriod = 0;
  processNodeTraffic();
  const uint32_t now = millis();
  const uint16_t period = activeReportInterval();
  portENTER_CRITICAL(&gNodeStateMux);
  const bool immediateReport = gNodeState.immediateReportRequested;
  gNodeState.immediateReportRequested = false;
  portEXIT_CRITICAL(&gNodeStateMux);
  if (!initialized) {
    nextReport = now + Config::NODE_STARTUP_DELAY_MS +
                 static_cast<uint32_t>(NODE_SLOT_INDEX) * Config::NODE_SLOT_SPACING_MS;
    scheduledPeriod = period;
    initialized = true;
  } else if (period != scheduledPeriod) {
    scheduledPeriod = period;
    nextReport = now + period;
  }
  if (immediateReport) nextReport = now;
  if (static_cast<int32_t>(now - nextReport) < 0) return;

  Protocol::SensorPayload payload{};
  bool haveSample = false;
  portENTER_CRITICAL(&gNodeStateMux);
  payload = gNodeState.latest;
  haveSample = gNodeState.haveSample;
  portEXIT_CRITICAL(&gNodeStateMux);
  if (haveSample) sendPayload(payload);
  do {
    nextReport += scheduledPeriod;
  } while (static_cast<int32_t>(now - nextReport) >= 0);
}
#endif

#if defined(APP_GATEWAY)
struct GatewaySeenKey { uint8_t origin = 0; uint8_t type = 0; uint16_t sequence = 0; };
static GatewaySeenKey gGatewaySeen[96]{};
static size_t gGatewaySeenCursor = 0;
struct GatewayRuntimeState {
  uint32_t packets = 0;
  uint8_t lastNode = 0;
  uint16_t lastSequence = 0;
  uint8_t lastHops = 0;
  float lastRssi = NAN;
  float lastSnr = NAN;
  uint32_t nodeLastSeen[256]{};
};
static GatewayRuntimeState gGatewayState;
static portMUX_TYPE gGatewayStateMux = portMUX_INITIALIZER_UNLOCKED;

static bool markGatewayDataNew(uint8_t origin, uint8_t type, uint16_t sequence) {
  for (const auto& key : gGatewaySeen) {
    if (key.origin == origin && key.type == type && key.sequence == sequence) return false;
  }
  GatewaySeenKey& slot = gGatewaySeen[gGatewaySeenCursor];
  slot.origin = origin;
  slot.type = type;
  slot.sequence = sequence;
  gGatewaySeenCursor = (gGatewaySeenCursor + 1) %
      (sizeof(gGatewaySeen) / sizeof(gGatewaySeen[0]));
  return true;
}

static void printCsvHeader() {
  Serial.println("mcu_rx_ms,node_id,node_kind,sequence,via_node,rssi_dbm,snr_db,hops,valid_mask,report_interval_ms,sample_uptime_ms,"
                 "acc_x_g,acc_y_g,acc_z_g,vel_x_mm_s,vel_y_mm_s,vel_z_mm_s,"
                 "disp_x_um,disp_y_um,disp_z_um,freq_x_hz,freq_y_hz,freq_z_hz,"
                 "sensor_temp_c,distance_mm,roll_deg,pitch_deg,yaw_deg,"
                 "ambient_temp_c,relative_humidity_pct,leak_raw");
}

static void printCsvRow(const Protocol::MeshHeader& h,
                        const Protocol::SensorPayload& p, float rssi, float snr,
                        uint16_t reportIntervalMs) {
  Serial.printf("%lu,%u,%u,%u,%u,%.1f,%.1f,%u,%u,%u,%lu,",
                static_cast<unsigned long>(millis()), h.origin, p.nodeKind,
                h.sequence, h.lastSender, rssi, snr, h.hops, p.validMask,
                reportIntervalMs, static_cast<unsigned long>(p.uptimeMs));
  for (int i = 0; i < 3; ++i) Serial.printf("%.6f,", p.accelerationG[i]);
  for (int i = 0; i < 3; ++i) Serial.printf("%.3f,", p.velocityMmS[i]);
  for (int i = 0; i < 3; ++i) Serial.printf("%.3f,", p.displacementUm[i]);
  for (int i = 0; i < 3; ++i) Serial.printf("%.3f,", p.frequencyHz[i]);
  Serial.printf("%.2f,%.3f,%.3f,%.3f,%.3f", p.sensorTemperatureC,
                p.distanceMm, p.rollDeg, p.pitchDeg, p.yawDeg);
  if (p.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::Environment)) {
    Serial.printf(",%.2f,%.2f,%.0f\n", p.rollDeg, p.pitchDeg, p.yawDeg);
  } else if (p.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::TempHum)) {
    Serial.printf(",%.2f,%.2f,\n", p.rollDeg, p.pitchDeg);
  } else if (p.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::Water)) {
    Serial.printf(",,,%.0f\n", p.yawDeg);
  } else {
    Serial.print(",,,\n");
  }
}

static void sendBeacon() {
  static uint16_t beaconSequence = 0;
  Protocol::BeaconPayload b{millis()};
  uint8_t packet[Config::MAX_PACKET_BYTES]{};
  const size_t length = Protocol::makePacket(packet, sizeof(packet),
      Protocol::PacketType::Beacon, Config::GATEWAY_ID, Config::BROADCAST_ID,
      ++beaconSequence, Config::MESH_INITIAL_TTL, &b, sizeof(b));
  if (length) gRadioOk = gMesh.send(packet, length);
}

static void sendNodeConfig(uint8_t target, Protocol::ReportMode mode,
                           uint16_t intervalMs, uint16_t requestId) {
  Protocol::ConfigSetPayload config{};
  config.targetNode = target;
  config.reportMode = static_cast<uint8_t>(mode);
  config.intervalMs = intervalMs;
  config.requestId = requestId;
  uint8_t packet[Config::MAX_PACKET_BYTES]{};
  const size_t length = Protocol::makePacket(
      packet, sizeof(packet), Protocol::PacketType::ConfigSet,
      Config::GATEWAY_ID, Config::BROADCAST_ID, ++gSequence,
      Config::MESH_INITIAL_TTL, &config, sizeof(config));
  if (length) gRadioOk = gMesh.send(packet, length);
  Serial.printf("CFGSENT,%u,%u,%u,%u\n", target,
                static_cast<unsigned>(mode), intervalMs, requestId);
}

static void sendRiskGear(uint8_t target, uint16_t intervalMs,
                         uint16_t requestId) {
  Protocol::RiskGearSetPayload gear{};
  gear.targetNode = target;
  gear.intervalMs = intervalMs;
  gear.requestId = requestId;
  uint8_t packet[Config::MAX_PACKET_BYTES]{};
  const size_t length = Protocol::makePacket(
      packet, sizeof(packet), Protocol::PacketType::RiskGearSet,
      Config::GATEWAY_ID, Config::BROADCAST_ID, ++gSequence,
      Config::MESH_INITIAL_TTL, &gear, sizeof(gear));
  if (length) gRadioOk = gMesh.send(packet, length);
  Serial.printf("GEARSENT,%u,%u,%u\n", target, intervalMs, requestId);
}

static void processGatewayCommands() {
  static char line[80]{};
  static size_t used = 0;
  while (Serial.available() > 0) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\r') continue;
    if (c != '\n' && used + 1 < sizeof(line)) {
      line[used++] = c;
      continue;
    }
    line[used] = '\0';
    unsigned node = 0, mode = 0, interval = 0, request = 0;
    if (sscanf(line, "CFG,%u,%u,%u,%u", &node, &mode, &interval, &request) == 4 &&
        node >= 1 && node <= Config::EXPECTED_SENSOR_NODE_COUNT &&
        mode <= static_cast<unsigned>(Protocol::ReportMode::Fixed) &&
        validReportInterval(static_cast<uint16_t>(interval))) {
      sendNodeConfig(static_cast<uint8_t>(node),
                     static_cast<Protocol::ReportMode>(mode),
                     static_cast<uint16_t>(interval),
                     static_cast<uint16_t>(request));
    } else if (sscanf(line, "GEAR,%u,%u,%u", &node, &interval, &request) == 3 &&
        node >= 1 && node <= Config::EXPECTED_SENSOR_NODE_COUNT &&
        validReportInterval(static_cast<uint16_t>(interval))) {
      sendRiskGear(static_cast<uint8_t>(node), static_cast<uint16_t>(interval),
                   static_cast<uint16_t>(request));
    } else if (used > 0) {
      Serial.printf("CFGERROR,%s\n", line);
    }
    used = 0;
  }
}

static void runGateway() {
  static uint32_t nextBeacon = 0;
  processGatewayCommands();
  const uint32_t now = millis();
  if (static_cast<int32_t>(now - nextBeacon) >= 0) {
    nextBeacon = now + Config::MESH_BEACON_INTERVAL_MS;
    sendBeacon();
  }

  ReceivedMeshPacket packet;
  while (gMesh.poll(packet)) {
    Protocol::MeshHeader h{};
    memcpy(&h, packet.bytes, sizeof(h));
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::ConfigAck) &&
        h.payloadLength == sizeof(Protocol::ConfigAckPayload) &&
        markGatewayDataNew(h.origin, h.type, h.sequence)) {
      Protocol::ConfigAckPayload ack{};
      memcpy(&ack, packet.bytes + sizeof(h), sizeof(ack));
      Serial.printf("CFGACK,%u,%u,%u,%u,%u\n", h.origin, ack.requestId,
                    ack.reportMode, ack.intervalMs, ack.status);
    } else if (h.type == static_cast<uint8_t>(Protocol::PacketType::RiskGearAck) &&
        h.payloadLength == sizeof(Protocol::RiskGearAckPayload) &&
        markGatewayDataNew(h.origin, h.type, h.sequence)) {
      Protocol::RiskGearAckPayload ack{};
      memcpy(&ack, packet.bytes + sizeof(h), sizeof(ack));
      Serial.printf("GEARACK,%u,%u,%u,%u\n", h.origin, ack.requestId,
                    ack.intervalMs, ack.status);
    } else if (h.type == static_cast<uint8_t>(Protocol::PacketType::Data) &&
        h.payloadLength == sizeof(Protocol::CompactSensorPayload) &&
        markGatewayDataNew(h.origin, h.type, h.sequence)) {
      Protocol::CompactSensorPayload compact{};
      memcpy(&compact, packet.bytes + sizeof(h), sizeof(compact));
      const uint8_t gear =
          (compact.validMask >> Protocol::REPORT_GEAR_SHIFT) & 0x03;
      compact.validMask &= Protocol::SENSOR_VALID_MASK;
      Protocol::SensorPayload p{};
      if (!Protocol::decodeSensorPayload(compact, p)) continue;
      const uint16_t reportInterval = gear < Config::REPORT_INTERVAL_GEAR_COUNT
          ? Config::REPORT_INTERVAL_GEARS_MS[gear]
          : Config::REPORT_INTERVAL_MAX_MS;
      printCsvRow(h, p, packet.rssi, packet.snr, reportInterval);
      portENTER_CRITICAL(&gGatewayStateMux);
      ++gGatewayState.packets;
      gGatewayState.nodeLastSeen[h.origin] = now;
      gGatewayState.lastNode = h.origin;
      gGatewayState.lastSequence = h.sequence;
      gGatewayState.lastHops = h.hops;
      gGatewayState.lastRssi = packet.rssi;
      gGatewayState.lastSnr = packet.snr;
      portEXIT_CRITICAL(&gGatewayStateMux);
    }
  }
}

static void gatewayDisplayTask(void*) {
  for (;;) {
    GatewayRuntimeState snapshot;
    portENTER_CRITICAL(&gGatewayStateMux);
    snapshot = gGatewayState;
    portEXIT_CRITICAL(&gGatewayStateMux);
    const uint32_t now = millis();
    uint8_t activeNodes = 0;
    for (uint16_t id = 1; id < 240; ++id) {
      if (snapshot.nodeLastSeen[id] &&
          now - snapshot.nodeLastSeen[id] <= Config::REPORT_INTERVAL_MAX_MS * 3) {
        activeNodes++;
      }
    }
    gUi.showGateway(snapshot.packets, activeNodes, snapshot.lastNode,
                    snapshot.lastSequence, snapshot.lastRssi, snapshot.lastSnr,
                    snapshot.lastHops, gRadioOk);
    vTaskDelay(pdMS_TO_TICKS(Config::EINK_REFRESH_INTERVAL_MS));
  }
}
#endif

#if defined(SNIFFER_ROLE_UAV)
static constexpr const char* kSnifferRoleName = "uav_sniffer";
#else
static constexpr const char* kSnifferRoleName = "sniffer";
#endif

#if defined(APP_SNIFFER)
// The sniffer remains receive-only: this code path only polls the radio. It
// does not send beacons, acknowledge configuration, or relay any packet.
static void printSnifferCsvHeader() {
  Serial.println("mcu_rx_ms,node_id,node_kind,sequence,via_node,rssi_dbm,snr_db,hops,valid_mask,report_interval_ms,sample_uptime_ms,"
                 "acc_x_g,acc_y_g,acc_z_g,vel_x_mm_s,vel_y_mm_s,vel_z_mm_s,"
                 "disp_x_um,disp_y_um,disp_z_um,freq_x_hz,freq_y_hz,freq_z_hz,"
                 "sensor_temp_c,distance_mm,roll_deg,pitch_deg,yaw_deg,"
                 "ambient_temp_c,relative_humidity_pct,leak_raw");
}

static void printSnifferCsvRow(const Protocol::MeshHeader& h,
                               const Protocol::SensorPayload& p, float rssi,
                               float snr, uint16_t reportIntervalMs) {
  Serial.printf("%lu,%u,%u,%u,%u,%.1f,%.1f,%u,%u,%u,%lu,",
                static_cast<unsigned long>(millis()), h.origin, p.nodeKind,
                h.sequence, h.lastSender, rssi, snr, h.hops, p.validMask,
                reportIntervalMs, static_cast<unsigned long>(p.uptimeMs));
  for (int i = 0; i < 3; ++i) Serial.printf("%.6f,", p.accelerationG[i]);
  for (int i = 0; i < 3; ++i) Serial.printf("%.3f,", p.velocityMmS[i]);
  for (int i = 0; i < 3; ++i) Serial.printf("%.3f,", p.displacementUm[i]);
  for (int i = 0; i < 3; ++i) Serial.printf("%.3f,", p.frequencyHz[i]);
  Serial.printf("%.2f,%.3f,%.3f,%.3f,%.3f", p.sensorTemperatureC,
                p.distanceMm, p.rollDeg, p.pitchDeg, p.yawDeg);
  if (p.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::Environment)) {
    Serial.printf(",%.2f,%.2f,%.0f\n", p.rollDeg, p.pitchDeg, p.yawDeg);
  } else if (p.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::TempHum)) {
    Serial.printf(",%.2f,%.2f,\n", p.rollDeg, p.pitchDeg);
  } else if (p.nodeKind == static_cast<uint8_t>(Protocol::NodeKind::Water)) {
    Serial.printf(",,,%.0f\n", p.yawDeg);
  } else {
    Serial.print(",,,\n");
  }
}

struct SnifferRuntimeState {
  uint32_t packets = 0;
  uint32_t riskGearPackets = 0;
  uint8_t heardNodes = 0;
  uint8_t lastNode = 0;
  uint16_t lastSequence = 0;
  uint8_t lastHops = 0;
  float lastRssi = NAN;
  float lastSnr = NAN;
};
static SnifferRuntimeState gSnifferState;
static portMUX_TYPE gSnifferStateMux = portMUX_INITIALIZER_UNLOCKED;

static void processSnifferCommands() {
  static char line[64]{};
  static size_t used = 0;
  while (Serial.available() > 0) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\r') continue;
    if (c != '\n' && used + 1 < sizeof(line)) {
      line[used++] = c;
      continue;
    }
    line[used] = '\0';
    if (strcmp(line, "PING") == 0) {
      SnifferRuntimeState snapshot;
      portENTER_CRITICAL(&gSnifferStateMux);
      snapshot = gSnifferState;
      portEXIT_CRITICAL(&gSnifferStateMux);
      Serial.printf("PONG,node=%u,radio=%s,freq=%.3f,pkts=%lu,heard=%u\n",
                    NODE_ID, gRadioOk ? "OK" : "ERROR",
                    Config::LORA_FREQUENCY_MHZ,
                    static_cast<unsigned long>(snapshot.packets),
                    snapshot.heardNodes);
    } else if (strcmp(line, "STATUS") == 0) {
      SnifferRuntimeState snapshot;
      portENTER_CRITICAL(&gSnifferStateMux);
      snapshot = gSnifferState;
      portEXIT_CRITICAL(&gSnifferStateMux);
      Serial.printf("STATUS,node=%u,role=%s,radio=%s,err=%s,freq=%.3f,bw=%.0f,sf=%u,protocol=V%u,pkts=%lu,gear_pkts=%lu,heard=%u,last_node=%u,last_seq=%u,uptime_ms=%lu\n",
                    NODE_ID, kSnifferRoleName,
                    gRadioOk ? "OK" : "ERROR", gMesh.lastError(),
                    Config::LORA_FREQUENCY_MHZ, Config::LORA_BANDWIDTH_KHZ,
                    Config::LORA_SPREADING_FACTOR, Protocol::VERSION,
                    static_cast<unsigned long>(snapshot.packets),
                    static_cast<unsigned long>(snapshot.riskGearPackets),
                    snapshot.heardNodes, snapshot.lastNode,
                    snapshot.lastSequence,
                    static_cast<unsigned long>(millis()));
    } else if (strcmp(line, "HEADER") == 0) {
      printSnifferCsvHeader();
    }
    used = 0;
  }
}

static void runSniffer() {
  static bool heardOrigin[256]{};
  processSnifferCommands();
  ReceivedMeshPacket packet;
  while (gMesh.poll(packet)) {
    Protocol::MeshHeader h{};
    memcpy(&h, packet.bytes, sizeof(h));
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::RiskGearSet) &&
        h.origin == Config::GATEWAY_ID &&
        h.payloadLength == sizeof(Protocol::RiskGearSetPayload)) {
      Protocol::RiskGearSetPayload gear{};
      memcpy(&gear, packet.bytes + sizeof(h), sizeof(gear));
      Serial.printf("RISKGEAR_RX,%lu,%u,%u,%u,%u,%.1f,%.1f,%u\n",
                    static_cast<unsigned long>(millis()), gear.targetNode,
                    gear.intervalMs, gear.requestId, h.lastSender,
                    packet.rssi, packet.snr, h.hops);
      portENTER_CRITICAL(&gSnifferStateMux);
      ++gSnifferState.riskGearPackets;
      portEXIT_CRITICAL(&gSnifferStateMux);
      continue;
    }
    if (h.type != static_cast<uint8_t>(Protocol::PacketType::Data) ||
        h.payloadLength != sizeof(Protocol::CompactSensorPayload)) {
      continue;
    }
    Protocol::CompactSensorPayload compact{};
    memcpy(&compact, packet.bytes + sizeof(h), sizeof(compact));
    const uint8_t gear =
        (compact.validMask >> Protocol::REPORT_GEAR_SHIFT) & 0x03;
    compact.validMask &= Protocol::SENSOR_VALID_MASK;
    Protocol::SensorPayload payload{};
    if (!Protocol::decodeSensorPayload(compact, payload)) continue;
    const uint16_t reportInterval = gear < Config::REPORT_INTERVAL_GEAR_COUNT
        ? Config::REPORT_INTERVAL_GEARS_MS[gear]
        : Config::REPORT_INTERVAL_MAX_MS;

    printSnifferCsvRow(h, payload, packet.rssi, packet.snr, reportInterval);
    portENTER_CRITICAL(&gSnifferStateMux);
    ++gSnifferState.packets;
    if (!heardOrigin[h.origin]) {
      heardOrigin[h.origin] = true;
      ++gSnifferState.heardNodes;
    }
    gSnifferState.lastNode = h.origin;
    gSnifferState.lastSequence = h.sequence;
    gSnifferState.lastHops = h.hops;
    gSnifferState.lastRssi = packet.rssi;
    gSnifferState.lastSnr = packet.snr;
    portEXIT_CRITICAL(&gSnifferStateMux);
  }
}

static void snifferDisplayTask(void*) {
  for (;;) {
    SnifferRuntimeState snapshot;
    portENTER_CRITICAL(&gSnifferStateMux);
    snapshot = gSnifferState;
    portEXIT_CRITICAL(&gSnifferStateMux);
    gUi.showSniffer(NODE_ID, snapshot.packets, snapshot.heardNodes,
                    snapshot.lastNode, snapshot.lastSequence,
                    snapshot.lastHops, snapshot.lastRssi, snapshot.lastSnr,
                    gRadioOk);
    vTaskDelay(pdMS_TO_TICKS(Config::EINK_REFRESH_INTERVAL_MS));
  }
}
#endif

void setup() {
  Serial.begin(115200);
  delay(700);
  randomSeed(esp_random());
  gUi.begin();
  gRadioOk = gMesh.begin();
  Serial.printf("E290 HF mesh role start; node=%u freq=%.3f radio=%s (%s) protocol=V%u vibration=%s\n",
                NODE_ID, Config::LORA_FREQUENCY_MHZ,
                 gRadioOk ? "OK" : "ERROR", gMesh.lastError(), Protocol::VERSION,
                 Config::WTVB_LEGACY_FORMAT ? "legacy" : "v2026");
#if defined(APP_NODE_DISTANCE) || defined(APP_NODE_INCLINOMETER) || \
    defined(APP_NODE_ENVIRONMENT) || defined(APP_NODE_TEMPHUM) || defined(APP_NODE_WATER)
  gModbus.begin(Config::RS485_BAUD);
  gPreferences.begin("meshcfg", false);
  const uint16_t savedPeriod = gPreferences.getUShort(
      "period", Config::REPORT_INTERVAL_GEARS_MS[Config::REPORT_INTERVAL_DEFAULT_GEAR]);
  if (validReportInterval(savedPeriod)) {
    gNodeState.reportIntervalMs = savedPeriod;
  }
  xTaskCreatePinnedToCore(sensorTask, "sensor", 8192, nullptr, 2, nullptr, 0);
  xTaskCreatePinnedToCore(nodeDisplayTask, "eink", 8192, nullptr, 1, nullptr, 0);
#elif defined(APP_GATEWAY)
  printCsvHeader();
  xTaskCreatePinnedToCore(gatewayDisplayTask, "eink", 8192, nullptr, 1, nullptr, 0);
#else
  printSnifferCsvHeader();
  xTaskCreatePinnedToCore(snifferDisplayTask, "eink", 8192, nullptr, 1, nullptr, 0);
#endif
}

void loop() {
#if defined(APP_NODE_DISTANCE) || defined(APP_NODE_INCLINOMETER) || \
    defined(APP_NODE_ENVIRONMENT) || defined(APP_NODE_TEMPHUM) || defined(APP_NODE_WATER)
  runNodeRadio();
#elif defined(APP_GATEWAY)
  runGateway();
#else
  runSniffer();
#endif
  delay(2);
}
