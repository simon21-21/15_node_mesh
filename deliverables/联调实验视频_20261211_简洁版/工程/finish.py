from render import *
import wave
sound=SND/'简洁版现场声.wav'
def audio():
 sr=48000
 m=np.zeros(sr*122,np.float32)
 for k,t,d,u,db,low in [(0,.1,3.88,0,-36,1500),(1,4,4.9,.6,-38,410),(2,9,3.95,1,-36,410),(3,13,5,4,-31,2000),(4,18,5,9,-34,1300),(5,23,6,20,-33,1750),(6,29,6,42,-35,1700),(7,39,4,61,-35,720),(8,43,6,4,-32,1150),(9,49,5,63,-34,2000),(10,54,5,5.5,-34,1800),(11,63,6,45,-34,900),(12,69,5,98,-34,2000),(13,74,3,62,-35,1400),(14,77,3,127,-30,2100),(15,86.2,13.5,41,-35,1400),(16,100.1,21.8,75,-34,1550)]:
  soundfile=src(CUTS[k][2])
  arr=np.frombuffer(sp.check_output(ff('-ss',u,'-i',soundfile,'-t',d,'-vn','-af',f'asetpts=N/SR/TB,highpass=f=75,lowpass=f={low},lowpass=f={low}','-ac',1,'-ar',sr,'-f','f32le','-')),dtype='<f4').copy()
  assert len(arr)>sr
  gain=10**(db/20)/max(1e-5,float(np.sqrt((arr*arr).mean())))
  arr*=min(gain,.49/max(.0001,float(abs(arr).max())))
  n=round(.55*sr);fade=np.sin(np.linspace(0,np.pi/2,n))**2;arr[:n]*=fade;arr[-n:]*=fade[::-1]
  m[round(t*sr):round(t*sr)+len(arr)]+=arr
 with wave.open(str(sound),'wb') as f:
  f.setparams((1,2,sr,0,'NONE','not compressed'));f.writeframes((m*32767).astype('<i2').tobytes())
def join():
 listing=BASE/'工程'/'顺序.ffconcat'
 listing.write_text('ffconcat version 1.0\n'+''.join("file '../"+chapter(k).relative_to(BASE).as_posix()+"'\n" for k in range(len(NAMES))),encoding='utf8')
 sp.run(ff('-f','concat','-safe',0,'-i',listing,'-i',sound,'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart','-metadata','title=隧道空地协同巡检与自适应选点',master),check=True)
def verify():
 meta=probe(master);v,a=meta['streams'][:2]
 assert v['width']==1920 and v['height']==1080 and v['r_frame_rate']=='30/1' and int(v['nb_frames'])==3660
 assert float(a['duration'])==float(v['duration'])==122
 for j,c in enumerate(CUTS):
  assert int(probe(shot(j))['streams'][0]['nb_frames'])==30*(c[1]-c[0])
 for k in range(len(NAMES)):
  assert int(probe(chapter(k))['streams'][0]['nb_frames'])==(CHAPS[k+1]-CHAPS[k])*30
 q=sp.Popen(ff('-xerror','-i',master,'-map','0:v:0','-vf','scale=512:288:flags=bilinear','-pix_fmt','rgb24','-f','rawvideo','pipe:1'),stdout=sp.PIPE)
 frames=[2,11,26,33,37,46,56,61,71,78,83,91,105,110,113]
 board=Image.new('RGB',(512*3,288*5),BG)
 n=0;bad=[];prev=None;dup=0;maxdup=0
 while True:
  buf=q.stdout.read(512*288*3)
  if not buf:break
  if n%30==0 and n//30 in frames:
   j=frames.index(n//30);board.paste(Image.frombytes('RGB',(512,288),buf),(j%3*512,j//3*288))
  if np.frombuffer(buf,np.uint8).mean()<6:bad.append(n)
  if buf==prev and shotid(n/30)!=None:dup+=1
  else:dup=0
  maxdup=max(maxdup,dup);prev=buf;n+=1
 assert q.wait()==0 and n==3660 and not bad,(bad,n)
 board.save(BASE/'简洁版分镜.jpg',quality=96,subsampling=0)
 dec=np.frombuffer(sp.check_output(ff('-xerror','-i',master,'-map','0:a:0','-f','f32le','-')),dtype='<f4')
 assert abs(len(dec)/48000-122)<.034 and .001<abs(dec).max()<.98
 for s in ['v:0','a:0']:
  pts=np.array([float(j['pts_time']) for j in json.loads(sp.check_output([FP,'-v','error','-select_streams',s,'-show_packets','-show_entries','packet=pts_time','-of','json',master]))['packets']])
  assert min(np.diff(pts))>0 and abs(pts[0])<.034 and abs(pts[-1]-122)<.034
 old=BASE.parent/'联调实验视频_20261211'/'联调实验展示_完整版.mp4'
 unchanged=hashlib.sha256(old.read_bytes()).hexdigest()=='ba81fcd9566f5fab2298aa15ce1600719f1bd547aec753f1644e25535ceb4ef6' if old.exists() else None
 result={'成片':meta,'全片解码':n,'最长实拍重复帧':maxdup,'黑帧':bad,'原版摘要未变':unchanged,'独立选点复算':cases,'成片摘要':hashlib.sha256(master.read_bytes()).hexdigest()}
 print(result);dump(QA/'简洁版核验.json',result)
if __name__=='__main__':
 if 'audio' in sys.argv:audio()
 elif 'check' in sys.argv:verify()
 else:join();verify()
