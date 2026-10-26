#pragma once
#include <Arduino.h>
#include <RadioLib.h>
#include <SPI.h>
#include "AppConfig.h"
#include "BoardPins.h"
#include "Protocol.h"

struct ReceivedMeshPacket {
  uint8_t bytes[Config::MAX_PACKET_BYTES]{};
  size_t length = 0;
  float rssi = NAN;
  float snr = NAN;
};

class MeshRadio {
 public:
  MeshRadio();
  bool begin();
  bool send(uint8_t* packet, size_t length);
  bool poll(ReceivedMeshPacket& packet);
  bool shouldRelay(const ReceivedMeshPacket& packet) const;
  bool relay(ReceivedMeshPacket& packet, uint8_t thisNodeId, uint8_t nextHop);
  const char* lastError() const { return lastError_; }

 private:
  struct SeenKey {
    uint8_t origin = 0;
    uint8_t type = 0;
    uint8_t lastSender = 0;
    uint8_t hops = 0;
    uint16_t sequence = 0;
  };
  static constexpr size_t SEEN_CACHE_SIZE = 64;
  SeenKey seen_[SEEN_CACHE_SIZE]{};
  size_t seenCursor_ = 0;
  char lastError_[64]{};
  bool markNew(const Protocol::MeshHeader& h);
  void setError(const char* text);
  static void onDio1();
};
