from finish import *
from panels import *
import io
def highlights():
 out=BASE/'重点片段'
 out.mkdir(exist_ok=True)
 for a,b,p,name in [(14,30,23,'三处异常与风险曲线'),(116,126,122,'单点与三点自主选点'),(64,77,72.6,'无人车裂缝分割'),(104,116,113,'固定节点采样反馈')]:
  sp.run(ff('-ss',a,'-i',master,'-t',b-a,'-map','0:v','-map','0:a','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart',out/(name+'.mp4')),check=True)
  assert int(probe(out/(name+'.mp4'))['streams'][0]['nb_frames'])==(b-a)*30
  sp.run(ff('-ss',p,'-i',master,'-frames:v',1,'-q:v',1,out/(name+'.jpg')),check=True)
 report=[]
 for k,(a,b,name,source,start,stop,rot,_) in enumerate(CUTS):
  j=[n for n,c in enumerate(CUTS) if c[0]<=a<c[1]].index(k)
  if a in [0,97,100]:x,y=1896,19
  elif a==14:x,y=648+600*j,230
  elif a==116:x,y=944+904*j,260
  elif a in [44,91]:x,y=1036,144+408*j
  elif a==80:x,y=526,142
  else:x,y=1040,311
  ref=Image.new('RGB',(1920,1080),BG)
  speed(ref,a,x,y,j)
  region=(x-107,y+20,x-26,y+61)
  comp=np.asarray(ref.crop(region)).astype(float)
  buf=sp.check_output(ff('-ss',(a+b)/2,'-i',master,'-frames:v',1,'-f','image2pipe','-c:v','png','-'))
  pic=Image.open(io.BytesIO(buf)).convert('RGB')
  sr=np.asarray(pic.crop(region)).astype(float)
  hot=comp[:,:,0]>160
  dark=(comp[:,:,0]<30)&(np.indices(hot.shape)[1]>44)
  assert sr[hot].mean()>175 and sr[dark].mean()<65, name
  report.append([name,round((stop-start)/(b-a),3),speed_text((stop-start)/(b-a)),x,y,round(float(sr[hot].mean()),1)])
 dump(QA/'成片倍速核对.json',report)
 print(len(report),'路实拍倍速已核对')
if __name__=='__main__':highlights()
