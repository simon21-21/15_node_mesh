from base import *
import wave
SR=48000
master=BASE/'联调实验展示_第四版_统一阈值修订.mp4'
sound=SND/'现场声_全长.wav'
def save(p,s):
 with wave.open(str(p),'wb') as f:
  f.setparams((1,2,SR,0,'NONE','not compressed'))
  f.writeframes((np.clip(s,-.95,.95)*32767).astype('<i2').tobytes())
# 从原片保留低声压环境与机械声，现场声不随变速改变音高。
def mix():
 music=np.zeros(SR*CHAPS[-1],dtype='float32')
 cuts=[
 ('01_待机与起转',A,.45,1,5.8,-36,1800),
 ('02_固定节点扰动',F,1.15,16,6.7,-36,360),
 ('04_起飞',A,2.3,39,7.4,-30,2350),
 ('04_双平台行进',B,16,45,5.6,-35,1500),
 ('05_首次悬停',A,44,50,7.6,-33,1850),
 ('06_驶近试板',C,4,64.4,6.5,-32,950),
 ('07_转场与悬停',D,4.2,77.3,6.8,-33,1850),
 ('08_返回',C,42,91,7.4,-33,1400),
 ('08_返航与着陆',A,122.7,97,7.3,-30,2100),
 ('10_补充试飞','3点位检测-无人机.mp4',34,116,10,-36,1250)]
 for name,clip,u,t,d,level,low in cuts:
  a=np.frombuffer(sp.check_output(ff('-ss',u,'-i',src(clip),'-vn','-t',d,'-ac',1,'-ar',SR,'-af',f'asetpts=N/SR/TB,highpass=f=72,lowpass=f={low},lowpass=f={low}','-f','f32le','-')),dtype='<f4').copy()
  n=min(len(a)//3,round(.85*SR))
  gain=10**(level/20)/max(1e-6,float(np.sqrt((a*a).mean())))
  a*=min(gain,.49/max(1e-6,float(abs(a).max())))
  fade=np.sin(np.linspace(0,np.pi/2,n))**2;a[:n]*=fade;a[-n:]*=fade[::-1]
  j=round(t*SR);music[j:j+len(a)]+=a
  save(SND/(name+'.wav'),a)
 save(sound,music)
 with (SND/'现场声入点.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(['名称','原片','素材入点秒','成片入点秒','时长秒','目标均方根分贝','低通频率'])
  for row in cuts:w.writerow([row[0],src(row[1]).name,*row[2:]])
def join():
 listing=BASE/'工程'/'章节顺序.ffconcat'
 listing.write_text('ffconcat version 1.0\n'+''.join("file '../"+chapter(k).relative_to(BASE).as_posix()+"'\n" for k in range(len(TITLES))),encoding='utf8')
 sp.run(ff('-f','concat','-safe',0,'-i',listing,'-i',sound,'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart','-metadata','title=空地协同隧道风险监测与自主巡检联调实验',master),check=True)
 print(probe(master))
if __name__=='__main__':
 if 'join' not in sys.argv:mix()
 if 'audio' not in sys.argv:join()
