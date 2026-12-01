import requests, json, re, html, time, concurrent.futures, sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
from urllib.parse import urljoin
from html.parser import HTMLParser
ROOT=Path(__file__).parent
def clean(s): return re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',s))).strip()
class Links(HTMLParser):
 def __init__(self,s): super().__init__(); self.links=[];self.current=None;self.feed(s)
 def handle_starttag(self,tag,attrs):
  if tag=='a': self.current=[dict(attrs).get('href',''),'',dict(attrs)]
 def handle_data(self,s):
  if self.current is not None:self.current[1]+=s
 def handle_endtag(self,tag):
  if tag=='a' and self.current is not None:self.links.append(self.current);self.current=None
URLS={
 'sensys25main':'https://sensys.acm.org/2025/',
 'sensys25full':'https://cps-iot-week2025.ics.uci.edu/program_detailed.php',
 'mobicom25':'https://www.sigmobile.org/mobicom/2025/accepted.html',
 'mobicom26':'https://www.sigmobile.org/mobicom/2026/accepted.html',
 'mobisys25':'https://www.sigmobile.org/mobisys/2025/accepted_papers/',
 'mobisys26':'https://www.sigmobile.org/mobisys/2026/',
 'neurips25main':'https://proceedings.neurips.cc/paper_files/paper/2025/vol38-main-conference',
 'acmpdf':'https://dl.acm.org/doi/pdf/10.1145/3774906.3800458',
}
QUERIES=['wireless sensor network monitoring','UAV data collection sensor','informative path planning','active sensing sensor scheduling','multisource sensor fusion anomaly','sparse mobile crowdsensing','over the air computation semantic sensing','granular computing spatiotemporal knowledge emergence']
def fetch(kv):
 k,u=kv
 try:
  r=requests.get(u,timeout=50)
  (ROOT/'sources'/f'{k}.html').write_bytes(r.content)
  return {'key':k,'status':r.status_code,'bytes':len(r.content),'url':r.url}
 except Exception as e:return {'key':k,'error':str(e)}
def parse():
 records=[]
 for k in ['rss25','rss26','neurips24','neurips25main','icml25']:
  p=ROOT/'sources'/f'{k}.html'
  if not p.exists():continue
  s=p.read_text(encoding='utf-8',errors='replace')
  for href,title,a in Links(s).links:
   if (k.startswith('rss') and re.fullmatch(r'p\d+.html',href)) or (k.startswith('neurips') and a.get('title')=='paper title'):
    base=URLS.get(k,{'rss25':'https://roboticsproceedings.org/rss21/','rss26':'https://roboticsproceedings.org/rss22/','neurips24':'https://proceedings.neurips.cc/paper_files/paper/2024'}[k] if k not in URLS else '')
    u=urljoin(base,href)
    pdf=u.replace('.html','.pdf') if k.startswith('rss') else u.replace('/hash/','/file/').replace('-Abstract-','-Paper-').replace('.html','.pdf')
    records.append({'source':k,'title':clean(title),'landing_url':u,'pdf_url':pdf,'year':int('20'+k[-2:]) if k.startswith('rss') else (2024 if k=='neurips24' else 2025),'venue':'RSS' if k.startswith('rss') else 'NeurIPS'})
  if k=='icml25':
   for block in re.findall(r'<div class="paper">(.*?)</div>',s,re.S):
    title=re.search(r'<p class="title">(.*?)</p>',block,re.S)
    links=Links(block).links
    landing=next((h for h,t,a in links if t.strip()=='abs'),None)
    pdf=next((h for h,t,a in links if t.strip()=='Download PDF'),None)
    if title and landing:records.append({'source':k,'title':clean(title[1]),'landing_url':landing,'pdf_url':pdf,'year':2025,'venue':'ICML'})
 for k in ['sensys26','sensys25full','mobicom25','mobicom26','mobisys25']:
  p=ROOT/'sources'/f'{k}.html'
  if not p.exists():continue
  s=p.read_text(encoding='utf-8',errors='replace')
  (ROOT/'sources'/f'{k}_text.txt').write_text(clean(s),encoding='utf-8')
  if k=='sensys26':
   for block in re.findall(r'<p>\s*<strong>(.*?)</p>',s,re.S):
    title=re.split('</strong>',block)[0]; links=Links(block).links
    doi=next((t for h,t,a in links if 'doi.org/' in h),None)
    pdf=next((h for h,t,a in links if t.strip()=='pdf'),None)
    if doi:records.append({'source':k,'title':clean(title),'landing_url':'https://doi.org/'+doi.strip(),'pdf_url':pdf,'doi':doi.strip(),'year':2026,'venue':'SenSys','context':clean(block)})
 (ROOT/'candidates.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
 terms=re.compile(r'informat|monitor|environment|sensing|sensor|anomal|uncertain|missi|time.series|spatio.temporal|multimodal|multi.modal|wireless|drone|UAV|adaptive sampl|data fusion|exploration|active percep|conformal',re.I)
 filtered=[dict(index=i,**r) for i,r in enumerate(records) if terms.search(r['title'])]
 (ROOT/'candidate_shortlist.json').write_text(json.dumps(filtered,ensure_ascii=False,indent=2),encoding='utf-8')
 for r in filtered:print(f"{r['index']:04d} {r['source']:15s} {r['title']}")
 print('TOTAL',len(records),'FILTERED',len(filtered))
if __name__=='__main__':
 jobs=list(URLS.items())+[(f'crossref{i}','https://api.crossref.org/works?'+requests.compat.urlencode({'query':q,'rows':50,'filter':'from-pub-date:2024-10-30,until-pub-date:2026-10-30','select':'DOI,title,author,published,container-title,link,URL,abstract,subject,type'})) for i,q in enumerate(QUERIES)]
 for r in concurrent.futures.ThreadPoolExecutor(7).map(fetch,jobs):print(json.dumps(r),flush=True)
 parse()
