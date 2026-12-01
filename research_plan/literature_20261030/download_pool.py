import sys, os
sys.path.insert(0,r'C:\Users\13308\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\Lib\site-packages')
from harvest import *
import hashlib, io
from pypdf import PdfReader
(ROOT/'pdf_pool').mkdir(exist_ok=True);(ROOT/'text_pool').mkdir(exist_ok=True)
def download(r):
 q=r['pool_id'];p=ROOT/'pdf_pool'/f'{q}.pdf';out=dict(pool_id=q,title=r['title'])
 try:
  if not p.exists():
   u=r.get('pdf_url')
   if not u:return dict(out,status='no_url')
   if 'dl.acm.org' in u:return dict(out,status='publisher_access_limited')
   part=p.with_suffix('.part')
   for attempt in range(4):
    start=part.stat().st_size if part.exists() else 0
    try:
     resp=requests.get(u,timeout=(20,40),stream=True,headers={'Range':f'bytes={start}-'} if start else {})
     if resp.status_code not in [200,206]:return dict(out,status='not_pdf',http_status=resp.status_code)
     append=start>0 and resp.status_code==206
     with part.open('ab' if append else 'wb') as fh:
      for chunk in resp.iter_content(262144):fh.write(chunk)
     if not part.read_bytes().startswith(b'%PDF'):return dict(out,status='not_pdf',http_status=resp.status_code,bytes=part.stat().st_size)
     part.replace(p);break
    except requests.RequestException:
     if attempt==3:raise
     time.sleep(2+attempt)
  reader=PdfReader(str(p));n=len(reader.pages)
  if n<4:return dict(out,status='too_short',pages=n)
  txt='\n\n'.join(f'\n--- PAGE {i+1} ---\n'+(page.extract_text() or '') for i,page in enumerate(reader.pages))
  (ROOT/'text_pool'/f'{q}.txt').write_text(txt,encoding='utf8',errors='replace')
  norm=lambda s: re.sub(r'[^a-z0-9]','',s.lower())
  title_match=norm(r['title']) in norm(txt[:6000])
  # A visual/metadata review resolves legitimate formatting differences later.
  return dict(out,status='downloaded',pages=n,bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),text_chars=len(txt),title_match=title_match,pdf_url=r.get('pdf_url'))
 except Exception as e:return dict(out,status='error',error=str(e)[:300])
if __name__=='__main__':
 pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'))
 results=[]
 with concurrent.futures.ThreadPoolExecutor(6) as ex:
  fs=[ex.submit(download,r) for r in pool if r.get('pdf_url') and 'dl.acm.org' not in r['pdf_url']]
  for f in concurrent.futures.as_completed(fs):
   r=f.result();results.append(r);print(json.dumps(r,ensure_ascii=False),flush=True)
   (ROOT/'download_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
