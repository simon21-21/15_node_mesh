from records import *
from functools import lru_cache
from math import sin,cos,pi
BG='#071521';WHITE='#f2f8ff';MUT='#acc4d7';LINE='#284457';CYAN='#53dffb';GOLD='#ffca69';RED='#ff716a';GREEN='#55e2b1'
def ease(x):
 x=min(max(0,x),1);return x*x*(3-2*x)
@lru_cache(128)
def font(n,w):
 f=ImageFont.truetype('C:/Windows/Fonts/NotoSansSC-VF.ttf',n);f.set_variation_by_axes([w]);return f
@lru_cache(2100)
def glyph(s,n,w):
 f=font(n,w);a,b,c,d=f.getbbox(s,anchor='lm')
 m=Image.new('L',(max(1,c-a+6),max(1,d-b+6)))
 ImageDraw.Draw(m).text((3-a,3-b),s,font=f,anchor='lm',fill=255)
 return m,a-3,b-3,c-a
def label(im,x,y,s,n=30,c=WHITE,w=500,anchor='l'):
 m,a,b,width=glyph(str(s),n,w)
 x=round(x+a-{'l':0,'c':.5,'r':1}[anchor]*width);y=round(y+b)
 im.paste(c,(x,y,x+m.width,y+m.height),m)
def dot(d,x,y,r,c,out=None,w=1):
 d.ellipse((x-r,y-r,x+r,y+r),fill=c,outline=out,width=w)
def mix(c,d,p):
 return tuple(int(int(c[i:i+2],16)*(1-p)+int(d[i:i+2],16)*p) for i in (1,3,5))
def grid(w,h):
 y,x=np.ogrid[:h,:w];v=np.exp(-((x/w-.48)**2*5+(y/h-.44)**2*3))
 a=np.array([6,17,28])+v[:,:,None]*np.array([6,18,22])
 im=Image.fromarray(a.astype('uint8'));d=ImageDraw.Draw(im)
 for y in range(20,h,40):
  for x in range(20,w,40):d.point((x,y),'#335063')
 return im
def dashed(d,pts,c,width=4,unit=15):
 pos=0
 for (a,b),(x,y) in zip(pts,pts[1:]):
  length=math.hypot(x-a,y-b)
  if length<.01:continue
  i=-pos
  while i<length:
   f=max(0,i)/length;g=min(length,i+unit*.61)/length
   if g>f:d.line((a+(x-a)*f,b+(y-b)*f,a+(x-a)*g,b+(y-b)*g),c,width)
   i+=unit
  pos=(pos+length)%unit
site=read(FRONT/'site-constraints.json')
nav=read(FRONT/'navigation.json')
# 用前端 navigation.js 的双线性地坪插值和 showcase.js 的离地高度筛选。
def floorAt(x,y):
 gx=(x-nav['origin'][0])/nav['resolution']-.5;gy=(y-nav['origin'][1])/nav['resolution']-.5
 ix=np.floor(gx).astype(int);iy=np.floor(gy).astype(int);tx=gx-ix;ty=gy-iy
 floors=np.asarray(nav['floor']).reshape(nav['height'],nav['width'])
 def v(x,y):return floors[y.clip(0,nav['height']-1),x.clip(0,nav['width']-1)]
 return (v(ix,iy)*(1-tx)+v(ix+1,iy)*tx)*(1-ty)+(v(ix,iy+1)*(1-tx)+v(ix+1,iy+1)*tx)*ty
X,Y,Z=np.fromfile(FRONT/'cave-points.bin',np.float32).reshape(-1,3).T
H=Z-floorAt(X,Y)
sel=(H<3.35)&(H>-.65)
X,Y,Z,H=[a[sel] for a in (X,Y,Z,H)]
colors=np.array([47,89,110])+np.clip(H[:,None]*.45,0,1)*np.array([124,128,124])
colors=colors.astype('uint8')
MW,MH=784,888
plain=grid(MW,MH)
def project(x,y,z=0,spin=0):
 a=spin*.39
 along=(x-6)*cos(a)-y*sin(a);across=y*cos(a)+(x-6)*sin(a)
 scale=52-12*spin
 return MW/2-across*scale,465-along*(36-10*spin)-z*(23+7*spin)
@lru_cache(2)
def cloud(rot):
 im=plain.copy();d=ImageDraw.Draw(im)
 pr=lambda x,y,z=0:project(x,y,z,rot)
 for key in ['outer_boundary','partition_wall']:
  pts=[pr(*p) for p in site[key]]
  d.polygon(pts,'#153549' if key=='outer_boundary' else '#0b1d2b','#4b768c',width=2)
  d.line([pr(x,y,2.4) for x,y in site[key]],fill='#2c4e65',width=1)
 x,y=pr(X,Y,Z)
 x=x.astype(int);y=y.astype(int)
 a=np.array(im)
 for i,j in [(0,1),(1,0),(1,1),(0,0)]:
  xx=(x+i).clip(0,MW-1);yy=(y+j).clip(0,MH-1)
  a[yy,xx]=colors if i+j==0 else colors*.64
 return Image.fromarray(a)
def risk(v,t):
 i,x,y,lo,hi,u=v
 if hi==lo:return lo
 mode=config['曲线类型'][str(i)]
 # 示意时序：扰动前保留轻微基线波动，在巡检开始前稳定到示例峰值。
 if t<u:
  return lo+.005*sin(4.4*t+i)+.0025*sin(11.6*t-i)
 dt=t-u
 if mode=='突变':
  q=ease(dt/.13)
  val=lo+(hi-lo)*q+.044*q*math.exp(-dt/.7)*sin(9*dt)
 elif mode=='快速上升':
  q=1-math.exp(-1.56*dt**1.32)
  val=lo+(hi-lo)*q+.014*q*sin(4.3*dt)
 else:
  q=(t-u)/(25-u)
  q=min(1,q)
  val=lo+(hi-lo)*(.27*q+.73*ease(q))+.011*sin(3.2*dt)*sin(pi*q)
 return val+(hi-val)*ease((t-24)/1.0)
def mapframe(t):
 spin=1-ease((t-7)/3.8)
 im=cloud(spin).copy();d=ImageDraw.Draw(im)
 pr=lambda x,y,z=0:project(x,y,z,spin)
 for j,k in enumerate(['左侧','右侧']):
  side=1 if j else -1
  for m,v in enumerate(config[k]):
   i,x,y,lo,hi,u=v
   e=ease((t-7.6-m*.67-j*.23)/.6)
   if e==0:continue
   r=risk(v,t);active=r>=limit
   col=RED if active else GREEN
   px,py=pr(x,y);h=(7+68*r)*e
   if active:
    p=(t*.72+i*.13)%1
    d.ellipse((px-20-p*33,py-13-p*23,px+20+p*33,py+13+p*23),outline=mix(RED,BG,p*.87),width=3)
    d.line((px,py,px,py-h),fill='#983d43',width=17)
    d.line((px-3,py,px-3,py-h),fill=RED,width=9)
   yy=py-h
   dot(d,px,yy,round(10*e),BG,col,3);dot(d,px,yy,round(5*e),col)
   if e<.65:continue
   x1=MW-128 if j else 128
   y1=py-12
   d.line([(px+side*11,yy),(px+side*26,yy),(x1-side*14,y1),(x1,y1)],fill=col if active else '#729aab',width=2)
   label(im,x1+side*9,y1,f'{i}号',26,WHITE,620,'l' if j else 'r')
   if active and t<39:label(im,x1+side*9,y1+33,f'{r:.0%}',24,col,680,'l' if j else 'r')
   if 30<=t<38 or 104<=t<109.5:
    if not active:continue
    reverse=t>=104
    end=pr(*(ground[0,1:3] if j==0 else air[0,1:3]))
    col=GOLD if not j else CYAN
    pts=[(px+(end[0]-px)*q+side*62*sin(q*pi),yy+(end[1]-yy)*q) for q in np.linspace(0,1,55)]
    dashed(d,pts,col,2,11)
    q=((t*.46+m*.14)%1);q=1-q if reverse else q
    dot(d,*pts[round(q*54)],8,WHITE,col,3)
 if t>=30:
  for k,col in [('地',GOLD),('空',CYAN)]:
   path,p=track(t,k)
   pts=[pr(*a) for a in path]
   if len(pts)>1:
    d.line(pts,fill='#061824',width=10,joint='curve')
    if k=='地':d.line(pts,col,width=5,joint='curve')
    else:d.line(pts,fill=col,width=6,joint='curve')
   x,y=pts[-1]
   dot(d,x,y,23,BG,col,3)
   if k=='地':
    a=p[2];d.polygon([(x-15*sin(a+s),y-15*cos(a+s)) for s in [0,2.34,pi,3.94]],fill=col)
    d.line((x-8*sin(a),y-8*cos(a),x+10*sin(a),y+10*cos(a)),col,7)
   else:
    for i in [-1,1]:
     for j in [-1,1]:
      d.line((x,y,x+i*9,y+j*9),col,3);dot(d,x+i*9,y+j*9,4,col)
    dot(d,x,y,5,col)
 label(im,MW//2,852,'隧道入口',25,MUT,500,'c')
 return im
if __name__=='__main__':
 for t in [8,13,26,33,49,68,86,96,111]:mapframe(t).save(QA/f'地图{t}.png')

