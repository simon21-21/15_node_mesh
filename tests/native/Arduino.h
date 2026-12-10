#pragma once
// Minimal host definitions; tests compile the real driver and wire codec.
#include <stdint.h>
#include <stddef.h>
#include <cmath>
#include <cstring>
#include <deque>
#include <functional>
#include <vector>
class HardwareSerial {
 public:
  std::deque<uint8_t> incoming;
  std::vector<uint8_t> transmitted;
  std::function<void(const uint8_t*,size_t)> onWrite;
  void begin(uint32_t, int, int, int) {}
  int available() const { return static_cast<int>(incoming.size()); }
  int read() { if (incoming.empty()) return -1; const int b=incoming.front(); incoming.pop_front(); return b; }
  size_t write(const uint8_t* data, size_t size) {
    transmitted.assign(data,data+size);
    if (onWrite) onWrite(data,size);
    return size;
  }
  void flush() {}
};
constexpr int OUTPUT=1, HIGH=1, LOW=0, SERIAL_8N1=0;
inline void pinMode(int,int) {}
inline void digitalWrite(int,int) {}
inline void delayMicroseconds(uint32_t) {}
inline size_t strlcpy(char* out,const char* in,size_t capacity) {
  const size_t n=std::strlen(in);
  if (capacity) { const size_t copy=n<capacity ? n : capacity-1; std::memcpy(out,in,copy); out[copy]=0; }
  return n;
}
uint32_t millis();
void delay(uint32_t milliseconds);
struct TestSerial {
  template<class... Args> void printf(const char*, Args...) {}
};
extern TestSerial Serial;
