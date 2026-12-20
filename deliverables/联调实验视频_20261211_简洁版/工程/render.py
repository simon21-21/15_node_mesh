from simple import *
def shotid(t):
 return next((k for k,c in enumerate(CUTS) if c[0]<=t<c[1]),None)
def preview(times,source=None):
 for t in times:
  k=shotid(t)
  img=None
  if k!=None or source:
   img=Image.open(io.BytesIO(sp.check_output(ff('-ss',t if source else t-CUTS[k][0],'-i',source or shot(k),'-frames:v',1,'-c:v','png','-f','image2pipe','-')))).convert('RGB')
  im=img if source else compose(t,k,img)
  im.resize((864,486),Image.Resampling.LANCZOS).save(QA/f'预览{t}.jpg',quality=92)
def render(ks):
 dump(QA/'选点复算.json',cases)
 for n in ks:
  print(n+1,NAMES[n],flush=True)
  start,end=CHAPS[n:n+2]
  out=sp.Popen(ff('-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r',30,'-i','pipe:0','-vf','scale=out_color_matrix=bt709:flags=fast_bilinear,format=yuv420p','-an',*enc(16),chapter(n)),stdin=sp.PIPE)
  last=-1;pr=None
  for frame in range(start*30,end*30):
   t=frame/30;k=shotid(t)
   if k!=last:
    if pr:
     pr.stdout.close();assert pr.wait()==0;pr=None
    if k!=None:
     v=probe(shot(k))['streams'][0];size=v['width'],v['height']
     pr=sp.Popen(ff('-threads',3,'-i',shot(k),'-map','0:v:0','-pix_fmt','rgb24','-f','rawvideo','pipe:1'),stdout=sp.PIPE)
    last=k
   img=Image.frombytes('RGB',size,pr.stdout.read(size[0]*size[1]*3)) if pr else None
   out.stdin.write(compose(t,k,img).tobytes())
  if pr:
   pr.stdout.close();assert pr.wait()==0
  out.stdin.close();assert out.wait()==0
  assert int(probe(chapter(n))['streams'][0]['nb_frames'])==(end-start)*30
if __name__=='__main__':
 if 'preview' in sys.argv:preview([int(j) for j in sys.argv[2:]])
 else:render([int(j)-1 for j in sys.argv[1:]] if len(sys.argv)>1 else range(len(NAMES)))
