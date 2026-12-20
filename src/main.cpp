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
#include "AdaptiveAcquisition.h"
#include "LearningStateStore.h"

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
  Protocol::SamplingStatusPayload sampling{};
  uint32_t sampleRevision = 0;
  bool inspectionPending=false,inspectionAckReady=false;
  Protocol::InspectionSetPayload inspectionRequest{};
  Protocol::InspectionAckPayload inspectionAck{};
  Protocol::InspectionStatusPayload inspection{};
  char vibrationError[32] = "--";
  char auxiliaryError[32] = "--";
  char thirdError[32] = "--";
};
static NodeRuntimeState gNodeState;
// Keep measurement sequence gaps meaningful when adding periodic status packets.
static uint16_t gDataSequence = 0;
static AdaptiveAcquisition gAcquisition(gSensors);
static LearningStateStore gLearningStore;
static portMUX_TYPE gNodeStateMux = portMUX_INITIALIZER_UNLOCKED;
static Preferences gPreferences;

static uint16_t activeReportInterval() {
  portENTER_CRITICAL(&gNodeStateMux);
  uint16_t interval = gNodeState.reportIntervalMs;
  if (gNodeState.inspection.remainingSeconds) {
    if (gNodeState.inspection.sensorMask & Protocol::INSPECTION_MODE_RELAX) {
      // Visual clearance: allow relaxed low-power LoRa reporting (up to 3000 ms).
      interval = std::max<uint16_t>(3000, interval);
    } else if (gNodeState.inspection.demandPercent >= 70) {
      interval = std::min<uint16_t>(500, interval);
    } else {
      interval = std::min<uint16_t>(1000, interval);
    }
  }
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
  gNodeState.reportIntervalMs = config.intervalMs;
  portEXIT_CRITICAL(&gNodeStateMux);
  gPreferences.putUShort("period", config.intervalMs);
  Serial.printf("CONFIG,APPLIED,sampling=node_learning,report=fixed,interval_ms=%u,request=%u\n",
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
  // Sampling belongs exclusively to the node's independent learned controllers.
  sendRiskGearAck(gear.requestId, gear.intervalMs, Protocol::ConfigStatus::Invalid);
}

static void sendInspectionAck(const Protocol::InspectionAckPayload& ack) {
  uint8_t bytes[Config::MAX_PACKET_BYTES]{};
  const uint8_t hop=routeIsValid(millis()) ? gRoute.parent : Config::GATEWAY_ID;
  const size_t n=Protocol::makePacket(bytes,sizeof(bytes),Protocol::PacketType::InspectionAck,
      NODE_ID,hop,++gSequence,Config::MESH_INITIAL_TTL,&ack,sizeof(ack));
  if(n) gRadioOk=gMesh.send(bytes,n);
}

static void queueInspection(const Protocol::InspectionSetPayload& request) {
  Protocol::InspectionAckPayload ack{};ack.requestId=request.requestId;
  ack.sensorMask=request.sensorMask;ack.demandPercent=request.demandPercent;
  ack.status=1;
  if(!Learning::InspectionLease::valid(request.sensorMask,request.demandPercent,request.durationSeconds)) {
    sendInspectionAck(ack);return;
  }
  portENTER_CRITICAL(&gNodeStateMux);
  const bool busy=gNodeState.inspectionPending || gNodeState.inspectionAckReady;
  if(!busy) { gNodeState.inspectionRequest=request;gNodeState.inspectionPending=true; }
  portEXIT_CRITICAL(&gNodeStateMux);
  if(busy) { ack.status=2;sendInspectionAck(ack); }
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
    if(h.type==static_cast<uint8_t>(Protocol::PacketType::InspectionSet) &&
       h.origin==Config::GATEWAY_ID && h.nextHop==Config::BROADCAST_ID &&
       h.payloadLength==sizeof(Protocol::InspectionSetPayload) && markDataNew(h.origin,h.type,h.sequence)) {
      Protocol::InspectionSetPayload request{};memcpy(&request,packet.bytes+sizeof(h),sizeof(request));
      if(h.ttl>0) gMesh.relay(packet,NODE_ID,Config::BROADCAST_ID);
      if(request.targetNode==NODE_ID) queueInspection(request);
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
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::InspectionSet) &&
        h.origin == Config::GATEWAY_ID &&
        h.payloadLength == sizeof(Protocol::InspectionSetPayload)) {
      Protocol::InspectionSetPayload insp{};
      memcpy(&insp, packet.bytes + sizeof(h), sizeof(insp));
      Serial.printf("INSPECT_RX,%lu,%u,%u,%u,%u,%u,%.1f,%.1f,%u\n",
                    static_cast<unsigned long>(millis()), insp.targetNode,
                    insp.durationSeconds, insp.sensorMask, insp.demandPercent,
                    insp.requestId, packet.rssi, packet.snr, h.hops);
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
         h.type != static_cast<uint8_t>(Protocol::PacketType::RiskGearAck) &&
         h.type != static_cast<uint8_t>(Protocol::PacketType::InspectionAck) &&
         h.type != static_cast<uint8_t>(Protocol::PacketType::InspectionStatus) &&
         h.type != static_cast<uint8_t>(Protocol::PacketType::SamplingStatus)) ||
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
      Protocol::PacketType::Data, NODE_ID, nextHop, ++gDataSequence,
      Config::MESH_INITIAL_TTL, &compact, sizeof(compact));
  for (uint8_t i = 0; i < Config::TX_REPEAT_COUNT; ++i) {
    if (length) gRadioOk = gMesh.send(packet, length);
    if (i + 1 < Config::TX_REPEAT_COUNT) {
      delay(Config::TX_REPEAT_GAP_MS + random(0, 80));
    }
  }
}

static void runNode() {
  // Sensor task is the only serial command consumer on sensor-node builds.
  static char modelCommand[32]{};static unsigned modelCommandSize=0;
  static bool discardModelCommand=false;
  while(Serial.available()) {
    const char c=static_cast<char>(Serial.read());
    if(c=='\r') continue;
    if(c=='\n') {
      if(!discardModelCommand && !strcmp(modelCommand,"MODEL SAVE"))
        gLearningStore.save(gAcquisition,NODE_ID,millis(),true);
      modelCommandSize=0;modelCommand[0]=0;discardModelCommand=false;
    } else if(!discardModelCommand && modelCommandSize+1<sizeof(modelCommand)) {
      modelCommand[modelCommandSize++]=c;modelCommand[modelCommandSize]=0;
    } else discardModelCommand=true;
  }
  Protocol::InspectionSetPayload request{};
  portENTER_CRITICAL(&gNodeStateMux);
  const bool pending=gNodeState.inspectionPending;
  if(pending) request=gNodeState.inspectionRequest;
  portEXIT_CRITICAL(&gNodeStateMux);
  if(pending) {
    const bool accepted=gAcquisition.requestInspection(request,millis());
    const auto state=gAcquisition.inspectionStatus(millis());
    Protocol::InspectionAckPayload ack{};ack.requestId=request.requestId;ack.status=accepted ? 0 : 1;
    ack.remainingSeconds=state.remainingSeconds;ack.sensorMask=request.sensorMask;ack.demandPercent=request.demandPercent;
    portENTER_CRITICAL(&gNodeStateMux);
    gNodeState.inspectionAck=ack;gNodeState.inspectionAckReady=true;gNodeState.inspectionPending=false;
    portEXIT_CRITICAL(&gNodeStateMux);
  }
  const auto external=gAcquisition.inspectionStatus(millis());
  portENTER_CRITICAL(&gNodeStateMux);gNodeState.inspection=external;portEXIT_CRITICAL(&gNodeStateMux);
  gLearningStore.save(gAcquisition,NODE_ID,millis());
  if (gAcquisition.tick(millis())) {
    const auto payload = gAcquisition.latest();
    const auto sampling = gAcquisition.status(millis());
    char vibration[32], auxiliary[32], third[32];
    strlcpy(vibration,gAcquisition.error(0),sizeof(vibration));
    const auto kind = static_cast<Protocol::NodeKind>(payload.nodeKind);
    const unsigned aux = kind == Protocol::NodeKind::Inclinometer ? 2 :
        (kind == Protocol::NodeKind::Environment || kind == Protocol::NodeKind::TempHum) ? 3 : 1;
    strlcpy(auxiliary,gAcquisition.error(aux),sizeof(auxiliary));
    strlcpy(third,gAcquisition.error(4),sizeof(third));
    portENTER_CRITICAL(&gNodeStateMux);
    gNodeState.latest = payload;
    gNodeState.sampling = sampling;
    gNodeState.haveSample = true;
    ++gNodeState.sampleRevision;
    strlcpy(gNodeState.vibrationError,vibration,sizeof(gNodeState.vibrationError));
    strlcpy(gNodeState.auxiliaryError,auxiliary,sizeof(gNodeState.auxiliaryError));
    strlcpy(gNodeState.thirdError,third,sizeof(gNodeState.thirdError));
    portEXIT_CRITICAL(&gNodeStateMux);
  }
  delay(2);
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
    gUi.showNode(NODE_ID, configuredNodeKind(), snapshot.latest, gDataSequence,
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
  Protocol::InspectionAckPayload ack{};Protocol::InspectionStatusPayload external{};
  portENTER_CRITICAL(&gNodeStateMux);
  const bool ackReady=gNodeState.inspectionAckReady;
  ack=gNodeState.inspectionAck;gNodeState.inspectionAckReady=false;external=gNodeState.inspection;
  portEXIT_CRITICAL(&gNodeStateMux);
  if(ackReady) sendInspectionAck(ack);
  static uint32_t nextInspectionStatus=0;
  static bool wasExternal=false;
  if(ackReady || (external.remainingSeconds && static_cast<int32_t>(now-nextInspectionStatus)>=0) ||
      (wasExternal && !external.remainingSeconds)) {
    uint8_t bytes[Config::MAX_PACKET_BYTES]{};
    const uint8_t hop=routeIsValid(now) ? gRoute.parent : Config::GATEWAY_ID;
    const size_t n=Protocol::makePacket(bytes,sizeof(bytes),Protocol::PacketType::InspectionStatus,
        NODE_ID,hop,++gSequence,Config::MESH_INITIAL_TTL,&external,sizeof(external));
    if(n) gRadioOk=gMesh.send(bytes,n);
    nextInspectionStatus=now+5000;
  }
  wasExternal=external.remainingSeconds>0;
  const uint16_t period = activeReportInterval();
  if (!initialized) {
    nextReport = now + Config::NODE_STARTUP_DELAY_MS +
                 static_cast<uint32_t>(NODE_SLOT_INDEX) * Config::NODE_SLOT_SPACING_MS;
    scheduledPeriod = period;
    initialized = true;
  } else if (period != scheduledPeriod) {
    scheduledPeriod = period;
    nextReport = now + period;
  }
  static uint32_t nextStatus = 0;
  if (nextStatus == 0) nextStatus = now + Config::SAMPLING_STATUS_INTERVAL_MS +
      NODE_SLOT_INDEX * Config::NODE_SLOT_SPACING_MS;
  if (static_cast<int32_t>(now-nextStatus) >= 0) {
    Protocol::SamplingStatusPayload status{};
    portENTER_CRITICAL(&gNodeStateMux);
    status = gNodeState.sampling;
    portEXIT_CRITICAL(&gNodeStateMux);
    const uint32_t elapsed = now-status.uptimeMs;
    status.uptimeMs = now;
    for (auto& sensor : status.sensors) {
      sensor.ageMs = static_cast<uint16_t>(std::min<uint32_t>(65535,
          static_cast<uint32_t>(sensor.ageMs)+elapsed));
    }
    uint8_t bytes[Config::MAX_PACKET_BYTES]{};
    const uint8_t parent = routeIsValid(now) ? gRoute.parent : Config::GATEWAY_ID;
    const size_t length = Protocol::makePacket(bytes,sizeof(bytes),
        Protocol::PacketType::SamplingStatus,NODE_ID,parent,++gSequence,
        Config::MESH_INITIAL_TTL,&status,sizeof(status));
    if (length) gRadioOk = gMesh.send(bytes,length);
    nextStatus = now+Config::SAMPLING_STATUS_INTERVAL_MS;
  }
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

#if defined(APP_GATEWAY) || defined(APP_SNIFFER)
static void printSamplingStatus(const Protocol::MeshHeader& h,
                                const ReceivedMeshPacket& packet) {
  Protocol::SamplingStatusPayload status{};
  if (!Protocol::decodeSamplingStatus(packet.bytes+sizeof(h),h.payloadLength,status)) return;
  for (uint8_t i=0;i<Protocol::SAMPLING_SENSOR_COUNT;++i) {
    const auto& s = status.sensors[i];
    if (!(s.flags & Protocol::SAMPLE_PRESENT)) continue;
    Serial.printf("SCTRL,%u,%lu,%u,%lu,%u,%u,%u,%u,%u,%u,%u,%u\n",
        h.origin,static_cast<unsigned long>(status.uptimeMs),i,
        static_cast<unsigned long>(s.requestedMilliHz),s.appliedHz,s.pollMs,
        s.ageMs,s.learnedSamples,s.riskPercent,s.flags,status.vibrationMode,status.appliedSettings[i]);
  }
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

static void sendInspection(uint8_t target,uint16_t seconds,uint8_t mask,uint8_t demand,uint16_t id) {
  Protocol::InspectionSetPayload request{target,mask,demand,seconds,id};
  uint8_t packet[Config::MAX_PACKET_BYTES]{};
  const size_t n=Protocol::makePacket(packet,sizeof(packet),Protocol::PacketType::InspectionSet,
      Config::GATEWAY_ID,Config::BROADCAST_ID,++gSequence,Config::MESH_INITIAL_TTL,&request,sizeof(request));
  if(n) gRadioOk=gMesh.send(packet,n);
  Serial.printf("ISENT,%u,%u,%u,%u,%u\n",target,id,seconds,mask,demand);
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
    unsigned node = 0, mode = 0, interval = 0, request = 0, mask=0, demand=0;
    int consumed=0;
    if(sscanf(line,"INSPECT,%u,%u,%u,%u,%u%n",&node,&interval,&mask,&demand,&request,&consumed)==5 &&
       line[consumed]=='\0' && node>=1 && node<=Config::EXPECTED_SENSOR_NODE_COUNT &&
       interval<=120 && (mask & Protocol::INSPECTION_SENSOR_BITS) &&
       !(mask & ~(Protocol::INSPECTION_SENSOR_BITS | Protocol::INSPECTION_MODE_RELAX)) &&
       demand>=1 && demand<=100 && request<=65535) {
      sendInspection(node,interval,mask,demand,request);
    } else if (sscanf(line, "CFG,%u,%u,%u,%u", &node, &mode, &interval, &request) == 4 &&
        node >= 1 && node <= Config::EXPECTED_SENSOR_NODE_COUNT &&
        mode <= static_cast<unsigned>(Protocol::ReportMode::Fixed) &&
        validReportInterval(static_cast<uint16_t>(interval))) {
      sendNodeConfig(static_cast<uint8_t>(node),
                     static_cast<Protocol::ReportMode>(mode),
                     static_cast<uint16_t>(interval),
                     static_cast<uint16_t>(request));
    } else if (strncmp(line, "GEAR,", 5) == 0) {
      Serial.println("GEARERROR,node_sampling_is_autonomous");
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
    if(h.type==static_cast<uint8_t>(Protocol::PacketType::InspectionAck) &&
       h.origin>=1 && h.origin<=15 && h.payloadLength==sizeof(Protocol::InspectionAckPayload) &&
       markGatewayDataNew(h.origin,h.type,h.sequence)) {
      Protocol::InspectionAckPayload a{};memcpy(&a,packet.bytes+sizeof(h),sizeof(a));
      Serial.printf("IACK,%u,%u,%u,%u,%u,%u\n",h.origin,a.requestId,a.status,a.remainingSeconds,a.sensorMask,a.demandPercent);
      continue;
    }
    if(h.type==static_cast<uint8_t>(Protocol::PacketType::InspectionStatus) &&
       h.origin>=1 && h.origin<=15 && h.payloadLength==sizeof(Protocol::InspectionStatusPayload) &&
       markGatewayDataNew(h.origin,h.type,h.sequence)) {
      Protocol::InspectionStatusPayload a{};memcpy(&a,packet.bytes+sizeof(h),sizeof(a));
      Serial.printf("ISTATE,%u,%lu,%u,%u,%u,%u\n",h.origin,static_cast<unsigned long>(a.uptimeMs),a.requestId,a.remainingSeconds,a.sensorMask,a.demandPercent);
      continue;
    }
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::SamplingStatus) &&
        (h.payloadLength == sizeof(Protocol::SamplingStatusPayload) ||
         h.payloadLength == Protocol::SAMPLING_STATUS_V1_SIZE) &&
        markGatewayDataNew(h.origin,h.type,h.sequence)) {
      printSamplingStatus(h,packet);
      continue;
    }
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
    if (h.type == static_cast<uint8_t>(Protocol::PacketType::SamplingStatus) &&
        (h.payloadLength == sizeof(Protocol::SamplingStatusPayload) ||
         h.payloadLength == Protocol::SAMPLING_STATUS_V1_SIZE)) {
      printSamplingStatus(h,packet);
      continue;
    }

    if (h.type == static_cast<uint8_t>(Protocol::PacketType::InspectionSet) &&
        h.origin == Config::GATEWAY_ID &&
        h.payloadLength == sizeof(Protocol::InspectionSetPayload)) {
      Protocol::InspectionSetPayload insp{};
      memcpy(&insp, packet.bytes + sizeof(h), sizeof(insp));
      Serial.printf("INSPECT_RX,%lu,%u,%u,%u,%u,%u,%.1f,%.1f,%u\n",
                    static_cast<unsigned long>(millis()), insp.targetNode,
                    insp.durationSeconds, insp.sensorMask, insp.demandPercent,
                    insp.requestId, packet.rssi, packet.snr, h.hops);
      continue;
    }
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
  gAcquisition.begin(configuredNodeKind(),millis()+Config::NODE_STARTUP_DELAY_MS+
      NODE_SLOT_INDEX*Config::NODE_SLOT_SPACING_MS);
  gLearningStore.load(gAcquisition,NODE_ID);
  gPreferences.begin("meshcfg", false);
  const uint16_t savedPeriod = gPreferences.getUShort(
      "period", Config::REPORT_INTERVAL_GEARS_MS[Config::REPORT_INTERVAL_DEFAULT_GEAR]);
  if (validReportInterval(savedPeriod)) {
    gNodeState.reportIntervalMs = savedPeriod;
  }
  xTaskCreatePinnedToCore(sensorTask, "sensor", 12288, nullptr, 2, nullptr, 0);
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
