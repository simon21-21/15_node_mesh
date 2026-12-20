from scene import *
from select_demo import cases
def speed_text(v):
 return '半速' if v==.5 else f'x{math.floor(v+.5)}'
def speed(im,t,x,y,j=0):
 cuts=[q for q in CUTS if q[0]<=t<q[1]]
 a,b,_,_,start,stop,*_=cuts[j]
 val=speed_text((stop-start)/(b-a))
 ww=glyph(val,31,710)[3]+38
 d=ImageDraw.Draw(im)
 d.rounded_rectangle((x-ww-15,y+15,x-15,y+67),10,fill='#061622',outline='#869dab',width=1)
 label(im,x-15-ww/2,y+40,val,31,WHITE,710,'c')
types={4:'振动',7:'倾角',9:'湿度'}
def graph(im,i,t,x,y,w,h):
 d=ImageDraw.Draw(im)
 r=risk(nodes[i-1],t)
 u=curves[i]
 col=GOLD if i==4 else CYAN
 target=threshold(i)
 for v in [0,1]:
  yy=y+h*(1-v)
  line2=[(x,yy),(x+w,yy)]
  d.line(line2,LINE,2)
  label(im,x-13,yy,f'{v:.0%}',22,MUT,490,'r')
 yy=y+h*(1-target)
 dashed(d,[(x,yy),(x+w,yy)],'#d38b87',2,14)
 label(im,x-13,yy,f'{target:.0%}',22,'#ffaba4',560,'r')
 def coord(s,v):return (x+(s-14)*w/9,y+h*(1-v))
 pts=[coord(s,v) for s,v in zip(u['成片秒'],u['风险']) if s<=t]
 if i==4 and len(pts)>1:
  pts=[pts[0]]+[item for a,b in zip(pts,pts[1:]) for item in [(b[0],a[1]),b]]
 pts.append(coord(min(23,t),r))
 d.line(pts,fill=col,width=5,joint='curve')
 for p in pts[:-1]:dot(d,*p,3,col)
 dot(d,*pts[-1],7,RED if r>=target else col,WHITE,2)
def triptych(im,t,imgs,cover):
 for j,i in enumerate([4,7,9]):
  x=72+j*600;w=576
  c=GOLD if i==4 else CYAN
  label(im,x,181,f'{i} 号  ·  {types[i]}异常',37,WHITE,690)
  label(im,x+w,181,['无人车巡检点','无人机第 1 点','无人机第 2 点'][j],28,c,560,'r')
  im.paste(cover(imgs[j],w,422,[.5,.66,.5][j],[.66,.5,.99 if t<18 else .94][j]),(x,230))
  speed(im,t,x+w,230,j)
  u=curves[i]
  q=np.searchsorted(u['成片秒'],t,side='right')-1
  raw=u['原始值'][q]
  value=[f'振速  {raw:.2f} 毫米/秒',f'横滚角  {raw:.2f}°',f'相对湿度  {raw:.1f}%'][j]
  label(im,x,705,value,28,MUT,530)
  r=risk(nodes[i-1],t)
  label(im,x+w,705,f'风险  {r:.1%}',30,RED if r>=threshold(i) else WHITE,660,'r')
  graph(im,i,t,x+76,770,w-92,130)
  label(im,x+72,945,f"采集时长约 {round(u['原始秒'])} 秒",23,MUT,460)
  label(im,x+w,945,f'阈值 {limit:.0%}',23,'#ffb5af',530,'r')
def summary_panel(im,t):
 label(im,86,213,'三处异常点定位',52,WHITE,700)
 for j,i in enumerate([4,7,9]):
  y=364+222*j
  color=GOLD if not j else CYAN
  label(im,90,y,f'{i} 号   {types[i]}异常',35,color,630)
  label(im,90,y+60,['无人车','无人机第 1 点','无人机第 2 点'][j],28,MUT,510)
  graph(im,i,t,510,y-30,336,122)
  label(im,1040,y+26,f'{risk(nodes[i-1],t):.1%}',37,RED,700,'r')
  ImageDraw.Draw(im).line((90,y+144,1040,y+144),LINE,2)
def compare(im,t,imgs,cover):
 for j,key in enumerate(['单点','三点']):
  x=72+j*904;w=872
  item=cases[key]
  label(im,x,198,key+'巡检',44,WHITE,710)
  label(im,x+w,199,f"选中 {len(item['程序选点'])} 处",32,CYAN,620,'r')
  im.paste(cover(imgs[j],w,490),(x,260))
  speed(im,t,x+w,260,j)
  label(im,x,811,'输入示例',25,MUT,550)
  label(im,x,902,'程序选点',25,MUT,550)
  d=ImageDraw.Draw(im)
  d.line((x+198,902,x+772,902),LINE,4)
  for m,idx in enumerate([14,12,11]):
   xx=x+238+245*m
   chosen=idx in item['程序选点']
   label(im,xx,810,['近端','中段','远端'][m]+('越线' if item['示例风险'][idx]>=.45 else '正常'),28,RED if chosen else MUT,580,'c')
   dot(d,xx,902,24,BG,CYAN if chosen else '#698091',3)
   if chosen:dot(d,xx,902,14,CYAN)
   else:d.line((xx-10,902,xx+10,902),MUT,3)
