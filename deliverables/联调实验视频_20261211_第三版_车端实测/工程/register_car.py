"""Estimate one planar rigid transform from the archived occupancy map and front-end cloud."""
from base import *
import re
def align():
 m=(DATA/'map.yaml').read_text()
 ox,oy,_=json.loads(re.search(r'origin: (\[.*\])',m)[1])
 res=float(re.search(r'resolution: (\S+)',m)[1])
 a=np.asarray(Image.open(DATA/'map.pgm'))
 py,px=np.where(a==0)
 x=ox+(px+.5)*res;y=oy+(a.shape[0]-py-.5)*res
 pick=(y<1.52)&(y>-1.55)&(x>-1.9)&(x<14.85)
 x,y=x[pick],y[pick]
 nav=read(FRONT/'navigation.json')
 X,Y,Z=np.fromfile(FRONT/'cave-points.bin',np.float32).reshape(-1,3).T
 gx=np.clip(((X-nav['origin'][0])/nav['resolution']).astype(int),0,nav['width']-1)
 gy=np.clip(((Y-nav['origin'][1])/nav['resolution']).astype(int),0,nav['height']-1)
 h=Z-np.asarray(nav['floor'])[gy*nav['width']+gx]
 use=(h>.26)&(h<2.05)&(Y>1.3)
 X,Y=X[use],Y[use]
 n=640;step=.04
 def field(x,y):
  a=np.zeros((n,n))
  np.add.at(a,(np.rint(y/step).astype(int)+160,np.rint(x/step).astype(int)+120),1)
  return np.fft.rfft2(np.minimum(a,1))
 freq=np.fft.fftfreq(n)[:,None]**2+np.fft.rfftfreq(n)[None,:]**2
 ref=field(X,Y)*np.exp(-2*np.pi**2*freq*(.10/step)**2)
 best=None
 for deg in np.arange(-7.,7.01,.125):
  r=math.radians(deg);c,s=math.cos(r),math.sin(r)
  q=np.fft.irfft2(ref*np.conj(field(x*c-y*s,x*s+y*c)))
  win=np.roll(q,50,axis=1)[54:101,:101];j,i=np.unravel_index(win.argmax(),win.shape)
  ans=(float(win[j,i]),float(deg),(int(i)-50)*step,(int(j)+54)*step)
  if best is None or ans[0]>best[0]:best=ans
 _,deg,dx,dy=best
 r=math.radians(deg);c,s=math.cos(r),math.sin(r)
 pts=np.column_stack([x*c-y*s+dx,x*s+y*c+dy])
 dist=np.concatenate([np.sqrt(((X[None,:]-p[:,0,None])**2+(Y[None,:]-p[:,1,None])**2).min(axis=1)) for p in np.array_split(pts,30)])
 out={'平移米':[dx,dy],'旋转度':deg,'匹配栅格数':len(x),'近邻距离中位数米':float(np.median(dist)),'二十厘米内比例':float((dist<=.20).mean())}
 print(out);dump(DATA/'车端底图配准.json',out)
 g=np.loadtxt(DATA/'trajectory.csv',delimiter=',',skiprows=1)
 print(np.column_stack([g[:,1],g[:,5]*c-g[:,6]*s+dx,g[:,5]*s+g[:,6]*c+dy])[::125].round(3))
if __name__=='__main__':align()
