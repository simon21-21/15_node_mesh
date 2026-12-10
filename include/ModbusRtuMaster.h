#pragma once
#include <Arduino.h>

class ModbusRtuMaster {
 public:
  // directionPin < 0 selects an automatic-direction RS485-TTL module.
  ModbusRtuMaster(HardwareSerial& serial, int rxPin, int txPin,
                  int directionPin = -1);
  void begin(uint32_t baud);

  bool readHoldingRegisters(uint8_t slave, uint16_t start, uint16_t count,
                            uint16_t* output, uint32_t timeoutMs);
  bool readInputRegisters(uint8_t slave, uint16_t start, uint16_t count,
                          uint16_t* output, uint32_t timeoutMs);
  bool writeSingleRegister(uint8_t slave, uint16_t reg, uint16_t value,
                           uint32_t timeoutMs);
  bool writeMultipleRegisters(uint8_t slave, uint16_t start, uint16_t count,
                               const uint16_t* values, uint32_t timeoutMs);
  const char* lastError() const { return lastError_; }

 private:
  HardwareSerial& serial_;
  int rxPin_;
  int txPin_;
  int directionPin_;
  char lastError_[48]{};

  bool readRegisters(uint8_t slave, uint8_t function, uint16_t start,
                     uint16_t count, uint16_t* output, uint32_t timeoutMs);
  void clearRx();
  void sendRequest(const uint8_t* request, size_t requestLength);
  size_t receiveReadFrame(uint8_t slave, uint8_t function,
                          uint8_t expectedDataBytes, uint8_t* response,
                          size_t responseCapacity, uint32_t timeoutMs);
  size_t receiveFixedFrame(uint8_t slave, uint8_t function,
                           size_t expectedLength, uint8_t* response,
                           size_t responseCapacity, uint32_t timeoutMs);
  void setDirection(bool transmit);
  void setError(const char* text);
  static uint16_t crc16(const uint8_t* data, size_t length);
};
