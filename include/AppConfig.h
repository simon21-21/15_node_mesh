#pragma once
#include <Arduino.h>

#ifndef NODE_ID
#define NODE_ID 1
#endif

#ifndef NODE_SLOT_INDEX
#define NODE_SLOT_INDEX 0
#endif

#ifndef RF_PROFILE_APPROVED
#define RF_PROFILE_APPROVED 1
#endif

#ifndef LORA_FREQ_MHZ
#define LORA_FREQ_MHZ 923.0f
#endif

#ifndef RF_TX_POWER_DBM
#define RF_TX_POWER_DBM 13
#endif

// WTVB01 V260508 / WTVB02 V260406: velocity 0.01 mm/s, frequency 0.1 Hz.
// Override ONLY for an individually verified old sensor with integer units.
#ifndef WTVB_LEGACY_UNITS
#define WTVB_LEGACY_UNITS 0
#endif

// These may be overridden per PlatformIO environment with -D... build flags.
#ifndef SENSOR_SAMPLE_MIN_MS
#define SENSOR_SAMPLE_MIN_MS 500
#endif
#ifndef SENSOR_SAMPLE_DEFAULT_MS
#define SENSOR_SAMPLE_DEFAULT_MS 1000
#endif
#ifndef SENSOR_SAMPLE_MAX_MS
#define SENSOR_SAMPLE_MAX_MS 3000
#endif
#ifndef SENSOR_REPORT_MIN_MS
#define SENSOR_REPORT_MIN_MS 500
#endif
#ifndef SENSOR_REPORT_DEFAULT_MS
#define SENSOR_REPORT_DEFAULT_MS 1000
#endif
#ifndef SENSOR_REPORT_MAX_MS
#define SENSOR_REPORT_MAX_MS 3000
#endif

namespace Config {
constexpr bool WTVB_LEGACY_FORMAT = WTVB_LEGACY_UNITS != 0;
constexpr uint32_t WTVB_RANGE_REFRESH_MS = 30000;
constexpr uint16_t MESH_NETWORK_ID = 0x62A1;
constexpr uint8_t GATEWAY_ID = 240;
constexpr uint8_t BROADCAST_ID = 0xFF;
constexpr uint8_t EXPECTED_SENSOR_NODE_COUNT = 15;

// Default radio profile for the HT-VME290-HF test network.
// All nodes and the gateway must use exactly the same parameters.
constexpr float LORA_FREQUENCY_MHZ = LORA_FREQ_MHZ;
constexpr float LORA_BANDWIDTH_KHZ = 500.0f;
constexpr uint8_t LORA_SPREADING_FACTOR = 7;
constexpr uint8_t LORA_CODING_RATE = 5;       // 4/5
constexpr uint8_t LORA_SYNC_WORD = 0x12;      // private LoRa sync word
constexpr int8_t LORA_TX_POWER_DBM = RF_TX_POWER_DBM;
constexpr uint16_t LORA_PREAMBLE = 8;
constexpr float LORA_TCXO_VOLTAGE = 1.8f;

// Route-aware tree mesh. Gateway beacons build a parent route; data is relayed
// only by the selected next hop instead of being flooded by all sensor nodes.
constexpr uint8_t MESH_INITIAL_TTL = 4;
constexpr uint32_t MESH_BEACON_INTERVAL_MS = 60000;
constexpr uint32_t ROUTE_TIMEOUT_MS = 180000;
constexpr uint8_t MAX_ROUTE_HOPS = 4;
constexpr uint16_t RELAY_JITTER_MIN_MS = 8;
constexpr uint16_t RELAY_JITTER_MAX_MS = 35;

// Acquisition adapts independently among 0.5/1/3 s. Reporting always stays at
// the dashboard-selected fixed period. Sensor I/O, radio, and E-Ink run in
// separate tasks so slow Modbus/display operations do not shift radio deadlines.
constexpr uint32_t SAMPLE_INTERVAL_MIN_MS = SENSOR_SAMPLE_MIN_MS;
constexpr uint32_t SAMPLE_INTERVAL_DEFAULT_MS = SENSOR_SAMPLE_DEFAULT_MS;
constexpr uint32_t SAMPLE_INTERVAL_MAX_MS = SENSOR_SAMPLE_MAX_MS;
constexpr uint32_t REPORT_INTERVAL_MIN_MS = SENSOR_REPORT_MIN_MS;
constexpr uint32_t REPORT_INTERVAL_DEFAULT_MS = SENSOR_REPORT_DEFAULT_MS;
constexpr uint32_t REPORT_INTERVAL_MAX_MS = SENSOR_REPORT_MAX_MS;
constexpr uint8_t ADAPTIVE_STABLE_SAMPLES = 3;
constexpr uint32_t REPORT_INTERVAL_GEARS_MS[] = {500, 1000, 3000};
constexpr uint8_t REPORT_INTERVAL_GEAR_COUNT =
    sizeof(REPORT_INTERVAL_GEARS_MS) / sizeof(REPORT_INTERVAL_GEARS_MS[0]);
constexpr uint8_t REPORT_INTERVAL_DEFAULT_GEAR = 1;

// Significant-change thresholds used to select the fast rate.
constexpr float CHANGE_ACCELERATION_G = 0.02f;
constexpr float CHANGE_VELOCITY_MM_S = 0.5f;
constexpr float CHANGE_DISPLACEMENT_UM = 5.0f;
constexpr float CHANGE_FREQUENCY_HZ = 0.5f;
constexpr float CHANGE_SENSOR_TEMP_C = 0.3f;
constexpr float CHANGE_DISTANCE_MM = 10.0f;
constexpr float CHANGE_ANGLE_DEG = 0.2f;
constexpr float CHANGE_AMBIENT_TEMP_C = 0.3f;
constexpr float CHANGE_HUMIDITY_PCT = 1.0f;

constexpr uint32_t NODE_STARTUP_DELAY_MS = 250;
constexpr uint32_t NODE_SLOT_SPACING_MS = 32;
constexpr uint32_t EINK_REFRESH_INTERVAL_MS = 30000;
constexpr uint8_t TX_REPEAT_COUNT = 1;
constexpr uint16_t TX_REPEAT_GAP_MS = 180;

// All devices sharing one RS485 pair MUST use the same baud/framing.
constexpr uint32_t RS485_BAUD = 9600;
constexpr uint32_t MODBUS_TIMEOUT_MS = 500;
// Allow the previous slave and the automatic-direction converter to fully release
// the shared bus before addressing another slave.
constexpr uint32_t MODBUS_INTER_SENSOR_GAP_MS = 40;
constexpr uint8_t SGF_READ_ATTEMPTS = 2;
constexpr uint32_t SGF_RETRY_DELAY_MS = 80;

// FST100-2001 manual recommends master polling/response timing >= 200 ms.
// Use a longer quiet gap on the three-sensor environment nodes.
constexpr uint32_t ENV_MODBUS_INTER_SENSOR_GAP_MS = 220;
constexpr uint8_t ENV_SENSOR_READ_ATTEMPTS = 2;
constexpr uint32_t ENV_RETRY_DELAY_MS = 100;

// true: automatic-direction RS485-TTL module, only RXD/TXD/GND are connected.
// false: ordinary MAX485/MAX3485 module; DE and /RE must be tied together and
// connected to Pins::RS485_DE_RE.
constexpr bool RS485_AUTO_DIRECTION = true;

// Each sensor node has its own local RS485 bus, so these addresses may be reused
// on different nodes. They only need to be unique within one node.
constexpr uint8_t WTVB_ADDRESS = 0x50;
// WXF water nodes use WTVB02. Its configured Modbus address is also 0x50,
// but the separate name makes the hardware mapping explicit.
constexpr uint8_t WTVB02_ADDRESS = 0x50;
constexpr uint8_t SGF_ADDRESS = 0x01;
// On vibration + HWT901B-485 nodes, change HWT901B from 0x50 to 0x51 because
// the WTVB vibration sensor already uses 0x50.
constexpr uint8_t HWT901B_ADDRESS = 0x51;

// Environment nodes (IDs 7..9) and temp/humidity nodes (IDs 10..12).
// FST100-2001 temperature/humidity factory default: address 1, 9600 8N1.
constexpr uint8_t FST100_2001_ADDRESS = 0x01;
// FST100-2113A water-leak factory default: address 123 (0x7B), 9600 8N1.
constexpr uint8_t FST100_2113A_ADDRESS = 0x7B;

constexpr uint8_t MAX_PACKET_BYTES = 220;

static_assert(SAMPLE_INTERVAL_MIN_MS <= SAMPLE_INTERVAL_DEFAULT_MS &&
              SAMPLE_INTERVAL_DEFAULT_MS <= SAMPLE_INTERVAL_MAX_MS,
              "invalid adaptive sample interval ordering");
static_assert(REPORT_INTERVAL_MIN_MS <= REPORT_INTERVAL_DEFAULT_MS &&
              REPORT_INTERVAL_DEFAULT_MS <= REPORT_INTERVAL_MAX_MS,
              "invalid adaptive report interval ordering");
static_assert(SAMPLE_INTERVAL_MAX_MS <= 3000,
              "sampling must occur at least once every 3 seconds");
static_assert(REPORT_INTERVAL_MAX_MS <= 3000,
              "reporting must occur at least once every 3 seconds");
static_assert(REPORT_INTERVAL_GEARS_MS[0] >= SAMPLE_INTERVAL_MIN_MS &&
                  REPORT_INTERVAL_GEARS_MS[0] <= SAMPLE_INTERVAL_MAX_MS &&
                  REPORT_INTERVAL_GEARS_MS[1] >= SAMPLE_INTERVAL_MIN_MS &&
                  REPORT_INTERVAL_GEARS_MS[1] <= SAMPLE_INTERVAL_MAX_MS &&
                  REPORT_INTERVAL_GEARS_MS[2] >= SAMPLE_INTERVAL_MIN_MS &&
                  REPORT_INTERVAL_GEARS_MS[2] <= SAMPLE_INTERVAL_MAX_MS,
              "every report gear must stay inside the sampling safety range");
static_assert(REPORT_INTERVAL_GEARS_MS[0] >= REPORT_INTERVAL_MIN_MS &&
                  REPORT_INTERVAL_GEARS_MS[0] <= REPORT_INTERVAL_MAX_MS &&
                  REPORT_INTERVAL_GEARS_MS[1] >= REPORT_INTERVAL_MIN_MS &&
                  REPORT_INTERVAL_GEARS_MS[1] <= REPORT_INTERVAL_MAX_MS &&
                  REPORT_INTERVAL_GEARS_MS[2] >= REPORT_INTERVAL_MIN_MS &&
                  REPORT_INTERVAL_GEARS_MS[2] <= REPORT_INTERVAL_MAX_MS,
              "every report gear must stay inside the reporting safety range");
static_assert(NODE_STARTUP_DELAY_MS +
                  (EXPECTED_SENSOR_NODE_COUNT - 1) * NODE_SLOT_SPACING_MS <=
              SAMPLE_INTERVAL_MAX_MS,
              "all node startup slots must fit inside the 3-second window");
}
