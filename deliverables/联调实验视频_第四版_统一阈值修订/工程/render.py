from style import *
import io,time
def sources(t):return [k for k,c in enumerate(CUTS) if c[0]<=t<c[1]]
def build(t,imgs,mp):
 if t<7 or 97<=t<104:im=full(t,imgs[0])
 elif 57<=t<64:im=evidence(7,t)
 elif 71<=t<77:im=evidence(4,t)
 elif 84<=t<91:im=evidence(9,t)
 else:im=monitoring(t,imgs if len(imgs)!=1 else imgs[0],mp)
 return fade(im,t)
def snapshot(t):
 imgs=[Image.open(io.BytesIO(sp.check_output(ff('-ss',t-CUTS[k][0],'-i',shot(k),'-frames:v',1,'-f','image2pipe','-c:v','png','-')))).convert('RGB') for k in sources(t)]
 return build(t,imgs,mapframe(t))
def previews(times):
 for t in times:
  snapshot(t).resize((864,486),Image.Resampling.LANCZOS).save(QA/f'预览{t}.jpg',quality=92)
class Writer:
 def __init__(self,path,size):
  self.path=path
  self.proc=sp.Popen(ff('-f','rawvideo','-pix_fmt','rgb24','-s',f'{size[0]}x{size[1]}','-r',30,'-i','pipe:0','-vf','scale=out_color_matrix=bt709:flags=fast_bilinear,format=yuv420p','-an',*enc(16),path),stdin=sp.PIPE)
 def add(self,img): self.proc.stdin.write(img.tobytes())
 def close(self):
  self.proc.stdin.close()
  if self.proc.wait():raise RuntimeError(self.path)
class Reader:
 def __init__(self,k,t):
  v=probe(shot(k))['streams'][0]
  self.size=v['width'],v['height']
  self.proc=sp.Popen(ff('-threads',3,'-ss',t-CUTS[k][0],'-i',shot(k),'-map','0:v:0','-frames:v',int((min(CUTS[k][1],next(b for b in CHAPS if b>t))-t)*30+.5),'-f','rawvideo','-pix_fmt','rgb24','pipe:1'),stdout=sp.PIPE)
 def get(self):return Image.frombytes('RGB',self.size,self.proc.stdout.read(self.size[0]*self.size[1]*3))
 def close(self):
  self.proc.stdout.close();assert self.proc.wait()==0
def render(ks,export_map=True):
 start=time.time();CH.mkdir(exist_ok=True);export_map=export_map and not EDIT
 if not EDIT:srt()
 for k in ks:
  a,b=CHAPS[k:k+2];readers={}
  print('开始',k+1,TITLES[k],round(time.time()-start,1),flush=True)
  out=Writer(chapter(k),(W,HH))
  if k not in (0,10) and export_map:maps=Writer(FIG/f'{k+1:02}_点云与轨迹.mp4',(MW,MH))
  for n in range(a*30,b*30):
   t=n/30
   keys=sources(t)
   for j in list(readers):
    if j not in keys:readers.pop(j).close()
   for j in keys:
    if j not in readers: readers[j]=Reader(j,t)
   imgs=[readers[j].get() for j in keys]
   mp=mapframe(t) if k not in (0,10) else None
   if k not in (0,10) and export_map:maps.add(mp)
   im=build(t,imgs,mp)
   out.add(im)
  out.close()
  if k not in (0,10) and export_map:maps.close()
  for r in readers.values():r.close()
  assert int(probe(chapter(k))['streams'][0]['nb_frames'])==(b-a)*30
  print('完成',k+1,round(time.time()-start,1),flush=True)
 if EDIT:return
 for i in order:
  raw,seg=proof(i)
  for name,f in [('原图',raw),('车载分割_后处理' if i==4 else '实测分割',seg)]:f.save(FIG/f'{i}号_{name}.png')
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='preview':previews([int(i) for i in sys.argv[2:]])
 else:render([int(s)-1 for s in sys.argv[1:]] if len(sys.argv)>1 else range(len(TITLES)))



