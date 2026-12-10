#include "ModbusRtuMaster.h"
#include "SensorDrivers.h"
#include <cassert>
#include <iostream>

TestSerial Serial;
static uint32_t nowMs=0;
uint32_t millis() { return nowMs; }
void delay(uint32_t ms) { nowMs+=ms; }
static uint16_t crc(const std::vector<uint8_t>& bytes) {
  uint16_t value=0xFFFF;
  for (auto b:bytes) {
    value^=b;
    for(unsigned bit=0;bit<8;++bit) value=(value&1) ? (value>>1)^0xA001 : value>>1;
  }
  return value;
}
static void reply(HardwareSerial& serial,std::vector<uint8_t> bytes) {
  const auto value=crc(bytes);
  bytes.push_back(static_cast<uint8_t>(value));
  bytes.push_back(static_cast<uint8_t>(value>>8));
  serial.incoming.insert(serial.incoming.end(),bytes.begin(),bytes.end());
}
int main() {
  HardwareSerial serial;
  ModbusRtuMaster bus(serial,1,2);
  bus.begin(9600);
  uint8_t mode=1;
  bool badEcho=false, exception=false, failedReadback=false;
  unsigned writes=0, reads=0;
  serial.onWrite=[&](const uint8_t* bytes,size_t size) {
    if(bytes[1]==0x10) {
      // Exact high-speed command from the SGF manual, including its CRC.
      const std::vector<uint8_t> expected={1,0x10,0,1,0,1,2,0,2,0x26,0x40};
      assert(size==expected.size() && serial.transmitted==expected);
      ++writes;
      if(exception) { reply(serial,{1,0x90,2}); return; }
      mode=2;
      reply(serial,{1,0x10,0,static_cast<uint8_t>(badEcho ? 2 : 1),0,1});
    } else {
      assert(bytes[1]==4 && size==8 && bytes[2]==0 && bytes[3]==1 && bytes[5]==1);
      ++reads;
      reply(serial,{1,4,2,0,static_cast<uint8_t>(failedReadback ? 1 : mode)});
    }
  };
  SensorDrivers sensors(bus);
  assert(sensors.setSgfMode(1,2,500));
  assert(writes==1 && reads==1);
  uint8_t actual=255;
  assert(sensors.readSgfMode(1,actual,500) && actual==2);
  badEcho=true;
  assert(!sensors.setSgfMode(1,2,500));
  badEcho=false; exception=true;
  const uint32_t start=millis();
  assert(!sensors.setSgfMode(1,2,500));
  assert(millis()-start<500); // recognize exception without waiting for timeout
  exception=false; failedReadback=true;
  assert(!sensors.setSgfMode(1,2,500));
  const unsigned before=writes;
  assert(!sensors.setSgfMode(1,3,500) && writes==before);
  assert(!bus.writeMultipleRegisters(1,1,0,nullptr,500));
  assert(!bus.writeMultipleRegisters(1,1,33,nullptr,500));

  uint8_t bandwidth=4;
  unsigned bandwidthWrites=0, bandwidthReads=0;
  bool bandwidthMismatch=false, bandwidthBadEcho=false, bandwidthReadFailure=false;
  serial.onWrite=[&](const uint8_t* bytes,size_t size) {
    assert(size==8 && bytes[0]==0x51);
    if (bytes[1]==6) {
      const unsigned reg=(bytes[2]<<8)|bytes[3];
      const unsigned value=(bytes[4]<<8)|bytes[5];
      assert(reg==0x69 || reg==0x1F); // never SAVE, CALSW, address, or zero angles
      if (reg==0x69) assert(value==0xB588);
      else { assert(value<=6);bandwidth=static_cast<uint8_t>(value);++bandwidthWrites; }
      std::vector<uint8_t> echo(bytes,bytes+6);
      if (bandwidthBadEcho) echo[3]^=1;
      reply(serial,echo);
    } else {
      assert(bytes[1]==3 && bytes[2]==0 && bytes[3]==0x1F && bytes[5]==1);
      ++bandwidthReads;
      if (!bandwidthReadFailure)
        reply(serial,{0x51,3,2,0,static_cast<uint8_t>(bandwidthMismatch ? (bandwidth+1)%7 : bandwidth)});
    }
  };
  for(uint8_t code=0;code<7;++code) assert(sensors.setHwt901B485Bandwidth(0x51,code,500));
  assert(bandwidthWrites==7 && bandwidthReads==7);
  bandwidthMismatch=true;assert(!sensors.setHwt901B485Bandwidth(0x51,4,500));
  bandwidthMismatch=false;bandwidthBadEcho=true;
  assert(!sensors.setHwt901B485Bandwidth(0x51,4,500));
  bandwidthBadEcho=false;bandwidthReadFailure=true;
  assert(!sensors.setHwt901B485Bandwidth(0x51,4,500));
  actual=4;assert(!sensors.readHwt901B485Bandwidth(0x51,actual,500) && actual==255);
  bandwidthReadFailure=false;bandwidth=7;
  assert(!sensors.readHwt901B485Bandwidth(0x51,actual,500) && actual==255);
  const unsigned beforeInvalid=bandwidthWrites;
  assert(!sensors.setHwt901B485Bandwidth(0x51,7,500) && bandwidthWrites==beforeInvalid);
  std::cout << "SGF Modbus frame tests passed\n";
  std::cout << "HWT bandwidth Modbus frame tests passed\n";
}
