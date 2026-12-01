"""Check report numbering, numerical source consistency, fonts and rendered pages."""
from pathlib import Path
import json,re,zipfile,sys,subprocess,math
from pypdf import PdfReader
from PIL import Image,ImageOps,ImageDraw
import pdfplumber
from reportlab.pdfbase.ttfonts import TTFont

ROOT=Path(__file__).resolve().parents[2];O=ROOT/'reports/final_study_20261030';D=O/'documents';F=O/'figures';Q=O/'runtime/document_qa';Q.mkdir(exist_ok=True)
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))

def main():
 checks=[]
 def check(name,condition,detail=None):
  if not condition:raise AssertionError(name+': '+str(detail))
  checks.append(dict(check=name,passed=True,detail=detail))
 c=read(D/'report_content.json');blocks=[b for s in c['sections'] for b in s['blocks']];figs=[b['name'] for b in blocks if b['type']=='figure'];check('new figure order',figs==sorted(figs),figs);check('sixteen figure groups',len(figs)==16)
 tables=[b for b in blocks if b['type']=='table'];check('ten numbered tables',[re.search(r'表(\d+)',b['title']).group(1) for b in tables]==list(map(str,range(1,11))))
 equations=[b for b in blocks if b['type']=='equation'];check('fourteen equations',len(equations)==14)
 for name in figs:
  for ext in ['png','svg','pdf']:check(name+'.'+ext,(F/(name+'.'+ext)).exists())
  with Image.open(F/(name+'.png')) as im:check('high resolution '+name,im.width>=2000,im.size)
  check('editable plot data '+name,(F/(name+'_plot_data.json')).exists())
 st=read(O/'results/statistics.json');h=st['tables']['holdout'];row=tables[3]['rows'];check('table 4 full nMAE',row[-1][1].startswith(f"{h['6|Full|none']['normalized_mae']['mean']:.5f}"));check('final holdout complete',read(O/'results/confirmatory_results.json')['completed']==420)
 fulltext='\n'.join(b.get('text','') for b in blocks);check('no replacement characters','\ufffd' not in fulltext)
 fonts={'Song':TTFont('SongQA','C:/Windows/Fonts/simsun.ttc').face.charToGlyph,'MathF':TTFont('MathQA','C:/Windows/Fonts/cambria.ttc',subfontIndex=1).face.charToGlyph,'TimesR':TTFont('TimesQA','C:/Windows/Fonts/times.ttf').face.charToGlyph};missing=[]
 for b in blocks:
  if b['type'] not in ['p','note','equation']:continue
  for char in b.get('text',''):
   if char.isspace():continue
   family='Song' if ord(char)>=0x2e80 else 'MathF' if b['type']=='equation' or ord(char)>127 else 'TimesR'
   if ord(char) not in fonts[family]:missing.append((family,char,hex(ord(char))))
 check('body and equation font coverage',not missing,sorted(set(missing)))
 results={}
 poppler=Path('C:/Users/13308/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin/pdftoppm.exe')
 for stem in ['CAVE_结题报告_理论与实验修订稿','CAVE_结题报告_合并稿']:
  for ext in ['pdf','docx','md','html']:check(stem+'.'+ext,(D/(stem+'.'+ext)).exists())
  reader=PdfReader(D/(stem+'.pdf'));texts=[p.extract_text() or '' for p in reader.pages];check('all pages contain text '+stem,all(len(t)>20 for t in texts));check('PDF no replacement '+stem,not any('\ufffd' in t for t in texts));pagebounds=[]
  with pdfplumber.open(D/(stem+'.pdf')) as pdf:
   for i,page in enumerate(pdf.pages):
    bad=[ch for ch in page.chars if ch['x0']<0 or ch['x1']>page.width+.5 or ch['top']<0 or ch['bottom']>page.height+.5]
    if bad:pagebounds.append(i+1)
  check('no text outside page '+stem,not pagebounds,pagebounds)
  with zipfile.ZipFile(D/(stem+'.docx')) as z:
   xml=z.read('word/document.xml').decode();check('Word Chinese content '+stem,'多源' in xml and '主动' in xml);check('Word figure count '+stem,xml.count('<w:drawing>')>=16)
  source=(D/(stem+'.html')).read_text(encoding='utf-8');check('offline embedded figures '+stem,'<svg' in source and not re.search(r'<(?:script|img)[^>]+(?:src|href)=[\"\x27]https?://',source))
  results[stem]=dict(pages=len(reader.pages),characters=sum(map(len,texts)),bytes=(D/(stem+'.pdf')).stat().st_size)
  if poppler.exists():
   prefix=Q/('revision' if '修订稿' in stem else 'merged');subprocess.run([str(poppler),'-r','40','-png',str(D/(stem+'.pdf')),str(prefix)],check=True,capture_output=True)
   files=sorted(Q.glob(prefix.name+'-*.png'));thumbs=[]
   for i,f in enumerate(files):
    im=Image.open(f).convert('RGB');im.thumbnail((210,297));tile=Image.new('RGB',(220,320),'#D7DEE3');tile.paste(im,((220-im.width)//2,5));ImageDraw.Draw(tile).text((8,304),str(i+1),fill='black');thumbs.append(tile)
   for chunk in range(0,len(thumbs),24):
    subset=thumbs[chunk:chunk+24];sheet=Image.new('RGB',(880,320*math.ceil(len(subset)/4)),'white')
    for j,im in enumerate(subset):sheet.paste(im,((j%4)*220,(j//4)*320))
    sheet.save(Q/f'{prefix.name}_contact_{chunk//24+1}.png')
 writepath=O/'audit/document_validation.json';writepath.write_text(json.dumps(dict(passed=True,checks=checks,count=len(checks),documents=results,visual_review='contact sheets and selected full pages generated in runtime/document_qa'),ensure_ascii=False,indent=2),encoding='utf-8');print('DOCUMENT VALIDATION PASSED',len(checks),results,flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
