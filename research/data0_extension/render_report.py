"""Render the merge-ready revision and a report preserving existing data chapters."""
from pathlib import Path
import json,html,re,shutil,sys
from xml.sax.saxutils import escape
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,Image,KeepTogether
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER,TA_JUSTIFY
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from PIL import Image as PILImage
from docx import Document
from docx.shared import Cm,Pt,Inches,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parents[2];O=ROOT/'reports/final_study_20261030';D=O/'documents';F=O/'figures'
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
FI={x['file']:x for x in read(F/'figure_index.json')}
old=ROOT/'reports/data_report_v2'
for x in read(old/'figure_index.json'):
 item=dict(x,file='legacy_'+x['file'],title='前篇｜'+x['title']);FI[item['file']]=item
 for ext in ['png','svg','pdf']:
  src=old/'figures'/(x['file']+'.'+ext)
  if src.exists():shutil.copy2(src,F/(item['file']+'.'+ext))
for name,path,index in [('Song','simsun.ttc',0),('Hei','simhei.ttf',0),('TimesR','times.ttf',0),('MathF','cambria.ttc',1)]:pdfmetrics.registerFont(TTFont(name,'C:/Windows/Fonts/'+path,subfontIndex=index))

def txt(value,equation=False):
 groups=[];buf='';last=None
 for c in str(value):
  family='Song' if ord(c)>=0x2e80 else 'MathF' if equation or ord(c)>127 else 'TimesR'
  if family!=last and buf:groups.append((last,buf));buf=''
  buf+=c;last=family
 if buf:groups.append((last,buf))
 return ''.join(f'<font name="{f}">{escape(s)}</font>' for f,s in groups).replace('\n','<br/>')

def pdf(content,stem):
 width=439;body=ParagraphStyle('Body',fontName='Song',fontSize=12,leading=20.5,firstLineIndent=24,spaceAfter=8,wordWrap='CJK',alignment=TA_JUSTIFY)
 head=ParagraphStyle('Head',fontName='Hei',fontSize=16,leading=24,spaceBefore=14,spaceAfter=12,keepWithNext=True,wordWrap='CJK')
 sub=ParagraphStyle('Sub',parent=head,fontSize=14,leading=22)
 cap=ParagraphStyle('Caption',fontName='Song',fontSize=10,leading=15,spaceAfter=8,alignment=TA_CENTER,wordWrap='CJK')
 cell=ParagraphStyle('Cell',fontName='Song',fontSize=9,leading=14,wordWrap='CJK')
 formula=ParagraphStyle('Formula',fontName='MathF',fontSize=10.2,leading=17,alignment=TA_CENTER,spaceBefore=4,spaceAfter=9,wordWrap='CJK')
 story=[]
 for i,sec in enumerate(content['sections']):
  level=bool(re.match(r'^\d+\.\d+',sec['title']));style=sub if level else head
  story.append(Paragraph(escape(sec['title']),style))
  for b in sec['blocks']:
   typ=b['type']
   if typ in ['p','note']:story.append(Paragraph(txt(b['text']),body))
   elif typ=='equation':story.append(Paragraph(txt(b['text'],True),formula))
   elif typ=='figure':
    path=F/(b['name']+'.png');w,h=PILImage.open(path).size;ww=width;hh=ww*h/w
    if hh>375:ww*=375/hh;hh=375
    item=FI[b['name']];caption=item['title']+'。'+item.get('note','')
    story.append(KeepTogether([Image(str(path),width=ww,height=hh),Spacer(1,5),Paragraph(txt(caption),cap)]))
   elif typ=='table':
    caption=Paragraph(txt(b['title']),cap) if b.get('title') else None
    rows=[[Paragraph(txt(v),cell) for v in r] for r in [b['headers']]+b['rows']];weights=b.get('widths') or [1]*len(b['headers']);ww=[width*v/sum(weights) for v in weights]
    tb=Table(rows,colWidths=ww,repeatRows=1,hAlign='CENTER');tb.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5),('LINEABOVE',(0,0),(-1,0),.9,colors.black),('LINEBELOW',(0,0),(-1,0),.5,colors.black),('LINEBELOW',(0,-1),(-1,-1),.8,colors.black)]))
    if caption:story.append(KeepTogether([caption,tb,Spacer(1,10)]))
    else:story.extend([tb,Spacer(1,10)])
 def footer(can,doc):
  can.saveState();can.setFont('Song',8);can.setFillColor(colors.HexColor('#555555'));can.drawString(85,28,'2026年10月30日 · 结题理论与实验修订');can.setFont('TimesR',9);can.drawRightString(524,28,str(doc.page));can.restoreState()
 document=SimpleDocTemplate(str(D/(stem+'.pdf')),pagesize=A4,leftMargin=85,rightMargin=71,topMargin=62,bottomMargin=50,title=content['title'],author='CAVE研究项目');document.build(story,onFirstPage=footer,onLaterPages=footer)

def font(style,east,size):
 style.font.name='Times New Roman';style.font.size=Pt(size);style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),east)
def docx(content,stem):
 doc=Document();s=doc.sections[0];s.page_width=Cm(21);s.page_height=Cm(29.7);s.left_margin=Cm(3);s.right_margin=Cm(2.5);s.top_margin=Cm(2.2);s.bottom_margin=Cm(2)
 normal=doc.styles['Normal'];font(normal,'宋体',12);normal.paragraph_format.line_spacing=1.5;normal.paragraph_format.first_line_indent=Pt(24);normal.paragraph_format.space_after=Pt(6)
 for name,size in [('Title',20),('Heading 1',16),('Heading 2',14)]:font(doc.styles[name],'黑体',size);doc.styles[name].font.color.rgb=RGBColor(0,0,0);doc.styles[name].paragraph_format.first_line_indent=Pt(0);doc.styles[name].paragraph_format.keep_with_next=True
 font(doc.styles['Caption'],'宋体',10);doc.styles['Caption'].paragraph_format.first_line_indent=Pt(0)
 for i,sec in enumerate(content['sections']):
  level=0 if i==0 else 2 if re.match(r'^\d+\.\d+',sec['title']) else 1;doc.add_heading(sec['title'],level)
  for b in sec['blocks']:
   typ=b['type']
   if typ in ['p','note']:doc.add_paragraph(b['text'])
   elif typ=='equation':
    p=doc.add_paragraph(b['text']);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Pt(0)
    for r in p.runs:r.font.name='Cambria Math';r.font.size=Pt(10.5);r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
   elif typ=='figure':
    path=F/(b['name']+'.png');w,h=PILImage.open(path).size;ww=6.05;hh=ww*h/w
    if hh>5.1:ww*=5.1/hh
    p=doc.add_paragraph();p.paragraph_format.first_line_indent=Pt(0);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.add_run().add_picture(str(path),width=Inches(ww))
    item=FI[b['name']];p=doc.add_paragraph(item['title']+'。'+item.get('note',''),style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
   elif typ=='table':
    if b.get('title'):p=doc.add_paragraph(b['title'],style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    tb=doc.add_table(rows=1,cols=len(b['headers']));tb.autofit=False
    for c,v in zip(tb.rows[0].cells,b['headers']):c.text=str(v)
    header=OxmlElement('w:tblHeader');tb.rows[0]._tr.get_or_add_trPr().append(header)
    for row in b['rows']:
     for c,v in zip(tb.add_row().cells,row):c.text=str(v)
    borders=OxmlElement('w:tblBorders')
    for edge in ['top','bottom','insideH']:
     el=OxmlElement('w:'+edge);el.set(qn('w:val'),'single');el.set(qn('w:sz'),'6' if edge!='insideH' else '2');el.set(qn('w:color'),'222222' if edge!='insideH' else 'CCCCCC');borders.append(el)
    tb._tbl.tblPr.append(borders)
    weights=b.get('widths') or [1]*len(b['headers'])
    for row in tb.rows:
     no_split=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(no_split)
     for c,weight in zip(row.cells,weights):
      c.width=Cm(15.5*weight/sum(weights))
      for p in c.paragraphs:
       p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.line_spacing=1.15
       for r in p.runs:r.font.size=Pt(9)
    doc.add_paragraph()
 footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER;footer.paragraph_format.first_line_indent=Pt(0);fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');footer._p.append(fld)
 doc.core_properties.title=content['title'];doc.core_properties.author='CAVE研究项目';doc.save(D/(stem+'.docx'))

def web_md(content,stem):
 out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',f'<title>{html.escape(content["title"])}</title>', '<style>body{margin:0;color:#202a30;background:#eef1f3;font:16px/1.9 "Microsoft YaHei",sans-serif}nav{position:fixed;width:250px;inset:0 auto 0 0;overflow:auto;background:#183249;color:white;padding:20px;box-sizing:border-box}nav a{display:block;color:#dce5ec;font-size:12px;padding:5px 0;text-decoration:none}main{margin-left:250px;padding:30px}section{max-width:940px;margin:0 auto 20px;background:white;padding:35px 45px}h1{font-size:23px}p{margin:12px 0}table{border-collapse:collapse;font-size:12px;width:100%;margin:20px 0}th,td{border-bottom:1px solid #c7d0d6;padding:8px;text-align:left;vertical-align:top}th{border-top:2px solid #273b47}figure{margin:24px 0}svg{width:100%;height:auto}figcaption{text-align:center;font-size:12px}.eq{text-align:center;font-family:"Cambria Math",serif;overflow-wrap:anywhere;background:#f4f6f7;padding:12px}.source{font-size:10px;color:#626d74;overflow-wrap:anywhere}@media(max-width:850px){nav{position:relative;width:100%;max-height:210px}main{margin:0;padding:10px}section{padding:20px}}@media print{nav{display:none}main{margin:0;padding:0}section{padding:0;box-shadow:none}}</style><nav><b>结题报告 · 2026-10-30</b>'];md=[]
 for i,sec in enumerate(content['sections']):out.append(f'<a href="#s{i}">{html.escape(sec["title"])}</a>')
 out.append('</nav><main>')
 for i,sec in enumerate(content['sections']):
  out.append(f'<section id="s{i}"><h1>{html.escape(sec["title"])}</h1>');md.extend(['## '+sec['title'],''])
  for b in sec['blocks']:
   typ=b['type']
   if typ in ['p','note','equation']:out.append(f'<p class="{"eq" if typ=="equation" else ""}">{html.escape(b["text"])}</p>');md.extend([b['text'],''])
   elif typ=='figure':
    name=b['name'];svg=(F/(name+'.svg')).read_text(encoding='utf-8');svg=svg[svg.index('<svg'):];item=FI[name];caption=item['title']+'。'+item.get('note','');out.extend(['<figure>'+svg+'<figcaption>'+html.escape(caption)+'</figcaption><p class="source">依据：'+html.escape(str(item.get('sources',item.get('source','前版保留数据'))))+'</p></figure>']);md.extend([f'![{caption}](../figures/{name}.png)',''])
   elif typ=='table':
    if b.get('title'):out.append('<p>'+html.escape(b['title'])+'</p>');md.extend([b['title'],''])
    out.append('<table><thead><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in b['headers'])+'</tr></thead><tbody>')
    for row in b['rows']:out.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>')
    out.append('</tbody></table>');md.extend(['| '+' | '.join(b['headers'])+' |','| '+' | '.join(['---']*len(b['headers']))+' |']+['| '+' | '.join(map(str,r))+' |' for r in b['rows']]+[''])
  out.append('</section>')
 out.append('</main></html>');(D/(stem+'.html')).write_text('\n'.join(out),encoding='utf-8');(D/(stem+'.md')).write_text('\n'.join(md),encoding='utf-8')

def main():
 for src,stem in [('report_content.json','CAVE_结题报告_理论与实验修订稿'),('merged_content.json','CAVE_结题报告_合并稿')]:
  c=read(D/src);pdf(c,stem);docx(c,stem);web_md(c,stem);print('RENDERED',stem,flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
