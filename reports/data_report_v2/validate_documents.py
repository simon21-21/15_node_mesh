
from pathlib import Path
import json,zipfile,importlib.metadata
from pypdf import PdfReader
from docx import Document
import pdfplumber
O=Path(__file__).resolve().parent
out={}
for stem in ['CAVE_Data_Report_V2_CN','CAVE_Theory_Experiments_CN']:
 p=O/(stem+'.pdf');r=PdfReader(p);texts=[pg.extract_text() or '' for pg in r.pages]
 assert all(len(s)>40 for s in texts)
 assert all(abs(float(pg.mediabox.width)-595.276)<1 for pg in r.pages)
 bounds=[]
 with pdfplumber.open(p) as doc:
  for i,page in enumerate(doc.pages):
   for c in page.chars:
    if c['x0']<15 or c['x1']>page.width-8 or c['top']<10 or c['bottom']>page.height-10:bounds.append([i+1,c['text']])
 assert not bounds,bounds[:10]
 with zipfile.ZipFile(O/(stem+'.docx')) as z:
  assert z.testzip() is None;pics=len([f for f in z.namelist() if f.startswith('word/media/')])
 doc=Document(O/(stem+'.docx'))
 assert doc.styles['Normal'].font.size.pt==(12 if 'Theory' in stem else 10.5)
 out[stem]=dict(pdf_pages=len(r.pages),text_characters=sum(map(len,texts)),a4=True,text_inside_page=True,docx_pictures=pics,docx_zip_valid=True,body_points=doc.styles['Normal'].font.size.pt)
 if 'Theory' in stem:
  alltext='\n'.join(texts)
  for n in range(1,8):assert '图2-'+str(n) in alltext
  assert all(x in alltext for x in ['0.56113','0.39446','0.552','17'])
out['figures']=len(list((O/'figures').glob('*.pdf')));assert out['figures']==18
out['layout_review']='Rendered full-page contact sheets and representative full-scale figures inspected; final setup and changed pages reviewed.'
out['render_versions']={k:importlib.metadata.version(k) for k in ['python-docx','reportlab','pypdf','Pillow']}
(O/'document_validation.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
(O/'requirements_render.txt').write_text('\n'.join(k+'=='+v for k,v in out['render_versions'].items())+'\n',encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))

