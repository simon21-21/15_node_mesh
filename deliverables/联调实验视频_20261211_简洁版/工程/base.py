from pathlib import Path
import os,sys,subprocess as sp,json,math,csv,shutil,hashlib
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageFilter
BASE=Path(__file__).resolve().parents[1]
REPO=BASE.parents[1]
MISSION=REPO/'uav_missions/flight_20261211_165453'
FRONT=REPO/'cave_monitor/dist/assets'
DATA=BASE/'可替换数据'
ASSET=BASE/'剪映分段素材'
SHOTS=ASSET/'实拍'
FIG=ASSET/'图解'
CH=ASSET/('可配字幕章节' if os.getenv('EDIT_CHAPTERS')=='1' else '章节')
SND=ASSET/'声音'
QA=BASE/'核验'
RAW=Path(os.getenv('JOINT_RAW',str(Path.home()/'Desktop/1211面上/面上1211')))
FF=os.getenv('FFMPEG',str(Path.home()/r'Documents\Codex\2026-09-21\files-mentioned-by-the-user-11contributions2\work\asr\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe'))
FP=os.getenv('FFPROBE',str(Path.home()/r'AppData\Local\JianyingPro\Apps\11.7.0.14652\ffprobe.exe'))
if not Path(FF).is_file(): FF=shutil.which('ffmpeg') or 'ffmpeg'
if not Path(FP).is_file(): FP=shutil.which('ffprobe') or 'ffprobe'
GPU=os.getenv('CPU_ONLY','0')!='1'
def enc(q=16):
 return (['-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq',str(q),'-b:v','0','-bf','0'] if GPU else ['-c:v','libx264','-preset','veryfast','-crf',str(q),'-bf','0'])+['-g','30','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart']
def ff(*args):
 return [FF,'-hide_banner','-loglevel','error','-y',*map(str,args)]
def probe(path):
 return json.loads(sp.check_output([FP,'-v','error','-show_entries','stream=codec_name,codec_type,width,height,r_frame_rate,nb_frames,duration,pix_fmt,sample_rate:format=duration','-of','json',path]))
def read(p):
 return json.loads(p.read_text(encoding='utf-8-sig'))
def dump(p,obj):
 p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
def src(s):
 return next(RAW.glob(s))
# 时间线单位为秒，输出精确到帧。多机位并列使用相同的成片时间。
A='*0030_D.MP4'
B='无人车跟随.mp4'
C='无人车-近距离返回.mp4'
D='无人机-近距离返回.mp4'
E='固定节点振动异常模拟.mp4'
F='固定节点振动异常模拟2.mp4'
# 成片入出，名称，来源，原片入出，旋转，曝光
CUTS=[
(0,4,A,0,1,'现场联调'),
(4,9,E,.6,1,'局部振动'),
(9,13,F,1,1,'异常触发'),
(13,18,A,4,2,'空地出发'),
(18,23,B,7,3,'左侧通道'),
(23,29,A,14,3,'进入右侧通道'),
(29,35,A,32,3,'第一处悬停'),
(39,43,B,59,2,'接近驻停点'),
(43,49,C,4,1,'驻停检测'),
(49,54,A,57,3,'深入通道'),
(54,59,D,5.5,1,'第二处悬停'),
(63,69,C,42,3,'驶回入口'),
(69,74,A,90,5,'飞行返程'),
(74,77,C,61,2,'空地会合'),
(77,80,A,124,2,'起点着陆'),
(86,100,'单点位检测-无人机.mp4',6,8,'单点测试'),
(100,122,'3点位检测-无人机.mp4',2,8,'三点测试')]
CHAPS=[0,4,13,29,39,49,63,80,86,100,122]
NAMES=['现场联调','异常与调度','空地出发','首次悬停核验','驻停核验','再次悬停核验','返回起点','反馈调频','单点测试','三点测试']
def chapter(k):return CH/f'{k+1:02}_{NAMES[k]}.mp4'
def shot(k):return SHOTS/f'{k+1:02}_{CUTS[k][-1]}.mp4'
def prepare():
 rows=[]
 for k,(a,b,s,t,v,tag) in enumerate(CUTS):
  dest=shot(k);srcfile=src(s)
  rows.append([tag,srcfile.name,a,b,t,t+(b-a)*v,v])
  if dest.exists() and '--renew' not in sys.argv:
   try:
    if int(probe(dest)['streams'][0]['nb_frames'])==30*(b-a):continue
   except Exception:pass
  print('导出',tag,flush=True)
  fx=[f'setpts=(PTS-STARTPTS)/{v}','fps=30','tpad=stop_mode=clone:stop_duration=0.3']
  if s==C:fx+=['transpose=2']
  if s==A:fx+=['scale=1920:1080:flags=lanczos:out_color_matrix=bt709']
  else:fx+=['scale=iw:ih:out_color_matrix=bt709']
  fx+=['format=yuv420p','setsar=1']
  if k==7:fx+=['crop=448:252:250:88','eq=gamma=1.65:brightness=.015:contrast=1.03']
  elif k==4:fx+=['crop=704:396:0:50','eq=gamma=1.21']
  elif s in (C,E,F):fx+=['eq=gamma=1.13']
  sp.run(ff(*(['-hwaccel','cuda'] if GPU and s==A else []),'-ss',t,'-t',(b-a)*v,'-i',srcfile,'-map','0:v:0','-an','-vf',','.join(fx),'-frames:v',(b-a)*30,*enc(14),dest),check=True)
  assert int(probe(dest)['streams'][0]['nb_frames'])==(b-a)*30
 with (BASE/'倍速与镜头表.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(['内容','文件','成片入秒','成片出秒','原片入秒','原片出秒','倍速']);w.writerows(rows)
if __name__=='__main__':prepare()
