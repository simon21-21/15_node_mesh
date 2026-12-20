from render import *
from finish import master
import tempfile
def test_track():
 srcfile=DATA/'trajectory.csv'
 before=hashlib.sha256(srcfile.read_bytes()).hexdigest()
 alt=np.loadtxt(srcfile,delimiter=',',skiprows=1,encoding='utf-8-sig')
 alt[:,5]-=.85
 with tempfile.TemporaryDirectory(dir=QA) as tmp:
  tmp=Path(tmp);csv2=tmp/'替换样例.csv';video=tmp/'复验.mp4'
  np.savetxt(csv2,alt,delimiter=',',header=srcfile.read_text('utf-8-sig').splitlines()[0],comments='',encoding='utf-8-sig')
  # 新进程从外部参数加载替换表，并重新编码一秒地图，保留正式轨迹。
  test="from render import *;w=Writer(Path(sys.argv[1]),(MW,MH));[w.add(mapframe(66+n/30)) for n in range(30)];w.close();mapframe(66).save(Path(sys.argv[2]));"
  sp.run([sys.executable,'-B','-c',test,video,tmp/'alt.png'],cwd=BASE/'工程',env=dict(os.environ,GROUND_CSV=str(csv2)),check=True)
  assert int(probe(video)['streams'][0]['nb_frames'])==30
  a=mapframe(66);b=Image.open(tmp/'alt.png').convert('RGB')
  diff=np.any(np.array(a)!=np.array(b),axis=2)
  assert diff.sum()>100
  assert before==hashlib.sha256(srcfile.read_bytes()).hexdigest()
  return int(diff.sum())
def fourth_checks():
 validate()
 import re
 timings={}
 for v in nodes:
  i,x,y,lo,hi,_=v
  if i not in order:continue
  samples=np.array([risk(v,s) for s in np.arange(14,25.01,.01)])
  assert abs(samples[-1]-hi)<1e-5
  delta=(samples-lo)/(hi-lo)
  timings[i]=round(float((np.argmax(delta>=.9)-np.argmax(delta>=.1))*.01),2)
 assert timings[4]<.2 and timings[7]>timings[9]>1
 text=(ASSET/'联调实验_中文字幕.srt').read_text('utf-8-sig')
 for phrase in ('触发条件','驶入左侧通道','2026 年','占比','14 号','12 号','8 号节点','左侧五个','右侧五个'):
  assert phrase not in text
 assert '演示线' not in text and '45%' in text
 assert all(threshold(i)==.45 for i in order)
 assert [nodes[i-1][4] for i in order]==[.6813,1,.51]
 assert all(start<end for start,end in [(1000/a,1000/b) for a,b in map(scores,order)])
 assert [speed_text(v) for v in (.5,1,2.8,3.14,3.5)]==['半速','x1','x3','x3','x4']
 assert feedback_data(9)['核验后毫秒']['温湿度']==1000
 assert all(proof(i)[0].size==proof(i)[1].size==(1196,640) for i in order)
 assert not any('arrow(' in s or 'badge(' in s for s in (BASE/'工程/style.py').read_text('utf-8-sig').splitlines())
 assert '裂缝识别结果为示意' not in text
 assert abs(ground_time(67)-arrived)<1e-3 and abs(ground_time(100)-returned)<1e-3
 assert coordinates(4)==car_result['waypoint'][:2]
 assert 0<kept<car_result['class_pixels']['Crack']
 assert len(coordinates(4))==2 and len(coordinates(7))==len(coordinates(9))==3
 dump(QA/'第四版检查.json',{'百分之十至百分之九十上升耗时秒':timings,'画面编号':list(range(1,11)),'传感器组合':config['节点配置'],'检测点位':order,'实拍指示箭头已移除':True})
def check():
 fourth_checks()
 meta=probe(master);v,a=meta['streams'][:2]
 assert v['width']==1920 and v['height']==1080 and v['r_frame_rate']=='30/1' and int(v['nb_frames'])==3900
 assert float(a['duration'])==float(v['duration'])==130
 for k in range(len(TITLES)):
  for p in [chapter(k),ASSET/'可配字幕章节'/chapter(k).name]+([FIG/f'{k+1:02}_点云与轨迹.mp4'] if k not in (0,10) else []):
   assert int(probe(p)['streams'][0]['nb_frames'])==(CHAPS[k+1]-CHAPS[k])*30
 for j,c in enumerate(CUTS):
  assert int(probe(shot(j))['streams'][0]['nb_frames'])==30*(c[1]-c[0])
 times=[3,10,16,22,23,27,28,33,42,47,54,61,65,68,75,78,82,89,94,98,103,106,113,118,123,128]
 q=sp.Popen(ff('-xerror','-i',master,'-map','0:v:0','-vf','scale=480:270:flags=fast_bilinear','-pix_fmt','rgb24','-f','rawvideo','pipe:1'),stdout=sp.PIPE)
 board=Image.new('RGB',(480*3,270*5),BG)
 key=[3,12,23,27,34,47,54,61,75,89,98,113,118,123,128]
 black=[];n=0;mn=999;duration=0;longest=0;prior=None
 while True:
  chunk=q.stdout.read(480*270*3)
  if not chunk:break
  arr=np.frombuffer(chunk,dtype=np.uint8)
  if n%30==0 and n//30 in key:
   j=key.index(n//30);board.paste(Image.frombytes('RGB',(480,270),chunk),(j%3*480,j//3*270))
  if n%30==0 and n//30 in times:Image.frombytes('RGB',(480,270),chunk).save(QA/f'成片{n//30}.jpg',quality=94)
  if 10<=n<3883:
   mn=min(mn,float(arr.mean()))
   if arr.max()<65 or arr.mean()<8:black.append(n)
  if prior==chunk:duration+=1
  else:duration=0
  longest=max(longest,duration);prior=chunk;n+=1
 assert q.wait()==0 and n==3900 and not black, (n,black)
 board.save(BASE/'成片分镜预览.jpg',quality=95,subsampling=0)
 snd=np.frombuffer(sp.check_output(ff('-xerror','-i',master,'-map','0:a:0','-vn','-f','f32le','-')),dtype='<f4')
 assert abs(len(snd)/48000-130)<.034 and .01<abs(snd).max()<.96
 pulses=[float(abs(snd[48000*i:48000*(i+1)]).max()) for i in (4,19,41,47,54,68,81,94,101)]
 assert min(pulses)>.005
 pts=[]
 for code in ['v:0','a:0']:
  d=json.loads(sp.check_output([FP,'-v','error','-select_streams',code,'-show_packets','-show_entries','packet=pts_time','-of','json',master]))
  z=np.array([float(r['pts_time']) for r in d['packets']])
  assert (np.diff(z)>0).all()
  assert abs(z[0])<.034 and abs(z[-1]-130)<.034
  pts.append([float(z[0]),float(z[-1])])
 assert all(risk(v,14)<threshold(v[0]) for v in nodes)
 assert {v[0] for v in nodes if risk(v,25)>=threshold(v[0])}==set(order)
 result={'规格':meta,'完整解码帧数':n,'异常黑帧':black,'最长逐字节重复帧数':longest,'音频峰值':float(abs(snd).max()),'音视频时间戳单调递增':True,'视频与音频首尾时间戳':pts,'替换轨迹测试变化像素数':test_track(),'振动通道模拟轮询周期毫秒':{i:scores(i) for i in order},'摘要':hashlib.sha256(master.read_bytes()).hexdigest()}
 dump(QA/'成片核验.json',result);print(result)
if __name__=='__main__':check()

