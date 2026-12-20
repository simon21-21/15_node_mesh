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
(0,7,'01_空地平台',A,0,3.5,0,0),
(14,24,'02_振动异常',F,1.1,11.1,0,.045),
(14,24,'02_倾角异常','倾角模拟.mp4',.15,10.15,0,0),
(14,24,'02_湿度异常','湿度触发.mp4',0,35,0,.018),
(39,44,'04_无人机起飞',A,1.4,11.4,0,0),
(44,50,'04_无人机进洞',A,13,32,0,0),
(44,50,'04_无人车进洞',B,8,32,0,.018),
(50,57,'05_一号板悬停',A,32,53,0,0),
(64,67,'06_无人车行进',B,60,70,0,.04),
(67,71,'06_无人车驻停',C,4.3,8.3,1,.03),
(77,80,'07_无人机转场',A,59,74,0,0),
(80,84,'07_二号板悬停',D,6.0,10.0,0,.01),
(91,97,'08_飞行返程',A,85,111,0,0),
(91,97,'08_行驶返程',C,40,60,1,.02),
(97,100,'08_空地会合',C,60,68.4,1,.01),
(100,104,'08_返航着陆',A,122,130,0,0),
(116,126,'10_单点巡检','单点位检测-无人机.mp4',20,80,0,0),
(116,126,'10_三点巡检','3点位检测-无人机.mp4',29,109,0,0)]
CHAPS=[0,7,14,30,39,50,64,77,91,104,116,126,130]
TITLES=['联调实验','固定节点部署','三处异常模拟','无线协同调度','空地平台出发','无人机首次核验','无人车定点核验','无人机再次核验','空地协同返回','检测结果反馈','无人机自主选点对照','实验总结']
def shot(k):return SHOTS/(CUTS[k][2]+'.mp4')
def chapter(k):return CH/(f'{k+1:02d}_'+TITLES[k]+'.mp4')
def prepare():
 rows=[]
 for k,(a,b,name,source,i,j,rotate,ev) in enumerate(CUTS):
  p=src(source)
  speed=(j-i)/(b-a)
  rows.append([name,p.name,i,j,a,b,round(speed,3),'逆时针90度' if rotate else '原向'])
  dest=shot(k)
  if dest.exists() and '--renew' not in sys.argv:
   try:
    if int(probe(dest)['streams'][0]['nb_frames'])==30*(b-a):continue
   except Exception:pass
  filters=[f'setpts=(PTS-STARTPTS)/{speed}', 'fps=30','tpad=stop_mode=clone:stop_duration=0.25']
  if rotate:filters+=['transpose=2']
  if source==A:filters+=['scale=1920:1080:flags=lanczos:out_color_matrix=bt709']
  else:filters+=['scale=iw:ih:out_color_matrix=bt709']
  filters+=['format=yuv420p',f'eq=brightness={ev}:gamma={1.52 if name=="06_无人车行进" else 1.035}:saturation=0.96:contrast=1.025','setsar=1']
  print(name,flush=True)
  sp.run(ff(*(['-hwaccel','cuda'] if GPU and source==A else []),'-ss',i,'-t',j-i+0.09,'-i',p,'-an','-map','0:v:0','-vf',','.join(filters),'-frames:v',30*(b-a),*enc(14),dest),check=True)
  assert int(probe(dest)['streams'][0]['nb_frames'])==30*(b-a)
 with (BASE/'镜头清单.csv').open('w',encoding='utf-8-sig',newline='') as o:
  w=csv.writer(o);w.writerow(['剪辑段','原始视频','原片入点秒','原片出点秒','成片入点秒','成片出点秒','播放倍速','旋转']);w.writerows(rows)
if __name__=='__main__':prepare()

