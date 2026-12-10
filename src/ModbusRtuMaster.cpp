#include "ModbusRtuMaster.h"
#include <cstring>

#ifndef RS485_FRAME_DEBUG
#define RS485_FRAME_DEBUG 0
#endif

namespace {

#if RS485_FRAME_DEBUG
void printHexBytes(const char* prefix, const uint8_t* data, size_t length) {
  Serial.print(prefix);
  for (size_t i = 0; i < length; ++i) {
    if (data[i] < 0x10) Serial.print('0');
    Serial.print(data[i], HEX);
    if (i + 1 < length) Serial.print(' ');
  }
  Serial.println();
}
#endif

void discardFirst(uint8_t* data, size_t& length) {
  if (length == 0) return;
  if (length > 1) memmove(data, data + 1, length - 1);
  --length;
}

bool frameCrcOk(const uint8_t* frame, size_t length,
                uint16_t (*crcFunction)(const uint8_t*, size_t)) {
  if (length < 3) return false;
  const uint16_t received = static_cast<uint16_t>(frame[length - 2]) |
      (static_cast<uint16_t>(frame[length - 1]) << 8);
  return crcFunction(frame, length - 2) == received;
}

}  // namespace

ModbusRtuMaster::ModbusRtuMaster(HardwareSerial& serial, int rxPin, int txPin,
                                 int directionPin)
    : serial_(serial), rxPin_(rxPin), txPin_(txPin),
      directionPin_(directionPin) {}

void ModbusRtuMaster::begin(uint32_t baud) {
  if (directionPin_ >= 0) {
    pinMode(directionPin_, OUTPUT);
    setDirection(false);
  }
  serial_.begin(baud, SERIAL_8N1, rxPin_, txPin_);
  setError("OK");
}

void ModbusRtuMaster::setDirection(bool transmit) {
  if (directionPin_ < 0) return;
  digitalWrite(directionPin_, transmit ? HIGH : LOW);
  delayMicroseconds(20);
}

void ModbusRtuMaster::setError(const char* text) {
  strlcpy(lastError_, text, sizeof(lastError_));
}

uint16_t ModbusRtuMaster::crc16(const uint8_t* data, size_t length) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < length; ++i) {
    crc ^= data[i];
    for (uint8_t bit = 0; bit < 8; ++bit) {
      crc = (crc & 1) ? static_cast<uint16_t>((crc >> 1) ^ 0xA001)
                      : static_cast<uint16_t>(crc >> 1);
    }
  }
  return crc;
}

void ModbusRtuMaster::clearRx() {
  while (serial_.available() > 0) serial_.read();
}

void ModbusRtuMaster::sendRequest(const uint8_t* request,
                                  size_t requestLength) {
  clearRx();
#if RS485_FRAME_DEBUG
  printHexBytes("MB TX: ", request, requestLength);
#endif
  setDirection(true);
  serial_.write(request, requestLength);
  serial_.flush();
  // flush() waits until the last stop bit has left the UART. A small guard time
  // helps ordinary DE/RE modules; it is harmless for automatic-direction boards.
  delayMicroseconds(100);
  setDirection(false);
}

size_t ModbusRtuMaster::receiveReadFrame(uint8_t slave, uint8_t function,
                                         uint8_t expectedDataBytes,
                                         uint8_t* response,
                                         size_t responseCapacity,
                                         uint32_t timeoutMs) {
  uint8_t stream[224]{};
  size_t streamLength = 0;
#if RS485_FRAME_DEBUG
  uint8_t trace[224]{};
  size_t traceLength = 0;
#endif
  const uint32_t startMs = millis();

  while (millis() - startMs < timeoutMs) {
    while (serial_.available() > 0) {
      const uint8_t value = static_cast<uint8_t>(serial_.read());
#if RS485_FRAME_DEBUG
      if (traceLength < sizeof(trace)) trace[traceLength++] = value;
#endif
      if (streamLength >= sizeof(stream)) discardFirst(stream, streamLength);
      stream[streamLength++] = value;

      // Search the stream instead of assuming its first byte is the response.
      // This tolerates startup noise and some automatic-direction modules that
      // leave unrelated bytes in the UART receive FIFO.
      for (;;) {
        while (streamLength > 0 && stream[0] != slave) {
          discardFirst(stream, streamLength);
        }
        if (streamLength < 2) break;

        const uint8_t receivedFunction = stream[1];
        const bool exception =
            receivedFunction == static_cast<uint8_t>(function | 0x80);
        if (receivedFunction != function && !exception) {
          discardFirst(stream, streamLength);
          continue;
        }

        size_t frameLength = 0;
        if (exception) {
          frameLength = 5;
        } else {
          if (streamLength < 3) break;
          // Reject a request echo or unrelated frame before waiting for it.
          if (stream[2] != expectedDataBytes) {
            discardFirst(stream, streamLength);
            continue;
          }
          frameLength = 3U + expectedDataBytes + 2U;
        }

        if (frameLength > responseCapacity) return 0;
        if (streamLength < frameLength) break;

        if (frameCrcOk(stream, frameLength, &ModbusRtuMaster::crc16)) {
          memcpy(response, stream, frameLength);
#if RS485_FRAME_DEBUG
          printHexBytes("MB RX: ", stream, frameLength);
#endif
          return frameLength;
        }

        // CRC failed: slide by one byte and keep searching until timeout.
        discardFirst(stream, streamLength);
      }
    }
    delay(1);
  }
#if RS485_FRAME_DEBUG
  if (traceLength > 0) printHexBytes("MB RX timeout raw: ", trace, traceLength);
  else Serial.println("MB RX timeout raw: <none>");
#endif
  return 0;
}

size_t ModbusRtuMaster::receiveFixedFrame(uint8_t slave, uint8_t function,
                                          size_t expectedLength,
                                          uint8_t* response,
                                          size_t responseCapacity,
                                          uint32_t timeoutMs) {
  if (expectedLength > responseCapacity || expectedLength > 32) return 0;
  uint8_t stream[32]{};
  size_t streamLength = 0;
  const uint32_t startMs = millis();

  while (millis() - startMs < timeoutMs) {
    while (serial_.available() > 0) {
      if (streamLength >= sizeof(stream)) discardFirst(stream, streamLength);
      stream[streamLength++] = static_cast<uint8_t>(serial_.read());

      for (;;) {
        while (streamLength > 0 && stream[0] != slave) {
          discardFirst(stream, streamLength);
        }
        if (streamLength < 2) break;
        const bool exception = stream[1] == static_cast<uint8_t>(function | 0x80);
        if (stream[1] != function && !exception) {
          discardFirst(stream, streamLength);
          continue;
        }
        const size_t frameLength = exception ? 5 : expectedLength;
        if (streamLength < frameLength) break;
        if (frameCrcOk(stream, frameLength, &ModbusRtuMaster::crc16)) {
          memcpy(response, stream, frameLength);
          return frameLength;
        }
        discardFirst(stream, streamLength);
      }
    }
    delay(1);
  }
  return 0;
}

bool ModbusRtuMaster::readHoldingRegisters(uint8_t slave, uint16_t start,
                                           uint16_t count, uint16_t* output,
                                           uint32_t timeoutMs) {
  return readRegisters(slave, 0x03, start, count, output, timeoutMs);
}

bool ModbusRtuMaster::readInputRegisters(uint8_t slave, uint16_t start,
                                         uint16_t count, uint16_t* output,
                                         uint32_t timeoutMs) {
  return readRegisters(slave, 0x04, start, count, output, timeoutMs);
}

bool ModbusRtuMaster::readRegisters(uint8_t slave, uint8_t function,
                                    uint16_t start, uint16_t count,
                                    uint16_t* output, uint32_t timeoutMs) {
  if (!output || count == 0 || count > 100) {
    setError("invalid read arguments");
    return false;
  }

  uint8_t request[8] = {
      slave, function, static_cast<uint8_t>(start >> 8),
      static_cast<uint8_t>(start), static_cast<uint8_t>(count >> 8),
      static_cast<uint8_t>(count), 0, 0};
  const uint16_t requestCrc = crc16(request, 6);
  request[6] = static_cast<uint8_t>(requestCrc & 0xFF);
  request[7] = static_cast<uint8_t>(requestCrc >> 8);

  sendRequest(request, sizeof(request));

  uint8_t response[210]{};
  const uint8_t expectedDataBytes = static_cast<uint8_t>(2U * count);
  const size_t expectedLength = 3U + expectedDataBytes + 2U;
  const size_t length = receiveReadFrame(slave, function, expectedDataBytes,
      response, sizeof(response), timeoutMs);

  if (length == 0) {
    setError("timeout/no valid frame");
    return false;
  }
  if (response[1] == static_cast<uint8_t>(function | 0x80)) {
    setError("Modbus exception");
    return false;
  }
  if (length != expectedLength) {
    setError("wrong byte count");
    return false;
  }

  for (uint16_t i = 0; i < count; ++i) {
    output[i] = (static_cast<uint16_t>(response[3 + 2U * i]) << 8) |
                response[4 + 2U * i];
  }
  setError("OK");
  return true;
}

bool ModbusRtuMaster::writeSingleRegister(uint8_t slave, uint16_t reg,
                                          uint16_t value,
                                          uint32_t timeoutMs) {
  uint8_t request[8] = {
      slave, 0x06, static_cast<uint8_t>(reg >> 8), static_cast<uint8_t>(reg),
      static_cast<uint8_t>(value >> 8), static_cast<uint8_t>(value), 0, 0};
  const uint16_t requestCrc = crc16(request, 6);
  request[6] = static_cast<uint8_t>(requestCrc & 0xFF);
  request[7] = static_cast<uint8_t>(requestCrc >> 8);

  sendRequest(request, sizeof(request));

  uint8_t response[16]{};
  const size_t length = receiveFixedFrame(slave, 0x06, 8, response,
      sizeof(response), timeoutMs);
  if (length != 8 || memcmp(request, response, 6) != 0) {
    setError("write echo mismatch");
    return false;
  }
  setError("OK");
  return true;
}

bool ModbusRtuMaster::writeMultipleRegisters(uint8_t slave, uint16_t start,
    uint16_t count, const uint16_t* values, uint32_t timeoutMs) {
  if (!values || count == 0 || count > 32) {
    setError("invalid write arguments");
    return false;
  }
  uint8_t request[73] = {slave,0x10,static_cast<uint8_t>(start >> 8),
      static_cast<uint8_t>(start),static_cast<uint8_t>(count >> 8),
      static_cast<uint8_t>(count),static_cast<uint8_t>(count*2)};
  for (uint16_t i=0;i<count;++i) {
    request[7+2*i] = static_cast<uint8_t>(values[i] >> 8);
    request[8+2*i] = static_cast<uint8_t>(values[i]);
  }
  const size_t length = 9+2*count;
  const uint16_t crc = crc16(request,length-2);
  request[length-2] = static_cast<uint8_t>(crc);
  request[length-1] = static_cast<uint8_t>(crc >> 8);
  sendRequest(request,length);
  uint8_t response[16]{};
  const size_t received = receiveFixedFrame(slave,0x10,8,response,sizeof(response),timeoutMs);
  if (received == 5 && response[1] == 0x90) {
    setError("Modbus write exception");
    return false;
  }
  if (received != 8 || memcmp(request,response,6) != 0) {
    setError("write response mismatch");
    return false;
  }
  setError("OK");
  return true;
}
