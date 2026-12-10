#include "LearnedSampling.h"
#include <array>
#include <cassert>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>
struct Row { long long t,line;float x[7]; };
float score(float z) { float e=std::max(0.f,z-3.5f);return e/(e+6); }
int main(int argc,char** argv) {
 if(argc!=12)return 2;
 const float fixedHigh=std::stof(argv[11]);
 if(!std::isfinite(fixedHigh) || fixedHigh<=0)return 7;
 const float fixedLow=fixedHigh==3.5f ? 2.1f : fixedHigh*.6f;
 const unsigned sensor=std::stoi(argv[1]),node=std::stoi(argv[2]),dim=std::stoi(argv[3]);
 const std::string mode=argv[4],method=argv[5];long long phase=std::stoll(argv[6]),service=std::stoll(argv[7]);
 std::ifstream input(argv[8]);std::ofstream out(argv[9]);long long evaluate=std::stoll(argv[10]);
 std::vector<Row> data;Row r{};while(input>>r.t>>r.line) {for(float& x:r.x)input>>x;data.push_back(r);} if(data.empty())return 3;
 const auto* p=Learning::trainedMonitor(node,sensor);if(!p || p->dimensions!=dim)return 4;
 const int low=sensor==0?250:sensor==1?100:50,high=sensor==0?1000:3000;
 Learning::SamplingModel model;model.configure(dim,p->scale);if(!model.initializeTrained(node,sensor))return 5;
 long long now=data.front().t+phase,last=now,end=data.back().t+1000;float risk=0,demand=.5f;bool first=true,fast=false;
 float previous[7]{};unsigned reads=0;
 out<<"t_ms,source_index,csv_line,baseline_z,risk,demand,interval_ms,updates,updates_this_call,encoder_calls,host_policy_ns\n"<<std::setprecision(9);
 while(now<end) {
   auto it=mode=="record_ceiling"?std::lower_bound(data.begin(),data.end(),now,[](const Row& a,long long t){return a.t<t;}):
       std::upper_bound(data.begin(),data.end(),now,[](long long t,const Row& a){return t<a.t;});
   if(mode=="record_ceiling") {if(it==data.end())break;now=it->t;}
   else {if(it!=data.begin())--it;}
   const size_t index=it-data.begin();float z[7]{},b=0,step=0,error=0;
   float dt=first?1.f:std::max(.01f,std::min(30.f,float(now-last)*.001f));
   for(unsigned j=0;j<dim;++j){z[j]=(it->x[j]-p->reference[j])/p->scale[j];b=std::max(b,std::fabs(z[j]));if(!first){step=std::max(step,std::fabs(z[j]-previous[j]));error=std::max(error,std::fabs(z[j]-std::max(-8.f,std::min(8.f,previous[j])))/persistenceScale[sensor][j]);}}
   auto begin=std::chrono::steady_clock::now();int interval=high;unsigned encoder=0,beforeUpdates=model.predictorUpdates();
   if(method=="fixed_fast")interval=low;
   else if(method=="fixed_slow")interval=high;
   else if(method=="fixed_threshold") {if(b>=fixedHigh)fast=true;else if(b<fixedLow)fast=false;interval=fast?low:high;demand=fast?1:0;risk=score(b);}
   else if(method=="deep_online") {model.observe(it->x,dt);risk=model.risk();demand=model.demand();interval=model.intervalMs(low,high);encoder=1;}
   else {float n=method=="persistence_adaptive"?std::max(b,error):b;
     float instant=score(n);risk+=(1-std::exp(-dt))*(instant-risk);float target=std::max(instant,score(step));
     demand+=(1-std::exp(-dt/(target>demand?.25f:10.f)))*(target-demand);
     interval=int(low+(high-low)*(1-demand)*(1-demand));}
   auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-begin).count();
   if(now>=evaluate)out<<now<<','<<index<<','<<it->line<<','<<b<<','<<risk<<','<<demand<<','<<interval<<','<<model.predictorUpdates()<<','<<model.predictorUpdates()-beforeUpdates<<','<<encoder<<','<<ns<<'\n';
   for(unsigned j=0;j<dim;++j)previous[j]=z[j];first=false;last=now;now+=interval+service;
   if(++reads>100000)return 6;
 }
 for(unsigned j=0;j<dim;++j)assert(model.reference(j)==p->reference[j]);
 return 0;
}
