from harvest import *
from build_pool import normal
pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'))
def put(title,pdf,venue=None,year=None,doi=None,category='A_systems',landing=None,source='verified_primary'):
 old=next((r for r in pool if normal(r['title'])==normal(title)),None)
 if old:old.update(pdf_url=pdf);return
 pool.append(dict(pool_id=f'Q{len(pool)+1:03d}',title=title,pdf_url=pdf,venue=venue,year=year,doi=doi,category=category,priority=0,source=source,landing_url=landing or ('https://doi.org/'+doi if doi else pdf)))
for key,pdf in [('scalable_edge','https://arxiv.org/pdf/2504.11843'),('simac','https://arxiv.org/pdf/2503.08726')]:
 r=json.loads((ROOT/'sources'/f'{key}_crossref.json').read_text(encoding='utf8'))['message']['items'][0]
 put(r['title'][0],pdf,r['container-title'][0],r['published']['date-parts'][0][0],r['DOI'])
put('From Novice to Expert: Cost-Aware Bandits for Evolving Worker Performance in Crowdsensing','https://arxiv.org/pdf/2607.13546')
for title,pdf,venue,year in [
 ('Modality Plug-and-Play: Runtime Modality Adaptation in LLM-Driven Autonomous Mobile Systems','https://sites.pitt.edu/~weigao/publications/mobicom25_mpnp.pdf','MobiCom',2025),
 ('When Device Delays Meet Data Heterogeneity in Federated AIoT Applications','https://sites.pitt.edu/~weigao/publications/mobicom25_aiot.pdf','MobiCom',2025),
 ('SpatialMind: Spatially Aware On-Device Embodied AI via Viewpoint Integration','https://sites.pitt.edu/~weigao/publications/mobicom26-spatialmind.pdf','MobiCom',2026),
 ('A Large-Scale Multimodal Dataset and Benchmarks for Human Activity Scene Understanding and Reasoning','https://sites.pitt.edu/~weigao/publications/mobisys26.pdf','MobiSys',2026),
]:
 official=(ROOT/'sources'/('mobicom26.html' if year==2026 and venue=='MobiCom' else 'mobicom25.html' if venue=='MobiCom' else 'mobisys26papers.html')).read_text(encoding='utf8')
 # Publication page and accepted list are independent primary records.
 if normal(title) not in normal(clean(official)):print('REQUIRES_VENUE_REVIEW',title)
 put(title,pdf,venue,year,landing='https://sites.pitt.edu/~weigao/publications.html')
# Reserve theory papers directly support risk validity, MNAR and multi-resolution inference.
a=json.loads((ROOT/'candidates.json').read_text(encoding='utf8'))
for i in [512,715,3676,3773,3885,4140,5057,7814,9903]:
 r=dict(a[i]);r.update(pool_id=f'Q{len(pool)+1:03d}',category='C_methods',priority=3,candidate_index=i);pool.append(r)
(ROOT/'pool.json').write_text(json.dumps(pool,ensure_ascii=False,indent=2),encoding='utf8')
print('POOL',len(pool),'DOWNLOADABLE',sum(bool(r.get('pdf_url')) and 'dl.acm.org' not in r['pdf_url'] for r in pool))
