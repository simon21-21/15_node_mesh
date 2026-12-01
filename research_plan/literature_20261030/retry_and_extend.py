from download_pool import *
from build_pool import normal
pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'))
proteus=next(r for r in pool if r['title'].startswith('Proteus:'));proteus['pdf_url']='https://lyimeng23.github.io/assets/files/proteus.pdf'
fd=next(r for r in pool if r['title']=='Fully Differentiable Adaptive Informative Path Planning');fd['pdf_url']='https://webpages.charlotte.edu/sakella/papers/JakkalaAkella_ICRA2025.pdf'
def add(title,pdf,venue,year,doi=None,cat='A_systems'):
 if any(normal(r['title'])==normal(title) for r in pool):return
 pool.append(dict(pool_id=f'Q{len(pool)+1:03d}',title=title,pdf_url=pdf,venue=venue,year=year,doi=doi,category=cat,source='primary_author',priority=0,landing_url='https://doi.org/'+doi if doi else pdf))
add('Penalty Upon Decision: A Metric to Quantify Decision Costs in Status Update Systems','https://bpb-us-e1.wpmucdn.com/blogs.gwu.edu/dist/4/4952/files/2026/02/2026-Peng-ToN-PuD.pdf','IEEE Transactions on Networking',2026)
add('Fully differentiable sensor placement and informative path planning','https://journals.sagepub.com/doi/pdf/10.1177/02783649251384993','The International Journal of Robotics Research',2026,'10.1177/02783649251384993','B_mobile')
(ROOT/'pool.json').write_text(json.dumps(pool,ensure_ascii=False,indent=2),encoding='utf8')
bad=[]
for fn in ['download_results.json','download_supplement_results.json']:
 if (ROOT/fn).exists():
  bad += [x['pool_id'] for x in json.loads((ROOT/fn).read_text(encoding='utf8')) if x['status'] not in ['downloaded']]
jobs=[r for r in pool if r['pool_id'] in set(bad) or int(r['pool_id'][1:])>224]
results=[]
with concurrent.futures.ThreadPoolExecutor(4) as ex:
 for f in concurrent.futures.as_completed([ex.submit(download,r) for r in jobs]):
  v=f.result();results.append(v);print(json.dumps(v,ensure_ascii=False),flush=True)
  (ROOT/'download_retry_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
