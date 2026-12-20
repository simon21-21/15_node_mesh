from scene import *
from PIL import ImageOps
W=1920;HH=1080;EDIT=os.getenv('EDIT_CHAPTERS')=='1'
bg=grid(W,HH)
# 所有字幕与时间码在此维护。画面正文和独立字幕共用内容。
lines=[
 (0,7,'空地协同隧道风险监测与自主巡检联调实验'),
 (7,14,'10 个固定节点采用 5 种传感器组合，每种配置 2 个节点。'),
 (14,18,'在固定节点附近施加振动，模拟局部异常。'),
 (18,25,'三个节点的风险值分别突变、快速上升和缓慢上升。'),
 (25,30,'共发现三处异常，其余七个节点保持正常。'),
 (30,35,'固定节点通过低功耗远距离无线链路发送风险信息。'),
 (35,39,'确认任务后，无人车巡检一处，无人机巡检两处。'),
 (39,44,'无人机起飞，无人车驶向另一侧通道。'),
 (44,50,'空地平台沿两侧通道前往异常点。'),
 (50,57,'无人机在 7 号节点旁悬停，拍摄第一块试板。'),
 (57,64,'第一块试板检出裂缝。'),
 (64,67,'无人车接近检测点。'),
 (67,71,'无人车在裂缝试板前驻停。'),
 (71,77,'地面试板的裂缝识别结果为示意。'),
 (77,84,'无人机到达 9 号节点，拍摄第二块试板。'),
 (84,91,'同一帧图像中检出裂缝与剥落。'),
 (91,97,'完成三处巡检，空地平台沿原路返回。'),
 (97,100,'无人车返回起点。'),
 (100,104,'无人机在起飞点着陆。'),
 (104,109,'检测结果汇入监测前端，生成各节点的采样调整指令。'),
 (109,116,'检出病害后缩短目标采样周期，提高监测频率。'),
 (116,120,'实现固定感知、空地巡检与自适应监测的协同闭环。')]
def srt():
 def ts(t):return f'00:{t//60:02}:{t%60:02},000'
 (ASSET/'联调实验_中文字幕.srt').write_text('\n\n'.join(f'{i+1}\n{ts(a)} --> {ts(b)}\n{s}' for i,(a,b,s) in enumerate(lines))+'\n',encoding='utf-8-sig')
def line(im,pts,c=LINE,w=2):ImageDraw.Draw(im).line(pts,c,w)
def cover(im,w,h,cx=.5,cy=.5):
 if im.size==(w,h):return im
 return ImageOps.fit(im,(w,h),method=Image.Resampling.BILINEAR,centering=(cx,cy))
@lru_cache(8)
def gradient(w,h,top):
 a=np.arange(h)/h
 if top:a=1-a
 m=Image.fromarray((a**1.5*242).astype('uint8')[:,None]).resize((w,h))
 return m
def shade(im,y,h,top=False):
 im.paste('#020d19',(0,y,im.width,y+h),gradient(im.width,h,top))
def header(im,t,k,txt=None,sub=None):
 label(im,74,64,f'{k:02}',34,CYAN,740)
 line(im,(136,45,136,85),LINE,3)
 label(im,165,64,txt or TITLES[k],35,WHITE,660)
 if sub:label(im,1848,65,sub,27,MUT,480,'r')
 line(im,(72,118,1848,118))
 line(im,(72,117,72+1776*t/120,117),CYAN,4)
def caption(im,t):
 if EDIT:return
 a,b,s=next(v for v in lines if v[0]<=t<v[1])
 d=ImageDraw.Draw(im)
 shade(im,863,217)
 label(im,960,1003,s,37,WHITE,570,'c')
def intro(im,t):
 im=im.copy()
 shade(im,713,367)
 a=ease((t-.1)/1.1)
 line(im,(86,869,86+1720*a,869),'#86cddc',2)
 label(im,80,945+(1-a)*24,'空地协同隧道风险监测与自主巡检联调实验',69,WHITE,720)
 return im
def chart(im,t,x,y,w,h):
 d=ImageDraw.Draw(im);left=x+90;right=x+w-30
 for r in [0,.25,.5,.75,1]:
  yy=y+h*(1-r)
  d.line((left,yy,right,yy),LINE,2)
  label(im,left-16,yy,f'{r:.0%}',23,MUT,520,'r')
 last=min(t,25)
 for j,(i,col) in enumerate([(7,CYAN),(4,GOLD),(9,'#c2a6ff')]):
  v=next(v for v in nodes if v[0]==i)
  pts=[(left+(s-14)*(right-left)/11,y+h*(1-risk(v,s))) for s in np.linspace(14,last,320)]
  d.line(pts,fill=col,width=5,joint='curve')
  dot(d,*pts[-1],6,col)
  xx=x+46+j*((w-12)//3)
  d.line((xx,y+h+60,xx+30,y+h+60),col,6)
  label(im,xx+43,y+h+59,f'{i} 号    {risk(v,last):.0%}',29,col,640)
  label(im,xx+43,y+h+103,config['曲线类型'][str(i)],26,MUT,500)
def deployment(im,t):
 x=96
 label(im,x,224,'固定节点传感器配置',52,WHITE,700)
 label(im,x,318,'传感器组合',28,MUT,530)
 label(im,676,318,'节点编号',28,MUT,530,'c')
 label(im,958,318,'数量',28,MUT,530,'r')
 line(im,(x,364,960,364),LINE,2)
 for j,g in enumerate(config['节点配置']):
  y=420+j*110
  label(im,x,y,g['传感器'],34,WHITE,560)
  label(im,676,y,'、'.join(str(k) for k in g['编号']),32,CYAN,590,'c')
  label(im,958,y,f"{len(g['编号'])} 个",32,WHITE,560,'r')
  line(im,(x,y+55,960,y+55),LINE,2)
def deployvideo(im,t,shotim):
 # 竖屏原片保持比例，与风险图并列
 im.paste(cover(shotim,464,824),(80,143))
 if t<19:
  label(im,756,299,'固定节点',56,WHITE,700)
  label(im,756,396,'振动监测与无线传输',34,CYAN,540)
  line(im,(756,476,1740,476))
  label(im,756,568,'现场模拟',28,MUT)
  label(im,756,656,'在传感器附近施加振动',46,WHITE,620)
  label(im,756,745,'观察节点风险值随扰动变化',32,MUT)
 else:
  label(im,644,241,'节点风险变化',48,WHITE,680)
  chart(im,t,630,364,1168,370)
def dispatch(im,t):
 x=94
 if t<30:
  label(im,x,245,'三处风险异常',57,WHITE,700)
  label(im,x,344,'3 个节点出现异常，其余 7 个保持正常',31,MUT)
  chart(im,t,79,455,942,303)
  label(im,x,929,'监测时段    /    施加扰动前至巡检启动前',25,MUT)
 else:
  label(im,x,230,'风险信息无线传输',54,WHITE,700)
  label(im,x,321,'固定节点向空地平台发送异常位置与风险值',31,MUT)
  for j,(tit,c,desc) in enumerate([('无人机',CYAN,'7 号、9 号节点'),('无人车',GOLD,'4 号节点')]):
   y=469+j*158
   line(im,(x,y-40,x,y+40),c,6)
   label(im,x+30,y,tit,39,c,660)
   label(im,x+268,y,desc,36,WHITE,560)
   label(im,935,y,'已接收' if t>=31.4+j*.7 else '传输中',29,GREEN if t>=31.4+j*.7 else MUT,550,'r')
  line(im,(x,756,955,756))
  label(im,x,851,'任务状态',30,MUT)
  label(im,x+254,851,'确认出发' if t>36.7 else ('等待启动确认' if t>33 else '分配检测点'),42,GREEN if t>36.7 else WHITE,660)
def evidence(i,t):
 im=bg.copy();a={7:57,4:71,9:84}[i];j=order.index(i)
 car=i==4;col=GOLD if car else CYAN
 phase=ease((t-a-.5)/1.8)
 header(im,t,j+5,('无人车' if car else '无人机')+f'视觉核验    /    {i} 号节点',('现场画面  ·  裂缝识别示意' if car else '机载相机  ·  实测分割'))
 raw,seg=proof(i)
 # 原图与分割图同一范围，逐步揭示分割区域
 w,h=raw.size;xx=round(w*phase)
 im.paste(raw,(72,229))
 if xx>0:im.paste(seg.crop((0,0,xx,h)),(72,229))
 if 0<xx<w:line(im,(72+xx,229,72+xx,229+h),WHITE,3)
 label(im,72,178,'现场试板' if car else '原始画面',27,MUT,500)
 label(im,72+w,178,'裂缝示意' if car else '分割叠加',27,col,580,'r')
 x=1324
 label(im,x,288,'病害类别' if not car else '病害类别（示意）',30,MUT,520)
 label(im,x,386,info[str(i)]['类别'],53,WHITE,700)
 line(im,(x,485,1848,485))
 label(im,x,562,'驻停点坐标（示意）' if car else '悬停点坐标（实测）',31,col,590)
 coords=coordinates(i)
 text='（'+'，'.join(f'{q:.2f}'.replace('-', '−') for q in coords)+'）'
 label(im,x-12,659,text,36,WHITE,610)
 label(im,x,763,'地图平面坐标，单位为米' if car else '飞行局部坐标，单位为米',26,MUT,480)
 caption(im,t)
 return im
@lru_cache(3)
def proof(i):
 if i!=4:
  cid=info[str(i)]['图像编号']
  pair=[Image.open(MISSION/'captures'/(cid+suffix+'.jpg')).convert('RGB') for suffix in ('_raw','')]
  return tuple(p.crop((0,36,p.width,p.height)).resize((1196,640),Image.Resampling.LANCZOS) for p in pair)
 import io
 raw=Image.open(io.BytesIO(sp.check_output(ff('-ss',1.7,'-i',shot(8),'-frames:v',1,'-f','image2pipe','-c:v','png','-')))).convert('RGB')
 overlay=raw.copy();d=ImageDraw.Draw(overlay)
 for poly in [[(280,277),(299,286),(307,289),(321,288),(329,293),(337,306),(346,325),(353,332),(363,328),(373,329),(385,324)],[(353,332),(355,344),(350,374)]]:
  d.line(poly,RED,5,joint='curve')
 return tuple(im.crop((91,90,919,533)).resize((1196,640),Image.Resampling.LANCZOS) for im in (raw,overlay))

def feedback(im,t):
 x=94
 if t<109:
  label(im,x,226,'视觉结果回传',53,WHITE,710)
  label(im,x,312,'监测前端汇总识别结果，向对应节点下发采样指令',31,MUT)
  for j,i in enumerate(order):
   y=462+j*137
   label(im,x,y,f'{i} 号节点',34,CYAN if i!=4 else GOLD,650)
   label(im,x+250,y,info[str(i)]['类别'],36,WHITE,610)
   label(im,x+870,y,'车端示意' if i==4 else '机载实测',29,GOLD if i==4 else MUT,540,'r')
   line(im,(x,y+64,x+870,y+64))
  label(im,x,910,'两张无人机分割图已上传至监测前端',30,GREEN,580)
 elif t<116:
  label(im,x,227,'检出病害后加密监测',50,WHITE,690)
  for j,(a,s) in enumerate([(0,'点位'),(225,'核验前'),(554,'核验后')]):
   label(im,x+a,340,s,28,MUT)
  for j,i in enumerate(order):
   y=439+j*150
   c=CYAN if i!=4 else GOLD
   before,after=scores(i)
   label(im,x,y,f'{i} 号',33,c,650)
   label(im,x+225,y,f'{before} 毫秒',35,WHITE,570)
   line(im,(x+431,y,x+507,y),MUT,3);line(im,[(x+494,y-10),(x+507,y),(x+494,y+10)],MUT,3)
   label(im,x+554,y,f'{after} 毫秒',37,GREEN,670)
   for originx,period,color in [(x+224,before,MUT),(x+555,after,GREEN)]:
    yy=y+60;line(im,(originx,yy,originx+210,yy),LINE)
    k=0
    while k*period<3000:
     px=originx+k*period*.07
     line(im,(px,yy,px,yy-21),color if (t-109)*1000%3000>k*period else '#456475',4);k+=1
  label(im,x,897,'目标采样周期示意    每行脉冲对应相同的三秒时窗',26,MUT)
 else:
  label(im,x,245,'空地协同巡检',59,WHITE,720)
  for j,(s,r,c) in enumerate([('固定节点','10 个',GREEN),('异常点核验','空中 2 处    地面 1 处',WHITE),('任务状态','两平台均已返回',CYAN)]):
   y=434+144*j
   label(im,x,y,s,32,MUT,560)
   label(im,x+306,y,r,39,c,650)
   line(im,(x,y+71,x+870,y+71))
  label(im,x,887,'无人机航迹按任务重建，车端轨迹与识别为示意',27,MUT)
def legend(im):
 line(im,(1130,962,1175,962),CYAN,5)
 label(im,1190,961,'无人机  任务记录重建',24,CYAN,540)
 dashed(ImageDraw.Draw(im),[(1515,962),(1560,962)],GOLD,5)
 label(im,1575,961,'无人车  轨迹'+info['无人车轨迹来源'],24,GOLD,540)
def monitoring(t,footage,mapim):
 im=bg.copy();k=next(i for i in range(11) if CHAPS[i]<=t<CHAPS[i+1])
 subtitle='节点位置与风险值示意' if t<30 else ('低功耗远距离无线通信  ·  啁啾扩频  ·  调度示意' if t<39 else ('风险值与点位布设示意' if t<104 else ('无线反馈与采样调整示意' if t<116 else '隧道联调实验')))
 header(im,t,k,sub=subtitle)
 if 14<=t<25:
  deployvideo(im,t,footage)
 else:
  if 39<=t<104:
   im.paste(mapim.resize((706,800),Image.Resampling.BILINEAR),(1110,132));legend(im)
  else:im.paste(mapim.resize((742,840),Image.Resampling.BILINEAR),(1096,132))
  if t<14:deployment(im,t)
  elif t<39:dispatch(im,t)
  elif t>=104:feedback(im,t)
  elif 44<=t<50 or 91<=t<97:
   for j,img in enumerate(footage):
    y=144+j*408;im.paste(cover(img,962,394,.5,.46),(74,y))
  elif 80<=t<84:
   im.paste(cover(footage,452,804),(74,142))
   label(im,592,380,'9 号节点',48,CYAN,670);label(im,592,482,'第二块试板',38,WHITE,650)
   label(im,592,573,'悬停采集图像',31,MUT)
  else:
   ac=t<64 or t>=77;col=CYAN if ac else GOLD
   title,small=next((a,b) for stop,a,b in [(44,'无人机起飞','起点'),(57,'接近第一块试板','7 号节点'),(67,'接近检测点',''),(71,'驻停拍摄裂缝试板','4 号节点示意'),(80,'前往第二处检测点',''),(98,'返回起点','空地平台')] if t<stop)
   label(im,74,221,title,42,WHITE,660);label(im,1036,221,small,31,col,620,'r')
   im.paste(cover(footage,966,544),(74,311))
   if 64<=t<67:
    # 暗光画面中只取有照明的行进区域。
    im.paste(cover(footage.crop((275,102,675,327)),966,544),(74,311))
 if EDIT:return im
 if t>=25 and t<104:
  label(im,76,1005,next(v[2] for v in lines if v[0]<=t<v[1]),32,WHITE,540)
 elif t>=104 or t<14 or 14<=t<25:
  label(im,76,1011,next(v[2] for v in lines if v[0]<=t<v[1]),32,WHITE,540)
 return im
def full(t,footage):
 if t<7:return intro(footage,t)
 im=cover(footage,1920,1080).copy()
 caption(im,t);return im
def fade(im,t):
 v=min(1,t/.33,(120-t)/.55)
 if v<1:im=Image.blend(Image.new('RGB',im.size,BG),im,max(.055,v))
 return im





