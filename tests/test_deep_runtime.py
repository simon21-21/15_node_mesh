"""Execute the real C++ deep encoder and RLS against float32 Python references."""
import json,math,os,pathlib,shlex,shutil,subprocess,sys,tempfile,unittest
import numpy as np
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import deep_monitor as net
import train_monitor as trainer

def compiler_command():
    if os.environ.get('CXX'):
        return [s[1:-1] if len(s)>1 and s[0]==s[-1] and s[0] in ('"',"'") else s for s in shlex.split(os.environ['CXX'],posix=False)]
    for name in ['clang++','g++']:
        if shutil.which(name):return [shutil.which(name)]
    return None

class DeepRuntimeTests(unittest.TestCase):
    def test_cpp_encoder_rls_and_temporal_reset(self):
        compiler=compiler_command()
        if not compiler:self.skipTest('Set CXX to a host C++ compiler command')
        # Deterministic nonzero head exercises all trained convolution blocks.
        model=net.DeepMonitor()
        with net.torch.no_grad():model.output.weight.fill_(.07);model.output.bias.fill_(.01)
        bundle=dict(tag=123,node=1,sensor=0,dimensions=7,reference=[0.]*7,scale=[1.]*7,prediction_scale=[.5]*7,parameters=net.parameters(model))
        runtime=net.Runtime(bundle);inputs=[];expected_h=[];expected_y=[];targets=[]
        for i in range(90):
            dt=[.25,1.,3.][i%3];prior=np.array([2*math.sin(i*.13+j*.3) for j in range(7)],np.float32)
            trend=np.array([.2*math.cos(i*.13+j*.3) for j in range(7)],np.float32)
            if i==41:runtime.history.reset()
            h=runtime.project(prior,trend,dt);y=runtime.predict(h,7)
            target=np.array([.03*math.sin(i*.2+j) for j in range(7)],np.float32)
            inputs.append([*(prior/4).tolist(),*(np.clip(trend*dt,-8,8)/4).tolist(),dt/5])
            expected_h.append(h.tolist());expected_y.append(y.tolist());targets.append(target.tolist());runtime.update(h,target,dt)
        cpp='''#include "LongTermPredictor.h"
#include <cassert>
#include <cmath>
#include <iostream>
static const Learning::MonitorParameters p=PARAMETERS;
static const float input[90][15]=INPUTS;
static const float expectedH[90][17]=HIDDEN;
static const float expectedY[90][7]=PREDICTIONS;
static const float target[90][7]=TARGETS;
int main() {
  Learning::LongTermPredictor predictor;predictor.attach(&p);float maxH=0,maxY=0;
  for(unsigned n=0;n<90;++n) {
    if(n==41) predictor.resetTemporal();
    float h[17]{},y[7]{};predictor.project(input[n],15,h);predictor.predict(h,7,y);
    for(unsigned j=0;j<17;++j) maxH=std::max(maxH,std::fabs(h[j]-expectedH[n][j]));
    for(unsigned j=0;j<7;++j) { const float e=std::fabs(y[j]-expectedY[n][j]);if(e>maxY && e>1e-4f) std::cerr << "difference step=" << n << " axis=" << j << " cpp=" << y[j] << " python=" << expectedY[n][j] << "\\n";maxY=std::max(maxY,e); }
    assert(predictor.update(h,target[n],7,input[n][14]*5));
  }
  assert(maxH<3e-5f && maxY<2e-4f && predictor.updates()==90);
  Learning::LongTermPredictor::State saved{};predictor.exportState(saved);
  Learning::LongTermPredictor restored;restored.attach(&p);assert(restored.importState(saved));
  assert(restored.updates()==90 && restored.temporalSamples()==0);
  float h[17]{};h[0]=1;float a[7],b[7];predictor.predict(h,7,a);restored.predict(h,7,b);
  for(unsigned i=0;i<7;++i) assert(a[i]==b[i]);
  std::cout << "deep C++ parity passed: hidden=" << maxH << ", prediction=" << maxY
      << ", predictor_bytes=" << sizeof(predictor) << ", checkpoint_bytes=" << sizeof(saved) << "\\n";
}
'''
        for key,value in [('PARAMETERS',trainer.cpp_initializer(bundle)),('INPUTS',trainer.cpp_array(inputs)),
            ('HIDDEN',trainer.cpp_array(expected_h)),('PREDICTIONS',trainer.cpp_array(expected_y)),('TARGETS',trainer.cpp_array(targets))]:cpp=cpp.replace(key,value)
        with tempfile.TemporaryDirectory() as directory:
            source=pathlib.Path(directory)/'parity.cpp';source.write_text(cpp,encoding='utf-8');exe=pathlib.Path(directory)/'parity.exe'
            build=subprocess.run(compiler+['-std=c++17','-O2','-UNDEBUG','-I',str(ROOT/'include'),str(source),'-o',str(exe)],capture_output=True,text=True,encoding='utf-8',errors='replace')
            self.assertEqual(build.returncode,0,build.stdout+build.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,encoding='utf-8',errors='replace')
            self.assertEqual(run.returncode,0,run.stdout+run.stderr);print(run.stdout.strip())
if __name__=='__main__':unittest.main()
