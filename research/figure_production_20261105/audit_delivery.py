"""Audit actual PDF geometry, live type, sources and report placements; build previews."""
from pathlib import Path
import sys,json,hashlib,collections,xml.etree.ElementTree as ET,zipfile,shutil,subprocess,math
import pdfplumber
from pypdf import PdfReader
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/figure_production_20261105';sys.stdout.reconfigure(encoding='utf-8')
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')

def text_runs(page):
 runs=[]
 def visitor(text,cm,tm,font,size):
  if not text.strip():return
  # Rotate-invariant font measurement. pdfplumber's char.size is the advance
  # dimension for rotated glyphs, which is not their actual typographic size.
  effective=size*math.hypot(cm[0],cm[1])*math.hypot(tm[0],tm[1])
  x=tm[4]*cm[0]+tm[5]*cm[2]+cm[4];y=tm[4]*cm[1]+tm[5]*cm[3]+cm[5]
  runs.append({'text':text,'pt':effective,'x':x,'y':y})
 page.extract_text(visitor_text=visitor);return runs

def figures():
 rows=[];items=read(OUT/'production_manifest.json');font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
 for item in items:
  stem=item['file'];p=OUT/'figures'/(stem+'.pdf')
  with pdfplumber.open(p) as pdf:
   page=pdf.pages[0];chars=[c for c in page.chars if c['text'].strip()];sizes=[r['pt'] for r in text_runs(PdfReader(p).pages[0])];outside=[{'text':c['text'],'x0':c['x0'],'x1':c['x1'],'top':c['top'],'bottom':c['bottom']} for c in chars if c['x0']<-.5 or c['x1']>page.width+.5 or c['top']<-.5 or c['bottom']>page.height+.5]
   row={'file':stem,'width_mm':page.width*25.4/72,'height_mm':page.height*25.4/72,'text_glyphs':len(chars),'min_export_font_pt':min(sizes),'max_export_font_pt':max(sizes),'min_report_font_pt':min(sizes)*155/180,'max_report_font_pt':max(sizes)*155/180,'out_of_bounds_glyphs':outside,'fonts':sorted(set(c['fontname'] for c in chars))}
  resources=PdfReader(p).pages[0]['/Resources'];fonts=resources.get('/Font',{});row['type3_fonts']=[str(k) for k,v in fonts.items() if str(v.get_object().get('/Subtype'))=='/Type3'];row['files_mb']={ext:round((OUT/'figures'/(stem+'.'+ext)).stat().st_size/1024**2,3) for ext in ['pdf','svg','png']}
  root=ET.parse(OUT/'figures'/(stem+'.svg')).getroot();row['svg_live_text_objects']=sum(e.tag.endswith('text') for e in root.iter());rows.append(row)
  print('AUDIT',stem,'outside',len(outside),flush=True)
 write(OUT/'audit/figure_pdf_audit.json',rows)
 preview=OUT/'audit/contact_sheets';preview.mkdir(exist_ok=True)
 for start in range(0,len(items),6):
  cards=[]
  for it in items[start:start+6]:
   img=Image.open(OUT/'figures'/(it['file']+'.png')).convert('RGB');img.thumbnail((590,700));card=Image.new('RGB',(620,740),'#E8EDF0');d=ImageDraw.Draw(card);d.text((12,8),it['file'],font=font,fill='#222');card.paste(img,((620-img.width)//2,36));cards.append(card)
  sheet=Image.new('RGB',(1240,740*((len(cards)+1)//2)),'white')
  for j,im in enumerate(cards):sheet.paste(im,((j%2)*620,(j//2)*740))
  sheet.save(preview/f'sheet_{start//6+1:02}.png')
 return rows

def sources():
 hashes=read(OUT/'audit/source_hashes.json');changed=[p for p,h in hashes.items() if hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h]
 previous=read(ROOT/'reports/chart_review_20261104/source_hashes_before.json')
 if isinstance(previous,list):before={x['path']:x['sha256'] for x in previous}
 else:before=previous.get('files',previous)
 oldchanged=[]
 for p,h in before.items():
  if isinstance(h,dict):h=h.get('sha256')
  pp=Path(p);pp=pp if pp.is_absolute() else ROOT/pp
  if pp.exists() and hashlib.sha256(pp.read_bytes()).hexdigest()!=h:oldchanged.append(p)
 man=read(ROOT/'reports/final_study_20261030/data/manifest.json');dataset_errors=[]
 for row in man['scenes']:
  p=ROOT/'reports/final_study_20261030/data'/row['file']
  if hashlib.sha256(p.read_bytes()).hexdigest()!=row['file_sha256']:dataset_errors.append(row['file'])
 result={'source_files_checked':len(hashes),'changed_source_files':changed,'previous_protected_files_checked':len(before),'previous_protected_changed':oldchanged,'synthetic_trajectories_checked':len(man['scenes']),'trajectory_hash_errors':dataset_errors}
 write(OUT/'audit/source_integrity.json',result);return result

def report_audit():
 result=[]
 for pp in (OUT/'audit').glob('*_placements.json'):
  places=read(pp);stem=pp.stem.replace('_placements','');path=OUT/'documents'/(stem+'.pdf');doc=[]
  reader=PdfReader(path)
  with pdfplumber.open(path) as pdf:
   for p in places:
    page=pdf.pages[p['page']];bounds=(p['x'],page.height-p['y']-p['height'],p['x']+p['width'],page.height-p['y']);sub=page.crop(bounds)
    # Crop actual glyph bounds. The text-run visitor can retain a paragraph's
    # stale line origin after T*; selecting by that origin incorrectly includes
    # surrounding 12pt body text. For 90-degree labels the width is the em height.
    chars=[c for c in sub.chars if c['text'].strip()];sizes=[c['size'] if c['upright'] else c['width'] for c in chars]
    doc.append({'figure':p['name'],'page':p['page']+1,'placed_width_mm':p['width']*25.4/72,'placed_height_mm':p['height']*25.4/72,'actual_min_pt':min(sizes),'actual_max_pt':max(sizes),'glyph_count':len(chars),'bounds_pt':bounds,'measurement':'actual glyph bounds; 90-degree labels measured on the rotated em dimension'})
  result.append({'report':stem,'figure_count':len(doc),'placements':doc});print('REPORT AUDIT',stem,len(doc),flush=True)
 write(OUT/'audit/report_font_audit.json',result)
 return result

if __name__=='__main__':
 stages=sys.argv[1:] or ['figures','sources','reports']
 if 'figures' in stages:figures()
 if 'sources' in stages:print('INTEGRITY',sources())
 if 'reports' in stages:report_audit()
