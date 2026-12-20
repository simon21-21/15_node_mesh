#pragma once
#include <cstddef>
#include <Arduino.h>
#include <cmath>
#include <cstring>
#include "AppConfig.h"

namespace Protocol {
constexpr uint32_t MAGIC = 0x3448534DUL; // "MSH4" little-endian
constexpr uint8_t VERSION = 4;

enum class PacketType : uint8_t {
  Data = 1,
  Beacon = 2,
  ConfigSet = 3,
  ConfigAck = 4,
  RiskGearSet = 5,
  RiskGearAck = 6,
  SamplingStatus = 7,
  InspectionSet = 8, InspectionAck = 9, InspectionStatus = 10
};
// Adaptive remains reserved in the wire format so older configuration packets
// can be rejected explicitly. ConfigSet accepts fixed reporting; RiskGearSet
// is retained only for explicit rejection. InspectionSet is a bounded external hint.
enum class ReportMode : uint8_t { Adaptive = 0, Fixed = 1 };
enum class ConfigStatus : uint8_t { Applied = 0, Invalid = 1 };
enum class NodeKind : uint8_t {
  Distance = 1,
  Inclinometer = 2,
  Gateway = 3,
  Environment = 4,
  TempHum = 5,
  Water = 6
};

enum ValidBits : uint8_t {
  VALID_VIBRATION = 1 << 0,
  VALID_DISTANCE = 1 << 1,
  VALID_INCLINATION = 1 << 2,
  VALID_ENV_TEMPERATURE = 1 << 3,
  VALID_ENV_HUMIDITY = 1 << 4,
  VALID_WATER_LEAK = 1 << 5
};
constexpr uint8_t SENSOR_VALID_MASK = 0x3F;
constexpr uint8_t REPORT_GEAR_SHIFT = 6;
constexpr uint8_t NODE_KIND_MASK = 0x7F;
constexpr uint8_t WIRE_DISPLACEMENT_CENTI_UM = 0x80;
constexpr uint16_t PAYLOAD_DISPLACEMENT_CENTI_UM = 1 << 0;

#pragma pack(push, 1)
struct MeshHeader {
  uint32_t magic;
  uint16_t networkId;
  uint8_t version;
  uint8_t type;
  uint8_t origin;
  uint8_t lastSender;
  uint8_t nextHop;
  uint16_t sequence;
  uint8_t ttl;
  uint8_t hops;
  uint8_t payloadLength;
};

struct SensorPayload {
  uint8_t nodeKind;
  uint8_t validMask;
  uint16_t reserved; // PAYLOAD_DISPLACEMENT_CENTI_UM if WTVB02 DRM=2
  uint32_t uptimeMs;
  float accelerationG[3];
  float velocityMmS[3];
  float displacementUm[3];
  float frequencyHz[3];
  float sensorTemperatureC;
  float distanceMm;
  // For Inclinometer nodes these are Roll/Pitch/Yaw.
  // For Environment and TempHum nodes the exact same on-air bytes are reused as:
  //   rollDeg  -> ambient temperature C
  //   pitchDeg -> relative humidity %RH
  //   yawDeg   -> FST100-2113A raw leak state (0 or 1)
  // Water nodes reuse yawDeg for the FST100-2113A raw leak state. This canonical
  // in-memory shape keeps every existing CSV/UI field; protocol v4 converts it
  // to CompactSensorPayload only while the packet is on air.
  float rollDeg;
  float pitchDeg;
  float yawDeg;
};

// Wire representation. Values use the native resolution of their source
// Modbus registers, so this halves airtime without discarding sensor precision.
struct CompactSensorPayload {
  uint8_t nodeKind; // low 7 bits: kind; bit 7: displacement in 0.01 um
  uint8_t validMask;
  uint32_t uptimeMs;
  int16_t accelerationRaw[3];     // accelerationG * 2048
  uint16_t velocityCentiMmS[3];
  uint16_t displacementRaw[3]; // 1 um or 0.01 um, selected by nodeKind bit 7
  uint16_t frequencyDeciHz[3];
  int16_t sensorTemperatureCenti;
  uint8_t auxiliary[6];
};

struct BeaconPayload {
  uint32_t gatewayUptimeMs;
};

struct ConfigSetPayload {
  uint8_t targetNode;
  uint8_t reportMode;
  uint16_t intervalMs;
  uint16_t requestId;
};

struct ConfigAckPayload {
  uint16_t requestId;
  uint8_t reportMode;
  uint8_t status;
  uint16_t intervalMs;
};

// Legacy server-selected gear payloads retained only to reject older senders
// explicitly. Acquisition is now exclusively controlled by node-local models.
struct RiskGearSetPayload {
  uint8_t targetNode;
  uint16_t intervalMs;
  uint16_t requestId;
};

struct RiskGearAckPayload {
  uint16_t requestId;
  uint8_t status;
  uint16_t intervalMs;
};

// Temporary visual-inspection lease. No calibration or model state on wire.
// sensorMask bits 0..2: vibration(1), distance(2), tilt(4) (only present devices).
// sensorMask bit 7 (0x80): 0 = Boost (defect confirmed, lower bound on demand),
//                          1 = Relax (visually clear, safety-bounded upper cap on demand).
constexpr uint8_t INSPECTION_SENSOR_BITS = 0x07;
constexpr uint8_t INSPECTION_MODE_RELAX = 0x80;
struct InspectionSetPayload {
  uint8_t targetNode;
  uint8_t sensorMask; // bits 0..2: sensor mask; bit 7: 0=Boost, 1=Relax
  uint8_t demandPercent;
  uint16_t durationSeconds; // 0=release, 1..120=volatile lease
  uint16_t requestId;
};
struct InspectionAckPayload {
  uint16_t requestId;
  uint8_t status; // 0=accepted lease, 1=invalid, 2=busy; actual settings via SCTRL
  uint16_t remainingSeconds;
  uint8_t sensorMask;
  uint8_t demandPercent;
};
struct InspectionStatusPayload {
  uint32_t uptimeMs;
  uint16_t requestId;
  uint16_t remainingSeconds;
  uint8_t sensorMask;
  uint8_t demandPercent;
};

enum SamplingFlags : uint8_t {
  SAMPLE_PRESENT = 1, SAMPLE_TRAINED = 2, SAMPLE_INTERNAL = 4,
  SAMPLE_CONFIG_VERIFIED = 8, SAMPLE_FAULT = 16, SAMPLE_BAND_LIMITED = 32,
  SAMPLE_SETTLING = 64, SAMPLE_MEASUREMENT_MODE = 128,
  // Bit 128 is interpreted by sensor id: SGF mode (1), tilt filter (2).
  SAMPLE_FILTER_BANDWIDTH = 128
};
constexpr uint8_t SAMPLING_SENSOR_COUNT = 5; // vibration,distance,tilt,T/H,leak
constexpr uint8_t SAMPLING_SETTING_FIXED_POLL = 254; // T/H and leak, no learner
struct SensorSamplingState {
  uint32_t requestedMilliHz;
  uint16_t appliedHz; // internal rate only; 0 means unknown/not configurable
  uint16_t pollMs;
  uint16_t ageMs; // 65535 = no valid sample or older than 65 s
  uint16_t learnedSamples;
  uint8_t riskPercent; // novelty score; NOT a calibrated danger probability
  uint8_t flags;
};
struct SamplingStatusPayload {
  uint32_t uptimeMs;
  uint8_t vibrationMode; // WTVB02 MODE, 255 unknown
  SensorSamplingState sensors[SAMPLING_SENSOR_COUNT];
  // Appended to the original 75-byte status prefix. Not an Hz value:
  // WTVB02 SR code, SGF mode, or HWT BANDWIDTH code (sensor 2);
  // 254 fixed polling, 255 unverified/unavailable. appliedHz remains internal SR.
  uint8_t appliedSettings[SAMPLING_SENSOR_COUNT];
};
#pragma pack(pop)
constexpr size_t SAMPLING_STATUS_V1_SIZE = 75;
static_assert(sizeof(SamplingStatusPayload) == 80, "sampling status wire size changed");
static_assert(offsetof(SamplingStatusPayload,appliedSettings) == SAMPLING_STATUS_V1_SIZE,
              "preserve legacy sampling status prefix");

inline bool decodeSamplingStatus(const uint8_t* bytes,size_t length,SamplingStatusPayload& out) {
  if (!bytes || (length != SAMPLING_STATUS_V1_SIZE && length != sizeof(out))) return false;
  out = {};
  memset(out.appliedSettings,255,sizeof(out.appliedSettings));
  memcpy(&out,bytes,length);
  return true;
}

static_assert(sizeof(CompactSensorPayload) == 38,
              "unexpected compact sensor payload size");
static_assert(sizeof(MeshHeader) + sizeof(CompactSensorPayload) <= Config::MAX_PACKET_BYTES,
              "Mesh data packet exceeds configured packet buffer");

inline int16_t clampI16(long value) {
  if (value < -32768L) return -32768;
  if (value > 32767L) return 32767;
  return static_cast<int16_t>(value);
}

inline uint16_t quantizeU16(float value, float scale) {
  if (!std::isfinite(value) || value <= 0.0f) return 0;
  const float raw = value * scale;
  if (raw >= 65535.0f) return UINT16_MAX;
  return static_cast<uint16_t>(lroundf(raw));
}

inline uint32_t clampU32(float value) {
  if (!(value > 0.0f)) return 0;
  if (static_cast<double>(value) >= 4294967295.0) return UINT32_MAX;
  return static_cast<uint32_t>(value + 0.5f);
}

inline void putU16(uint8_t* out, uint16_t value) { memcpy(out, &value, sizeof(value)); }
inline void putU32(uint8_t* out, uint32_t value) { memcpy(out, &value, sizeof(value)); }
inline uint16_t getU16(const uint8_t* in) { uint16_t v; memcpy(&v, in, sizeof(v)); return v; }
inline uint32_t getU32(const uint8_t* in) { uint32_t v; memcpy(&v, in, sizeof(v)); return v; }

inline CompactSensorPayload encodeSensorPayload(const SensorPayload& source) {
  CompactSensorPayload out{};
  const bool displacementCentiUm =
      (source.reserved & PAYLOAD_DISPLACEMENT_CENTI_UM) != 0;
  out.nodeKind = static_cast<uint8_t>((source.nodeKind & NODE_KIND_MASK) |
      (displacementCentiUm ? WIRE_DISPLACEMENT_CENTI_UM : 0));
  out.validMask = source.validMask;
  out.uptimeMs = source.uptimeMs;
  for (uint8_t i = 0; i < 3; ++i) {
    out.accelerationRaw[i] = clampI16(lroundf(source.accelerationG[i] * 2048.0f));
    out.velocityCentiMmS[i] = quantizeU16(source.velocityMmS[i], 100.0f);
    out.displacementRaw[i] = quantizeU16(source.displacementUm[i],
                                        displacementCentiUm ? 100.0f : 1.0f);
    out.frequencyDeciHz[i] = quantizeU16(source.frequencyHz[i], 10.0f);
  }
  out.sensorTemperatureCenti = clampI16(lroundf(source.sensorTemperatureC * 100.0f));
  const NodeKind kind = static_cast<NodeKind>(source.nodeKind);
  if (kind == NodeKind::Distance) {
    putU32(out.auxiliary, clampU32(source.distanceMm));
  } else if (kind == NodeKind::Inclinometer) {
    for (uint8_t i = 0; i < 3; ++i) {
      const float angle = i == 0 ? source.rollDeg : i == 1 ? source.pitchDeg : source.yawDeg;
      putU16(out.auxiliary + i * 2,
             static_cast<uint16_t>(clampI16(lroundf(angle * 32768.0f / 180.0f))));
    }
  } else if (kind == NodeKind::Environment || kind == NodeKind::TempHum) {
    putU16(out.auxiliary, static_cast<uint16_t>(clampI16(lroundf(source.rollDeg * 10.0f))));
    putU16(out.auxiliary + 2, static_cast<uint16_t>(lroundf(source.pitchDeg * 10.0f)));
    if (kind == NodeKind::Environment) putU16(out.auxiliary + 4, static_cast<uint16_t>(source.yawDeg));
  } else if (kind == NodeKind::Water) {
    putU32(out.auxiliary, clampU32(source.distanceMm));
    putU16(out.auxiliary + 4, static_cast<uint16_t>(source.yawDeg));
  }
  return out;
}

inline bool decodeSensorPayload(const CompactSensorPayload& source,
                                SensorPayload& out) {
  out = {};
  out.nodeKind = source.nodeKind & NODE_KIND_MASK;
  const bool displacementCentiUm =
      (source.nodeKind & WIRE_DISPLACEMENT_CENTI_UM) != 0;
  out.reserved = displacementCentiUm ? PAYLOAD_DISPLACEMENT_CENTI_UM : 0;
  out.validMask = source.validMask;
  out.uptimeMs = source.uptimeMs;
  for (uint8_t i = 0; i < 3; ++i) {
    out.accelerationG[i] = source.accelerationRaw[i] / 2048.0f;
    out.velocityMmS[i] = source.velocityCentiMmS[i] / 100.0f;
    out.displacementUm[i] = source.displacementRaw[i] /
                           (displacementCentiUm ? 100.0f : 1.0f);
    out.frequencyHz[i] = source.frequencyDeciHz[i] / 10.0f;
  }
  out.sensorTemperatureC = source.sensorTemperatureCenti / 100.0f;
  const NodeKind kind = static_cast<NodeKind>(out.nodeKind);
  if (kind == NodeKind::Distance) {
    out.distanceMm = static_cast<float>(getU32(source.auxiliary));
  } else if (kind == NodeKind::Inclinometer) {
    out.rollDeg = static_cast<int16_t>(getU16(source.auxiliary)) / 32768.0f * 180.0f;
    out.pitchDeg = static_cast<int16_t>(getU16(source.auxiliary + 2)) / 32768.0f * 180.0f;
    out.yawDeg = static_cast<int16_t>(getU16(source.auxiliary + 4)) / 32768.0f * 180.0f;
  } else if (kind == NodeKind::Environment || kind == NodeKind::TempHum) {
    out.rollDeg = static_cast<int16_t>(getU16(source.auxiliary)) / 10.0f;
    out.pitchDeg = getU16(source.auxiliary + 2) / 10.0f;
    if (kind == NodeKind::Environment) out.yawDeg = getU16(source.auxiliary + 4);
  } else if (kind == NodeKind::Water) {
    out.distanceMm = static_cast<float>(getU32(source.auxiliary));
    out.yawDeg = getU16(source.auxiliary + 4);
  } else {
    return false;
  }
  return true;
}

inline size_t makePacket(uint8_t* out, size_t capacity, PacketType type,
                         uint8_t origin, uint8_t nextHop, uint16_t sequence,
                         uint8_t ttl, const void* payload, uint8_t payloadLength) {
  const size_t total = sizeof(MeshHeader) + payloadLength;
  if (!out || total > capacity) return 0;
  MeshHeader header{};
  header.magic = MAGIC;
  header.networkId = Config::MESH_NETWORK_ID;
  header.version = VERSION;
  header.type = static_cast<uint8_t>(type);
  header.origin = origin;
  header.lastSender = origin;
  header.nextHop = nextHop;
  header.sequence = sequence;
  header.ttl = ttl;
  header.hops = 0;
  header.payloadLength = payloadLength;
  memcpy(out, &header, sizeof(header));
  if (payloadLength && payload) memcpy(out + sizeof(header), payload, payloadLength);
  return total;
}

inline bool validate(const uint8_t* bytes, size_t length) {
  if (!bytes || length < sizeof(MeshHeader)) return false;
  MeshHeader h{};
  memcpy(&h, bytes, sizeof(h));
  return h.magic == MAGIC && h.networkId == Config::MESH_NETWORK_ID &&
         h.version == VERSION &&
         length == sizeof(MeshHeader) + h.payloadLength;
}
}
