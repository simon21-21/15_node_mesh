import requests, json, re, concurrent.futures
from pathlib import Path

ROOT = Path(__file__).parent
(ROOT/'sources').mkdir(exist_ok=True)
URLS = {
 'sensys25':'https://sensys.acm.org/2025/acceptedpapers.html',
 'sensys25program':'https://sensys.acm.org/2025/program.html',
 'sensys26':'https://sensys.acm.org/2026/main_program.html',
 'rss25':'https://roboticsproceedings.org/rss21/',
 'rss26':'https://roboticsproceedings.org/rss22/',
 'neurips25':'https://proceedings.neurips.cc/paper_files/paper/2025',
 'neurips24':'https://proceedings.neurips.cc/paper_files/paper/2024',
 'icml25':'https://proceedings.mlr.press/v267/',
 'mobisys25':'https://www.sigmobile.org/mobisys/2025/program.html',
 'mobicom25':'https://www.sigmobile.org/mobicom/2025/accepted_papers.html',
 'crossref':'https://api.crossref.org/works?query.title=informative%20path%20planning&rows=6&filter=from-pub-date:2024-10-30,until-pub-date:2026-10-30',
}
def fetch(kv):
 k,u=kv
 try:
  r=requests.get(u,timeout=45); (ROOT/'sources'/f'{k}.html').write_text(r.text,encoding='utf-8')
  return {'key':k,'status':r.status_code,'bytes':len(r.content),'url':r.url,'links':re.findall(r'href=["\']([^"\']+)',r.text)[:6]}
 except Exception as e: return {'key':k,'error':str(e)}
if __name__=='__main__':
 for x in concurrent.futures.ThreadPoolExecutor(8).map(fetch,URLS.items()): print(json.dumps(x),flush=True)
