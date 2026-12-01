from harvest import *
from difflib import SequenceMatcher
(ROOT/'arxiv_searches').mkdir(exist_ok=True)
def norm(s):return re.sub(r'[^a-z0-9]','',s.lower())
def query(r):
 q=r['pool_id'];cache=ROOT/'arxiv_searches'/f'{q}.html'
 try:
  if cache.exists():s=cache.read_text(encoding='utf8')
  else:
   resp=requests.get('https://arxiv.org/search/',params={'query':r['title'],'searchtype':'title','abstracts':'show','order':'-announced_date_first','size':50},timeout=40)
   if resp.status_code!=200:return {'pool_id':q,'status':resp.status_code}
   s=resp.content.decode('utf8');cache.write_text(s,encoding='utf8')
  matches=[]
  for b in s.split('<li class="arxiv-result">')[1:]:
   mt=re.search(r'<p class="title[^\"]*"[^>]*>(.*?)</p>',b,re.S)
   if not mt:continue
   title=clean(mt[1]);score=SequenceMatcher(None,norm(title),norm(r['title'])).ratio()
   ar=re.search(r'href="https://arxiv.org/abs/([^\"]+)"',b)
   if ar and score>.83:matches.append({'title':title,'score':round(score,3),'arxiv_id':ar[1],'context':clean(b)[:5000]})
  if matches:
   best=max(matches,key=lambda x:x['score']);return dict(pool_id=q,status='matched',**best)
  return {'pool_id':q,'status':'no_match'}
 except Exception as e:return {'pool_id':q,'status':'error','error':str(e)[:150]}
if __name__=='__main__':
 pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'))
 jobs=[r for r in pool if r['category']!='C_methods' and (not r.get('pdf_url') or 'dl.acm.org' in r['pdf_url']) and not re.search(r'Workshop|Privacy Risks|Securing|Attacks|Vulnerab|EdgeLoRA|AutoEmbed|IoTPilot|IoTGen|Artificial Tripartite|post.quantum|Defending|Detection and Tracking of Drone|GigaFlex',r['title'],re.I)]
 results=[]
 with concurrent.futures.ThreadPoolExecutor(4) as ex:
  for f in concurrent.futures.as_completed([ex.submit(query,r) for r in jobs]):
   v=f.result();results.append(v);print(json.dumps(v,ensure_ascii=False),flush=True)
   (ROOT/'arxiv_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
 for v in results:
  if v['status']=='matched':
   r=next(r for r in pool if r['pool_id']==v['pool_id']);r.update(pdf_url='https://arxiv.org/pdf/'+v['arxiv_id'],arxiv_id=v['arxiv_id'],arxiv_context=v['context'])
 (ROOT/'pool_resolved.json').write_text(json.dumps(pool,ensure_ascii=False,indent=2),encoding='utf8')
