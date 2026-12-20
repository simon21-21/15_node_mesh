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

