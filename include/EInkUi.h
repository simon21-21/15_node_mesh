#pragma once
#include <Arduino.h>
#include "Protocol.h"

class EInkUi {
 public:
  bool begin();
  void showNode(uint8_t nodeId, Protocol::NodeKind kind,
                const Protocol::SensorPayload& data, uint16_t sequence,
                bool radioOk, bool routeOk, uint8_t parentId,
                uint8_t routeHops, const char* vibrationError,
                const char* auxiliaryError, const char* thirdError = nullptr);
  void showGateway(uint32_t packetCount, uint8_t activeNodes,
                   uint8_t lastNode, uint16_t lastSequence,
                   float rssi, float snr, uint8_t hops, bool radioOk);
  void showSniffer(uint8_t nodeId, uint32_t packetCount, uint8_t heardNodes,
                   uint8_t lastNode, uint16_t lastSequence, uint8_t hops,
                   float rssi, float snr, bool radioOk);
};
