from harvest import *
from build_pool import normal
(ROOT/'paper_pages').mkdir(exist_ok=True)
class Meta(HTMLParser):
 def __init__(self,s):super().__init__();self.meta={};self.feed(s)
 def handle_starttag(self,t,a):
  a=dict(a)
  if t=='meta' and a.get('name') and a.get('content'):self.meta.setdefault(a['name'],[]).append(a['content'])
def available():
 out={}
 for fn in ['download_results.json','download_supplement_results.json','download_retry_results.json','download_final_results.json']:
  if (ROOT/fn).exists():
   for r in json.loads((ROOT/fn).read_text(encoding='utf8')):
    if r['status']=='downloaded':out[r['pool_id']]=r
 return out
def fetch_one(r):
 q=r['pool_id'];u=r['landing_url'];p=ROOT/'paper_pages'/f'{q}.html'
 try:
  if r['venue'] not in ['NeurIPS','ICML','RSS']:return {'pool_id':q,'status':'not_required'}
  if p.exists():s=p.read_text(encoding='utf8')
  else:
   resp=requests.get(u,timeout=35)
   if resp.status_code!=200:return {'pool_id':q,'status':resp.status_code}
   s=resp.content.decode('utf8');p.write_text(s,encoding='utf8')
  meta=Meta(s).meta
  out={'pool_id':q,'status':'ok','metadata':meta}
  if r['venue']=='NeurIPS':
   m=re.search(r'<h4[^>]*>\s*Abstract\s*</h4>\s*(.*?)<[^>]*h4',s,re.S|re.I)
   if not m:m=re.search(r'<div[^>]*abstract[^>]*>(.*?)</div>',s,re.S|re.I)
   if m:out['abstract']=clean(m[1])
  elif r['venue']=='ICML':
   m=re.search(r'<div id="abstract"[^>]*>(.*?)</div>',s,re.S)
   if m:out['abstract']=clean(m[1])
  else:
   c=clean(s);i=c.find('Abstract:');j=c.find('Download:',i)
   if i>=0:out['abstract']=c[i+9:j if j>i else i+5000]
   bm=re.search(r'AUTHOR\s*=\s*\{([^}]+)\}',s,re.I)
   if bm:out['authors_verified']=bm[1]
   dm=re.search(r'DOI\s*=\s*\{([^}]+)\}',s,re.I)
   if dm:out['doi_verified']=dm[1]
  return out
 except Exception as e:return {'pool_id':q,'status':'error','error':str(e)[:140]}
if __name__=='__main__':
 pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'));ok=available();jobs=[r for r in pool if r['pool_id'] in ok];out=[]
 with concurrent.futures.ThreadPoolExecutor(7) as ex:
  for f in concurrent.futures.as_completed([ex.submit(fetch_one,r) for r in jobs]):
   v=f.result();out.append(v)
   print(v['pool_id'],v['status'],len(v.get('abstract','')),flush=True)
   (ROOT/'enriched_metadata.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
