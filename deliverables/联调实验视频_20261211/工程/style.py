from scene import *
from PIL import ImageOps
W=1920;HH=1080;EDIT=os.getenv('EDIT_CHAPTERS')=='1'
bg=grid(W,HH)
# 所有字幕与时间码在此维护。画面正文和独立字幕共用内容。
lines=[
 (0,7,'空地协同隧道风险监测与自主巡检联调实验'),
 (7,14,'两侧直道各布设五个固定节点，持续监测隧道状态。'),
 (14,18,'对固定节点附近施加振动，模拟局部异常。'),
 (18,25,'三处风险值先后升高，调度阈值设为 45%。'),
 (25,30,'共发现三处异常，其余七个节点保持正常。'),
 (30,35,'固定节点通过低功耗远距离无线链路发送风险信息。'),
 (35,39,'确认任务后，无人车巡检一处，无人机巡检两处。'),
 (39,44,'无人机起飞，无人车驶向另一侧通道。'),
 (44,50,'空地平台沿两侧通道前往异常点。'),
 (50,57,'无人机在14 号节点旁悬停，拍摄第一块试板。'),
 (57,64,'裂缝区域占整帧图像的 2.90%。'),
 (64,67,'无人车沿左侧通道接近检测点。'),
 (67,71,'无人车在裂缝试板前驻停。'),
 (71,77,'根据现场画面示意车端裂缝识别过程。'),
 (77,84,'无人机到达12 号节点，拍摄第二块试板。'),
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
def badge(im,x,y,txt,c=CYAN,n=26):
 width=glyph(txt,n,630)[3]+38;d=ImageDraw.Draw(im)
 d.rounded_rectangle((x,y-25,x+width,y+25),radius=6,fill='#081726')
 d.rectangle((x,y-25,x+5,y+25),fill=c)
 label(im,x+20,y-1,txt,n,c,630)
def arrow(im,x,y,tx,ty,title,c=CYAN):
 d=ImageDraw.Draw(im)
 d.line([(x,y),(tx-22,ty),(tx,ty)],fill=c,width=3)
 dot(d,x,y,10,BG,c,3);dot(d,x,y,4,c)
 badge(im,int(tx),int(ty),title,c,29)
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
 if t>.57 and t<6.6:
  x=np.interp(t,[0,3.5,5,6.6],[351,349,416,397]);y=np.interp(t,[0,4.4,5.4,6.6],[722,721,704,669])
  arrow(im,x,y-16,x+142,y-120,'无人机')
  x=np.interp(t,[0,3.5,5,6.6],[1204,1205,1263,1256])
  arrow(im,x,445,x+145,342,'无人车',GOLD)
 a=ease((t-.1)/1.1)
 label(im,84,843+(1-a)*32,'隧道现场联调实验     /     2026 年 12 月 11 日',31,CYAN,580)
 line(im,(86,884,86+1720*a,884),'#86cddc',2)
 label(im,80,963+(1-a)*24,'空地协同隧道风险监测与自主巡检',74,WHITE,720)
 return im
def chart(im,t,x,y,w,h,short=False):
 d=ImageDraw.Draw(im)
 left=x+85;right=x+w-160
 for r in [0,.45,1]:
  yy=y+h*(1-r);c='#dfb27b' if r==limit else MUT
  if r==limit:dashed(d,[(left,yy),(right,yy)],c,2,16)
  else:d.line((left,yy,right,yy),LINE,2)
  label(im,left-14,yy,f'{r:.0%}',23,c,520,'r')
 label(im,right+12,y+h*.55,'调度阈值',23,GOLD,500)
 last=min(t,25)
 for j,(i,col) in enumerate([(14,CYAN),(12,'#b69cff'),(8,GOLD)]):
  v=next(v for v in nodes if v[0]==i);pts=[]
  for s in np.linspace(14,last,136):
   r=risk(v,s);pts.append((left+(right-left)*(s-14)/11,y+h*(1-r)))
  d.line(pts,fill=col,width=5,joint='curve')
  dot(d,*pts[-1],6,col)
  xx=x+40+j*(w//3)
  d.line((xx,y+h+63,xx+31,y+h+63),col,6)
  label(im,xx+44,y+h+62,f'{i}号  {r:.0%}',26,col,620)
def deployment(im,t):
 x=100
 label(im,x,233,'隧道固定感知网络',54,WHITE,720)
 label(im,x,326,'通道由激光点云重建，节点按实验布置示意',31,MUT)
 for j,(s,tit,col) in enumerate([('10','固定节点',WHITE),('05','左侧直道',GOLD),('05','右侧直道',CYAN)]):
  xx=x+j*296
  label(im,xx,478,s,81,col,680)
  label(im,xx+4,565,tit,30,MUT,520)
 line(im,(x,635,966,635))
 for j,v in enumerate(nodes):
  i,_,_,r,*_=v;xx=x+(j%5)*178;yy=717+(j//5)*98
  if t<7.6+(j%5)*.67+int(j/5)*.23:continue
  dot(ImageDraw.Draw(im),xx+8,yy,6,GREEN)
  label(im,xx+24,yy,f'{i:02}号',25,MUT)
  label(im,xx+24,yy+37,f'{r*100:g}%',25,WHITE,600)
 label(im,x,933,'初始风险值示意',26,GREEN,550)
def deployvideo(im,t,shotim):
 # 竖屏原片保持比例，与风险图并列
 im.paste(cover(shotim,464,824),(80,143))
 if t<19:
  dt=ease((t-14)/5)
  arrow(im,229+12*dt,450+28*dt,369,347,'振动传感器')
  arrow(im,412+15*dt,584+18*dt,519,576,'无线监测节点',GREEN)
  label(im,756,299,'固定节点',56,WHITE,700)
  label(im,756,396,'振动监测与无线传输',34,CYAN,540)
  line(im,(756,476,1740,476))
  label(im,756,568,'现场模拟',28,MUT)
  label(im,756,656,'在传感器附近施加振动',46,WHITE,620)
  label(im,756,745,'观察节点风险值随扰动变化',32,MUT)
 else:
  label(im,644,241,'节点风险变化',48,WHITE,680)
  label(im,644,317,'触发条件    至少三个节点达到 45%',29,MUT)
  chart(im,t,650,423,1130,344)
def dispatch(im,t):
 x=94
 if t<30:
  label(im,x,245,'三处风险异常',57,WHITE,700)
  label(im,x,344,'10 个节点中，3 个超过阈值，7 个保持正常',31,MUT)
  chart(im,t,79,482,942,276)
  label(im,x,927,'监测时序     扰动前至巡检启动前',26,MUT)
 else:
  label(im,x,230,'风险信息无线传输',54,WHITE,700)
  label(im,x,321,'固定节点向空地平台发送异常位置与风险值',31,MUT)
  for j,(tit,c,desc) in enumerate([('无人机',CYAN,'14 号、12 号节点'),('无人车',GOLD,'8 号节点')]):
   y=469+j*158
   line(im,(x,y-40,x,y+40),c,6)
   label(im,x+30,y,tit,39,c,660)
   label(im,x+268,y,desc,36,WHITE,560)
   label(im,935,y,'已接收' if t>=31.4+j*.7 else '传输中',29,GREEN if t>=31.4+j*.7 else MUT,550,'r')
  line(im,(x,756,955,756))
  label(im,x,851,'任务状态',30,MUT)
  label(im,x+254,851,'确认出发' if t>36.7 else ('等待启动确认' if t>33 else '分配检测点'),42,GREEN if t>36.7 else WHITE,660)
def evidence(i,t):
 im=bg.copy();a={14:57,8:71,12:84}[i];j=order.index(i)
 car=i==8;col=GOLD if car else CYAN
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
 label(im,x,287,'裂缝识别示意' if car else info[str(i)]['类别'],49,WHITE,700)
 line(im,(x,360,1848,360))
 if car:
  label(im,x,444,'无人车驻停核验',32,GOLD,650)
  label(im,x,532,'按试板裂缝走向描绘',29,MUT)
  label(im,x,597,'用于演示结果反馈',29,MUT)
  label(im,x,768,'车端识别结果为示意',29,GOLD,630)
 else:
  label(im,x,424,'分割区域占整帧图像的比例',28,MUT)
  for k,(tit,c,r) in enumerate(zip(['裂缝','剥落'],[RED,GOLD],metrics(i)[:2])):
   y=535+115*k
   dot(ImageDraw.Draw(im),x+10,y,9,c)
   label(im,x+40,y,tit,34,WHITE,580)
   label(im,1844,y,f'{r:.2%}',53,c if r else MUT,670,'r')
  line(im,(x,747,1848,747))
  label(im,x,812,'悬停高度',29,MUT)
  label(im,1844,812,f"{captures[i]['position']['z']:.2f} 米",35,WHITE,600,'r')
 caption(im,t)
 return im
@lru_cache(3)
def proof(i):
 if i!=8:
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
   label(im,x,y,f'{i:02} 号节点',34,CYAN if i!=8 else GOLD,650)
   label(im,x+250,y,info[str(i)]['类别'],36,WHITE,610)
   label(im,x+870,y,'车端示意' if i==8 else '机载实测',29,GOLD if i==8 else MUT,540,'r')
   line(im,(x,y+64,x+870,y+64))
  label(im,x,910,'两张无人机分割图已上传至监测前端',30,GREEN,580)
 elif t<116:
  label(im,x,227,'检出病害后加密监测',50,WHITE,690)
  for j,(a,s) in enumerate([(0,'点位'),(225,'核验前'),(554,'核验后')]):
   label(im,x+a,340,s,28,MUT)
  for j,i in enumerate(order):
   y=439+j*150
   c=CYAN if i!=8 else GOLD
   before,after=scores(i)
   label(im,x,y,f'{i:02} 号',33,c,650)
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
   for j,(img,s,c) in enumerate(zip(footage,['无人机','无人车'],[CYAN,GOLD])):
    y=144+j*408;im.paste(cover(img,962,394,.5,.46),(74,y))
    badge(im,92,y+47,s,c,24)
    if j and t<50:
     dt=t-44
     px=np.interp(dt,[0,.8,1.5,2,2.5,3,3.6,4.1,4.6,5,5.5,5.97],[96,97,111,154,160,165,206,256,261,302,388,423])
     py=np.interp(dt,[0,1,2,3,4.1,5,5.5,6],[267,267,235,225,196,173,162,148])
     arrow(im,px+24,y+py,px+169,y+py-92,'驶入左侧通道',GOLD)
  elif 80<=t<84:
   im.paste(cover(footage,452,804),(74,142))
   label(im,592,380,'12 号节点',48,CYAN,670);label(im,592,482,'第二块试板',38,WHITE,650)
   label(im,592,573,'悬停采集图像',31,MUT)
   arrow(im,389,509,570,714,'试板位置',CYAN)
  else:
   ac=t<64 or t>=77;col=CYAN if ac else GOLD
   title,small=next((a,b) for stop,a,b in [(44,'无人机起飞','起点'),(57,'接近第一块试板','14 号节点'),(67,'左侧通道行进','无人车'),(71,'驻停拍摄裂缝试板','8 号节点示意'),(80,'前往第二处检测点','无人机'),(98,'返回起点','空地平台')] if t<stop)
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
 shade(im,0,164,True)
 badge(im,73,78,'空地平台会合' if t<100 else '无人机着陆',CYAN,30)
 caption(im,t);return im
def fade(im,t):
 v=min(1,t/.33,(120-t)/.55)
 if v<1:im=Image.blend(Image.new('RGB',im.size,BG),im,max(.055,v))
 return im




