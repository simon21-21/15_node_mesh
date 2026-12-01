from harvest import *
from difflib import SequenceMatcher
from build_pool import normal
(ROOT/'citation_metadata').mkdir(exist_ok=True)
def fetch_citation(r):
 q=r['pool_id'];p=ROOT/'citation_metadata'/f'{q}.json'
 try:
  if p.exists():cr=json.loads(p.read_text(encoding='utf8'))
  else:
   if r.get('doi'):u='https://api.crossref.org/works/'+r['doi'];params={}
   else:u='https://api.crossref.org/works';params={'query.title':r['title'],'rows':3,'filter':'from-pub-date:2024-10-30,until-pub-date:2026-10-30'}
   resp=requests.get(u,params=params,timeout=35)
   if resp.status_code!=200:return {'pool_id':q,'status':resp.status_code}
   cr=resp.json()['message']
   if 'items' in cr:
    scored=[(SequenceMatcher(None,normal(r['title']),normal(' '.join(v.get('title',[])))).ratio(),v) for v in cr['items']]
    score,cr=max(scored,key=lambda x:x[0])
    if score<.94:return {'pool_id':q,'status':'title_unmatched'}
   p.write_text(json.dumps(cr,ensure_ascii=False,indent=2),encoding='utf8')
  return {'pool_id':q,'status':'ok','data':cr}
 except Exception as e:return {'pool_id':q,'status':'error','error':str(e)[:100]}
if __name__=='__main__':
 records=json.loads((ROOT/'selected_records.json').read_text(encoding='utf8'));jobs=[r for r in records if not r.get('authors_text')];results=[]
 with concurrent.futures.ThreadPoolExecutor(2) as ex:
  for f in concurrent.futures.as_completed([ex.submit(fetch_citation,r) for r in jobs]):
   v=f.result();results.append(v);print(v['pool_id'],v['status'],flush=True)
   if v['status']=='ok':
    r=next(r for r in records if r['pool_id']==v['pool_id']);c=v['data'];r['authors_text']=' and '.join(' '.join([a.get('given',''),a.get('family','')]).strip() for a in c.get('author',[]));r['doi']=c.get('DOI',r.get('doi'));r['registered_title']=' '.join(c.get('title',[]));r['registered_date']=c.get('published',{}).get('date-parts',[[]])[0]
   (ROOT/'selected_records.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
