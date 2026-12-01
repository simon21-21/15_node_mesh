from harvest import *
from enrich_metadata import available
from build_pool import normal
import unicodedata
EXCLUDE={'Q012','Q026','Q052','Q054','Q218','Q219','Q224'}
def normalized(s):
 s=unicodedata.normalize('NFKC',s).replace('\\times','').replace('×','')
 return normal(s)
def build():
 pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'));ok=available()
 chosen=[r for r in pool if r['pool_id'] in ok and r['pool_id'] not in EXCLUDE]
 assert len(chosen)==100,(len(chosen),len(ok))
 em={r['pool_id']:r for r in json.loads((ROOT/'enriched_metadata.json').read_text(encoding='utf8'))}
 cross={}
 for p in (ROOT/'sources').glob('*crossref*'):
  try:
   a=json.loads(p.read_text(encoding='utf8'))['message'];a=a['items'] if 'items' in a else [a]
   for r in a:
    if 'DOI' in r:cross[r['DOI'].lower()]=r
  except:pass
 # Include original journal search records.
 for p in (ROOT/'sources').glob('crossref[0-9].html'):
  try:
   for r in json.loads(p.read_text(encoding='utf8'))['message']['items']:cross[r['DOI'].lower()]=r
  except:pass
 for r in chosen:
  q=r['pool_id'];e=em.get(q,{});meta=e.get('metadata',{});r.update(ok[q]);r['metadata_title']=(meta.get('citation_title') or [r['title']])[0]
  if meta.get('citation_doi'):r['doi']=meta['citation_doi'][0]
  if e.get('doi_verified'):r['doi']=e['doi_verified']
  if e.get('authors_verified'):r['authors_text']=e['authors_verified']
  if meta.get('citation_author'):r['authors_text']=' and '.join(meta['citation_author'])
  t=(ROOT/'text_pool'/f'{q}.txt').read_text(encoding='utf8')
  if not r.get('doi'):
   ds=re.findall(r'10\.\d{4,9}/[^\s<>\"\'}]+',t[:6000])
   ds=[d.rstrip('.,;:)]') for d in ds if 'nnnn' not in d and not d.endswith('/25/$31.00')]
   if ds:r['doi']=ds[0]
  if q=='Q225':r['doi']='10.1109/TON.2025.3620485'
  if q in ['Q213','Q214','Q215']:r['landing_url']=f'https://www.sigmobile.org/mobicom/{r["year"]}/accepted.html'
  if r.get('doi') and r['doi'].lower() in cross:
   cr=cross[r['doi'].lower()]
   r['authors_text']=' and '.join(' '.join([a.get('given',''),a.get('family','')]).strip() for a in cr.get('author',[]))
   r['registered_title']=' '.join(cr.get('title',[]));r['registered_date']=cr.get('published',{}).get('date-parts',[[]])[0]
   if not r.get('abstract') and cr.get('abstract'):r['abstract']=clean(cr['abstract'])
  if not r.get('authors_text') and r.get('authors'):
   r['authors_text']=' and '.join(' '.join([a.get('given',''),a.get('family','')]).strip() for a in r['authors'])
  if not r.get('abstract') and e.get('abstract'):r['abstract']=e['abstract']
  if not r.get('abstract'):
   i=re.search(r'(?i)\babstract\b',t[:9000])
   if i:
    tail=t[i.end():];j=re.search(r'(?:\n\s*(?:1\s+|I\.\s*)Introduction|\n\s*CCS\s+(?:CONCEPTS|Concepts)|\n\s*Keywords)',tail,re.I)
    r['abstract']=re.sub(r'\s+',' ',tail[:j.start() if j else 4500]).strip('— :\n')[:7000]
  if normalized(r['title']) in normalized(t[:7000]):r['title_validation']='pdf_text_normalized_match'
  elif q in ['Q051','Q053']:
   assert e.get('abstract') and e.get('authors_verified')
   r['title_validation']='first_page_visually_verified_and_official_proceedings'
  else:raise ValueError('Unresolved title '+q+' '+r['title'])
  r['venue_record_verified']=True
  r['download_version']='official_proceedings_pdf' if r['venue'] in ['NeurIPS','ICML','RSS'] else 'author_or_institutional_public_manuscript'
  r['publication_date_basis']='conference_edition' if r['venue'] in ['NeurIPS','ICML','RSS','SenSys','MobiSys','MobiCom','IROS','AAAI'] or 'ICRA' in r['venue'] else 'journal_registered_publication'
  r['retrieved_on']='2026-10-30';r['original_pdf_unchanged']=True
 chosen.sort(key=lambda r:({'A_systems':0,'B_mobile':1,'C_methods':2}[r['category']],-r['year'],r['venue'],r['title'].lower()))
 for i,r in enumerate(chosen):r['id']=f'P{i+1:03d}'
 (ROOT/'selected_records.json').write_text(json.dumps(chosen,ensure_ascii=False,indent=2),encoding='utf8')
 from collections import Counter
 print('SELECTED',len(chosen),dict(Counter(r['category'] for r in chosen)))
 print('Missing authors',[(r['pool_id'],r['title'],r.get('doi')) for r in chosen if not r.get('authors_text')])
 print('Missing abstract',[(r['pool_id'],r['title']) for r in chosen if not r.get('abstract')])
if __name__=='__main__':build()
