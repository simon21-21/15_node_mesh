#pragma once
#include <map>
#include <string>
#include <vector>
#include <cstring>
class Preferences {
  std::string namespace_;
 public:
  inline static std::map<std::string,std::vector<unsigned char>> storage;
  inline static bool failWrites=false;
  bool begin(const char* name,bool=false) { namespace_=name;return true; }
  void end() {}
  size_t getBytesLength(const char* key) { return storage[namespace_+"/"+key].size(); }
  size_t getBytes(const char* key,void* out,size_t count) {
    auto& bytes=storage[namespace_+"/"+key];if(bytes.size()!=count) return 0;
    std::memcpy(out,bytes.data(),count);return count;
  }
  size_t putBytes(const char* key,const void* data,size_t count) {
    if(failWrites) return 0;
    const auto* bytes=static_cast<const unsigned char*>(data);
    storage[namespace_+"/"+key]=std::vector<unsigned char>(bytes,bytes+count);return count;
  }
};
