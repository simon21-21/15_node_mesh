from harvest import *
from build_pool import normal
pool=json.loads((ROOT/'pool_resolved.json').read_text(encoding='utf8'))
cross=json.loads((ROOT/'sources'/'sensys25crossref.html').read_text(encoding='utf8'))['message']['items']
def put(title,pdf,venue=None,year=None,doi=None,cat='A_systems',landing=None):
 old=next((r for r in pool if normal(r['title'])==normal(title)),None)
 cr=next((r for r in cross if normal(' '.join(r.get('title',[])))==normal(title)),None)
 if old:
  old['pdf_url']=pdf
  if landing:old['landing_url']=landing
  return
 if cr:venue='SenSys';year=2025;doi=cr['DOI']
 r=dict(pool_id=f'Q{len(pool)+1:03d}',title=title,pdf_url=pdf,venue=venue,year=year,doi=doi,category=cat,priority=0,source='primary_author_or_proceedings',landing_url=landing or ('https://doi.org/'+doi if doi else pdf))
 if cr:r.update(authors=cr.get('author',[]),abstract=clean(cr.get('abstract','')),date_parts=cr['published']['date-parts'][0])
 pool.append(r)
rows=[
 ('TaskSense: A Translation-like Approach for Tasking Heterogeneous Sensor Systems with LLMs','https://yanzhenyu.com/assets/pdf/TaskSense-SenSys25.pdf'),
 ('Offload Rethinking by Cloud Assistance for Efficient Environmental Sound Recognition on LPWANs','https://openreview.net/pdf/2e495ae2fd54717087585a2eb563b565181a2524.pdf'),
 ('MMBind: Unleashing the Potential of Distributed and Heterogeneous Data for Multimodal Learning in IoT','https://arxiv.org/pdf/2411.12126'),
 ('Babel: A Scalable Pre-trained Model for Multi-Modal Sensing via Expandable Modality Alignment','https://chrisplus.me/assets/pdf/sensys25-babel.pdf'),
 ('Stochastic Differential Equation Networks for Time Series at Edge','https://tanrui.github.io/pub/SDENet-Dai.pdf'),
 ('Proteus: Enhanced mmWave Leaf Wetness Detection with Cross-Modality Knowledge Transfer','https://www.cse.msu.edu/~caozc/papers/sensys25-liu.pdf'),
 ('MoLoRa: Intelligent Mobile Antenna System for Enhanced LoRa Reception in Urban Environments','https://research-management.mq.edu.au/ws/portalfiles/portal/442421799/426987909.pdf'),
 ('FlexiFly: Interfacing the Physical World with Foundation Models Empowered by Reconfigurable Drone Systems','https://scottz.net/publication/flexifly/flexifly.pdf'),
 ('SelfReplay: Adapting Self-Supervised Sensory Models via Adaptive Meta-Task Replay','https://nmsl.kaist.ac.kr/pdf/SenSys25_SelfReplay.pdf'),
 ('LightLLM: A Versatile Large Language Model for Predictive Light Sensing','https://arxiv.org/pdf/2411.15211'),
]
for title,pdf in rows:put(title,pdf)
put('Data Can Speak for Itself: Quality-guided Utilization of Wireless Synthetic Data','https://galaxywalk.github.io/files/mobisys25-syncheck.pdf','MobiSys',2025,'10.1145/3711875.3729123')
put('Towards Generalizable Wireless Sensing Models via Pre-training on Multi-Source Datasets','https://sites.pitt.edu/~weigao/publications/sensys26.pdf')
put('Reducing AUV Energy Consumption Through Dynamic Sensor Directions Switching via Deep Reinforcement Learning','https://ojs.aaai.org/index.php/AAAI/article/download/34074/36229','AAAI',2025,cat='B_mobile',landing='https://ojs.aaai.org/index.php/AAAI/article/view/34074')
put('Toward Time-Continuous Data Inference in Sparse Urban CrowdSensing','https://ojs.aaai.org/index.php/AAAI/article/download/36985/40947','AAAI',2026,landing='https://ojs.aaai.org/index.php/AAAI/article/view/36985')
put('Informative Path Planning for Active Regression With Gaussian Processes via Sparse Optimization','https://uwspace.uwaterloo.ca/bitstreams/0c57f20b-878f-46c2-b36e-4133be263702/download',landing='https://uwspace.uwaterloo.ca/items/93384afa-a9ff-4986-b089-0aa744842f50')
# Known venue record and author manuscript correspond to the same article.
put('IA-TIGRIS: An Incremental and Adaptive Sampling-Based Planner for Online Informative Path Planning','https://arxiv.org/pdf/2502.15961')
for r in pool:
 if r['source']=='airlab':r['venue']='IROS'
(ROOT/'pool.json').write_text(json.dumps(pool,ensure_ascii=False,indent=2),encoding='utf8')
print('POOL',len(pool),'DOWNLOADABLE',sum(bool(r.get('pdf_url')) and 'dl.acm.org' not in r['pdf_url'] for r in pool))
