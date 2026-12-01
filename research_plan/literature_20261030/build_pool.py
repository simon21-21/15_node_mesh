from harvest import *
from difflib import SequenceMatcher
def normal(t):return re.sub(r'[^a-z0-9]','',t.lower())
def repair(s):
 try:return s.encode('latin1').decode('utf8')
 except:return s
def build():
 a=json.loads((ROOT/'candidates.json').read_text(encoding='utf8'))
 for r in a:r['title']=repair(r['title'])
 methods=[387,1904,2193,2492,2847,3353,3789,3808,4169,4736,4756,
 5533,5833,6065,6398,6607,6670,6848,7706,7851,8272,8281,8364,8365,8396,8630,9058,9077,9323,9470,9681,10059,10239,10264,
 10716,10753,11494,11659,11874,11888,11967,12084,12358,12564,12610,12836,13248,13273,13414,13787]
 robots=[29,95,100,201,204,205,215,298,299,327,338,343,345]
 pool=[]
 for i in methods+robots:
  r=dict(a[i]);r['candidate_index']=i;r['category']='C_methods' if i in methods else 'B_mobile';r['priority']=2;pool.append(r)
 # Official ACM conference lists. Posters/demos/short papers are not eligible.
 for source in ['sensys26','mobisys25','mobisys26papers','mobicom25','mobicom26']:
  s=(ROOT/'sources'/f'{source}.html').read_text(encoding='utf8')
  if source=='sensys26': rows=[r for r in a if r['source']==source]
  else:
   rows=[]
   blocks=re.split(r'<div class=["\']?paper["\']?>|<p>\s*<b>',s)
   if source.startswith('mobicom'):blocks=re.split(r'<p>\s*',s)
   for b in blocks:
    if source.startswith('mobisys'):
     mt=re.search(r'<div class=["\']?paper-title["\']?>(.*?)</div>',b,re.S)
    else:mt=re.search(r'<(?:b|strong)>(.*?)</(?:b|strong)>',b,re.S)
    if not mt:continue
    title=clean(mt[1]);links=Links(b).links
    title=re.sub(r'\s*(Best Paper.*|Best Artifact.*)$','',title).strip()
    doi=next((h.split('doi.org/')[-1] for h,t,at in links if 'doi.org/10.' in h),None)
    rows.append({'source':source,'title':title,'year':2026 if '26' in source else 2025,'venue':'MobiSys' if source.startswith('mobisys') else 'MobiCom','doi':doi,'landing_url':'https://doi.org/'+doi if doi else 'https://www.sigmobile.org/'+('mobisys/2026/accepted_papers/' if '26' in source else 'mobicom/2025/program.html'),'pdf_url':'https://dl.acm.org/doi/pdf/'+doi if doi else None,'context':clean(b)[:2200]})
  terms=re.compile(r'sensor|sensing|drone|UAV|LoRa|LPWAN|backscatter|soil|environment|anomal|coopera|multimodal|multi.modal|fusion|calibrat|adaptive focus|radar|IoT|wireless',re.I)
  negative=re.compile(r'heart|blood|ECG|EEG|brain|nutrition|earphone|wrist|wearable|pulmon|respiration|food|biometric|palm|muscle|gigaFlex|MoViD|phonotonos|Skin|metabolic|XR|Video Conferenc|federat',re.I)
  for r in rows:
   if terms.search(r['title']) and not negative.search(r['title']) and not re.match(r'(Short Paper|Demo|Poster)',r['title']):
    r.update(category='A_systems',priority=0);pool.append(r)
 # AirLab authors provide the venue, abstract and manuscript URL.
 s=(ROOT/'sources'/'airlab.html').read_text(encoding='utf8')
 for b in s.split('<li>'):
  mt=re.search(r'csl-title.*?<b>(.*?)</b>',b,re.S); ev=re.search(r'csl-event.*?</div>',b,re.S)
  if not mt or not ev:continue
  title=clean(mt[1]);venue=clean(ev[0]);links=Links(b).links
  if re.search(r'202[56]',venue) and re.search(r'Transactions on Robotics|Robotics and Automation|IROS|Intelligent Robots|Field Robotics',venue) and re.search(r'informat|explorat|multi.robot|uncertain|radio|sensing',title,re.I):
   pdf=next((h for h,t,at in links if 'arxiv.org/pdf/' in h or '.pdf' in h),None)
   doi=next((h.split('doi.org/')[-1] for h,t,at in links if 'doi.org/10.' in h),None)
   if pdf:pool.append({'source':'airlab','title':title,'venue':venue,'year':int(re.search(r'202[56]',venue)[0]),'pdf_url':pdf,'landing_url':'https://doi.org/'+doi if doi else 'https://theairlab.org/publications/','doi':doi,'category':'B_mobile','priority':0,'context':clean(b)[-3500:]})
 # Crossref registrant metadata is checked against the PDF and/or publisher later.
 for p in (ROOT/'sources').glob('crossref[0-9].html'):
  try:items=json.loads(p.read_text(encoding='utf8'))['message']['items']
  except:continue
  for r in items:
   venue=' '.join(r.get('container-title',[]));title=' '.join(r.get('title',[]))
   if not re.search(r'Transactions on Mobile Computing|Transactions on Sensor Networks|Transactions on Robotics|IEEE Internet of Things Journal|Robotics and Automation Letters|International Conference on Robotics and Automation',venue):continue
   if re.search(r'poison|Differential Privacy|Contract Mechanism|Multi-Task Allocation',title,re.I):continue
   pool.append({'source':p.stem,'title':title,'doi':r['DOI'],'year':r['published']['date-parts'][0][0],'date_parts':r['published']['date-parts'][0],'venue':venue,'landing_url':r['URL'],'pdf_url':None,'authors':r.get('author',[]),'abstract':clean(r.get('abstract','')),'category':'B_mobile' if re.search('Robotics|Automation',venue) else 'A_systems','priority':0})
 manual=[
 ('LEGO+: Redefining the Redundancy Removal for IoT Sensing Edge-End Systems','MobiSys',2025,'https://hwang620.github.io/assets/files/LEGO%2B_mobisys25.pdf','10.1145/3711875.3729126','A_systems'),
 ('GreenScatter: Through-Canopy Soil Moisture Sensing with UAV-Mounted Radar','SenSys',2026,'https://arxiv.org/pdf/2604.09363',None,'A_systems'),
 ('ENTS: Experiences in Co-Designed Environmental Sensing','SenSys',2026,'https://sensors.soe.ucsc.edu/assets/pdf/ENTS_Design_Paper_2025.pdf',None,'A_systems'),
 ('Rethinking the Effect of Sparse Data Completion on Sparse Mobile Crowdsensing Tasks','IEEE Transactions on Mobile Computing',2025,'https://micxyb.github.io/papers/Rethinking_the_Effect_of_Sparse_Data_Completion_on_Sparse_Mobile_Crowdsensing_Tasks.pdf','10.1109/TMC.2025.3531362','A_systems'),
 ('Fully Differentiable Adaptive Informative Path Planning','ICRA',2025,'https://openreview.net/pdf/10134dbf1a598572d88c9863f84d6b8fd42717ef.pdf','10.1109/ICRA55743.2025.11127801','B_mobile'),
 ('Towards Map-Agnostic Policies for Adaptive Informative Path Planning','IEEE Robotics and Automation Letters',2025,'https://www.ipb.uni-bonn.de/wp-content/papercite-data/pdf/rueckin2025ral.pdf','10.1109/LRA.2025.3557233','B_mobile'),
 ]
 for title,venue,year,pdf,doi,cat in manual:
  # An existing official record takes precedence over hand-entered identifiers.
  old=next((r for r in pool if normal(r['title'])==normal(title)),None)
  if old:old['pdf_url']=pdf
  else:pool.append(dict(title=title,venue=venue,year=year,pdf_url=pdf,doi=doi,category=cat,priority=0,source='manual_primary',landing_url='https://doi.org/'+doi if doi else pdf))
 merged={}
 for r in pool:
  k=normal(r['title'])
  if k in merged:
   o=merged[k]
   for f in ['doi','pdf_url','abstract','context','authors']:
    if r.get(f) and (not o.get(f) or f=='pdf_url' and 'dl.acm.org' not in r[f]):o[f]=r[f]
   continue
  merged[k]=r
 pool=list(merged.values())
 for i,r in enumerate(pool):r['pool_id']=f'Q{i+1:03d}'
 (ROOT/'pool.json').write_text(json.dumps(pool,ensure_ascii=False,indent=2),encoding='utf8')
 from collections import Counter
 print('POOL',len(pool),dict(Counter(x['category'] for x in pool)))
 for r in pool:
  if r['category']!='C_methods':print(r['pool_id'],r['venue'],r['title'],r.get('pdf_url'))
if __name__=='__main__':build()
