#include "MeshRadio.h"
#include <cstring>

static SPIClass gLoRaSpi(FSPI);
static SX1262 gRadio = new Module(Pins::LORA_NSS, Pins::LORA_DIO1, Pins::LORA_RST,
                                  Pins::LORA_BUSY, gLoRaSpi,
                                  SPISettings(8000000, MSBFIRST, SPI_MODE0));
static volatile bool gRadioIrq = false;

MeshRadio::MeshRadio() = default;

void MeshRadio::onDio1() { gRadioIrq = true; }

void MeshRadio::setError(const char* text) { strlcpy(lastError_, text, sizeof(lastError_)); }

bool MeshRadio::begin() {
  gLoRaSpi.begin(Pins::LORA_SCK, Pins::LORA_MISO, Pins::LORA_MOSI, Pins::LORA_NSS);
  int16_t state = gRadio.begin(Config::LORA_FREQUENCY_MHZ,
                               Config::LORA_BANDWIDTH_KHZ,
                               Config::LORA_SPREADING_FACTOR,
                               Config::LORA_CODING_RATE,
                               Config::LORA_SYNC_WORD,
                               Config::LORA_TX_POWER_DBM,
                               Config::LORA_PREAMBLE,
                               Config::LORA_TCXO_VOLTAGE);
  if (state != RADIOLIB_ERR_NONE) {
    snprintf(lastError_, sizeof(lastError_), "radio.begin=%d", state);
    return false;
  }
  gRadio.setDio2AsRfSwitch(true);
  gRadio.setCurrentLimit(140.0f);
  gRadio.setCRC(true);
  gRadio.setDio1Action(onDio1);
  state = gRadio.startReceive();
  if (state != RADIOLIB_ERR_NONE) {
    snprintf(lastError_, sizeof(lastError_), "startReceive=%d", state);
    return false;
  }
  setError("OK");
  return true;
}

bool MeshRadio::send(uint8_t* packet, size_t length) {
  if (!packet || length == 0 || length > Config::MAX_PACKET_BYTES) return false;
  gRadio.clearDio1Action();
  const int16_t state = gRadio.transmit(packet, length);
  gRadio.setDio1Action(onDio1);
  gRadioIrq = false;
  const int16_t rxState = gRadio.startReceive();
  if (state != RADIOLIB_ERR_NONE) {
    snprintf(lastError_, sizeof(lastError_), "transmit=%d", state);
    return false;
  }
  if (rxState != RADIOLIB_ERR_NONE) {
    snprintf(lastError_, sizeof(lastError_), "rx restart=%d", rxState);
    return false;
  }
  setError("OK");
  return true;
}

bool MeshRadio::markNew(const Protocol::MeshHeader& h) {
  for (const SeenKey& key : seen_) {
    if (key.origin == h.origin && key.type == h.type &&
        key.lastSender == h.lastSender && key.hops == h.hops &&
        key.sequence == h.sequence) {
      return false;
    }
  }
  SeenKey& slot = seen_[seenCursor_];
  slot.origin = h.origin;
  slot.type = h.type;
  slot.lastSender = h.lastSender;
  slot.hops = h.hops;
  slot.sequence = h.sequence;
  seenCursor_ = (seenCursor_ + 1) % SEEN_CACHE_SIZE;
  return true;
}

bool MeshRadio::poll(ReceivedMeshPacket& packet) {
  if (!gRadioIrq) return false;
  gRadioIrq = false;
  const size_t length = gRadio.getPacketLength();
  if (length == 0 || length > sizeof(packet.bytes)) {
    gRadio.startReceive();
    setError("invalid packet length");
    return false;
  }
  const int16_t state = gRadio.readData(packet.bytes, length);
  packet.rssi = gRadio.getRSSI();
  packet.snr = gRadio.getSNR();
  gRadio.startReceive();
  // A valid header is not enough: corrupted sensor bytes can look plausible.
  if (state != RADIOLIB_ERR_NONE) {
    snprintf(lastError_, sizeof(lastError_), "readData=%d", state);
    return false;
  }
  packet.length = length;
  if (!Protocol::validate(packet.bytes, packet.length)) {
    setError("foreign/invalid mesh packet");
    return false;
  }
  Protocol::MeshHeader h{};
  memcpy(&h, packet.bytes, sizeof(h));
  if (!markNew(h)) return false;
  setError("OK");
  return true;
}

bool MeshRadio::shouldRelay(const ReceivedMeshPacket& packet) const {
  if (!Protocol::validate(packet.bytes, packet.length)) return false;
  Protocol::MeshHeader h{};
  memcpy(&h, packet.bytes, sizeof(h));
  return h.ttl > 0 && h.hops < Config::MAX_ROUTE_HOPS;
}

bool MeshRadio::relay(ReceivedMeshPacket& packet, uint8_t thisNodeId, uint8_t nextHop) {
  if (!shouldRelay(packet)) return false;
  Protocol::MeshHeader h{};
  memcpy(&h, packet.bytes, sizeof(h));
  if (h.origin == thisNodeId || h.lastSender == thisNodeId) return false;
  h.ttl--;
  h.hops++;
  h.lastSender = thisNodeId;
  h.nextHop = nextHop;
  memcpy(packet.bytes, &h, sizeof(h));
  delay(random(Config::RELAY_JITTER_MIN_MS, Config::RELAY_JITTER_MAX_MS + 1));
  return send(packet.bytes, packet.length);
}
