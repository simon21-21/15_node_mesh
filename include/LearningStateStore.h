#pragma once
#include "AdaptiveAcquisition.h"
#include <Preferences.h>
#include <cstddef>
#include <cstring>
#include <cstdio>

// A/B records per sensor: a failed write never overwrites the previous slot.
// No raw pointers or transient recurrent state are serialized.
class LearningStateStore {
  struct Record {
    uint32_t magic,node,sensor,sequence;
    Learning::SamplingModel::Checkpoint state;
    uint32_t crc;
  };
  uint32_t sequence_[3]{},lastUpdates_[3]{},lastSaveMs_[3]{};
  bool saved_[3]{};
  static uint32_t crc(const Record& r) {
    uint32_t c=0xffffffff;const auto* bytes=reinterpret_cast<const uint8_t*>(&r);
    for(size_t i=0;i<offsetof(Record,crc);++i) {
      c^=bytes[i];for(unsigned bit=0;bit<8;++bit) c=(c>>1)^(0xedb88320u & (0u-(c&1)));
    }
    return ~c;
  }
  static void key(char* out,unsigned sensor,unsigned slot) { snprintf(out,8,"s%u%c",sensor,slot ? 'b':'a'); }
  static bool read(Preferences& p,unsigned sensor,unsigned slot,unsigned node,Record& r) {
    char name[8];key(name,sensor,slot);
    return p.getBytesLength(name)==sizeof(r) && p.getBytes(name,&r,sizeof(r))==sizeof(r) &&
        r.magic==0x4c544d31 && r.node==node && r.sensor==sensor && r.crc==crc(r);
  }
 public:
  void load(AdaptiveAcquisition& acquisition,unsigned node) {
    Preferences preferences;if(!preferences.begin("monitor_v2",true)) {
      Serial.printf("MODELSTORE,load=no_checkpoint\n");return;
    }
    for(unsigned sensor=0;sensor<3;++sensor) {
      if(!acquisition.learningActive(sensor)) continue;
      Record a{},b{};bool va=read(preferences,sensor,0,node,a),vb=read(preferences,sensor,1,node,b);
      // Reject a record from a different trained model before choosing sequence.
      const auto tag=acquisition.learningModel(sensor).modelTag();
      va=va && a.state.tag==tag && a.state.schema==Learning::LongTermPredictor::SCHEMA;
      vb=vb && b.state.tag==tag && b.state.schema==Learning::LongTermPredictor::SCHEMA;
      Record* first=va && (!vb || static_cast<int32_t>(a.sequence-b.sequence)>0) ? &a : vb ? &b : nullptr;
      Record* second=first==&a && vb ? &b : first==&b && va ? &a : nullptr;
      if(first && !acquisition.learningModel(sensor).importCheckpoint(first->state)) {
        first=second;
        if(first && !acquisition.learningModel(sensor).importCheckpoint(first->state)) first=nullptr;
      }
      if(first) {
        sequence_[sensor]=first->sequence;lastUpdates_[sensor]=first->state.predictor.updates;
        saved_[sensor]=true;lastSaveMs_[sensor]=millis();
        Serial.printf("MODELSTORE,sensor=%u,restored=1,sequence=%lu,updates=%lu\n",sensor,
            static_cast<unsigned long>(sequence_[sensor]),static_cast<unsigned long>(lastUpdates_[sensor]));
      }
    }
    preferences.end();
  }
  void save(AdaptiveAcquisition& acquisition,unsigned node,uint32_t now,bool force=false) {
    for(unsigned sensor=0;sensor<3;++sensor) {
      if(!acquisition.learningActive(sensor)) continue;
      auto& model=acquisition.learningModel(sensor);
      if(!model.ready() || (!force && saved_[sensor] && (now-lastSaveMs_[sensor]<900000 ||
          model.predictorUpdates()==lastUpdates_[sensor]))) continue;
      // Failures back off too: no repeated flash attempts on a full partition.
      if(!force && !saved_[sensor] && lastSaveMs_[sensor] && now-lastSaveMs_[sensor]<60000) continue;
      lastSaveMs_[sensor]=now;
      Record record{},verify{};record.magic=0x4c544d31;record.node=node;record.sensor=sensor;
      record.sequence=sequence_[sensor]+1;
      if(!model.exportCheckpoint(record.state)) continue;
      record.crc=crc(record);Preferences p;bool ok=p.begin("monitor_v2",false);
      char name[8];const unsigned slot=record.sequence&1;key(name,sensor,slot);
      ok=ok && p.putBytes(name,&record,sizeof(record))==sizeof(record) && read(p,sensor,slot,node,verify) &&
          verify.sequence==record.sequence;
      p.end();
      if(ok) { sequence_[sensor]=record.sequence;lastUpdates_[sensor]=model.predictorUpdates();saved_[sensor]=true; }
      Serial.printf("MODELSTORE,sensor=%u,saved=%u,sequence=%lu\n",sensor,ok,
          static_cast<unsigned long>(sequence_[sensor]));
    }
  }
};
