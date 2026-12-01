
"""Render editable DOCX, formal PDFs and offline HTML using a shared content source."""
from pathlib import Path
import json,html,re,base64,math
from xml.sax.saxutils import escape
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,PageBreak,Table,TableStyle,Image,KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER,TA_JUSTIFY
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from PIL import Image as PILImage
from docx import Document
from docx.shared import Inches,Pt,Cm,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
O=Path(__file__).resolve().parent
C=json.loads((O/'report_content.json').read_text(encoding='utf-8'))
FI={r['file']:r for r in json.loads((O/'figure_index.json').read_text(encoding='utf-8'))}
pdfmetrics.registerFont(TTFont('Song','C:/Windows/Fonts/simsun.ttc'))
pdfmetrics.registerFont(TTFont('Hei','C:/Windows/Fonts/simhei.ttf'))
pdfmetrics.registerFont(TTFont('YaHei','C:/Windows/Fonts/msyh.ttc'))
pdfmetrics.registerFont(TTFont('TimesR','C:/Windows/Fonts/times.ttf'))
pdfmetrics.registerFont(TTFont('MathF','C:/Windows/Fonts/cambria.ttc',subfontIndex=1))
def txt(s,math=False):
 groups=[];buf='';last=None
 for c in str(s):
  # Preserve the parent Chinese font; use complete Cambria Math runs for equations.
  cjk=ord(c)>=0x2e80
  family=None if cjk or c=='\n' else ('MathF' if math or ord(c)>127 else 'TimesR')
  if buf and family!=last:
   groups.append((last,buf));buf=''
  buf+=c;last=family
 if buf:groups.append((last,buf))
 return ''.join(('<font name="'+family+'">'+escape(value)+'</font>') if family else escape(value) for family,value in groups).replace('\n','<br/>')
def make_pdf(sections,name,science=False):
 left,right=(85,71) if science else (48,48);width=595.276-left-right
 body=ParagraphStyle('body',fontName='Song' if science else 'YaHei',fontSize=12 if science else 10.5,leading=20 if science else 17.4,spaceAfter=9,firstLineIndent=24 if science else 0,wordWrap='CJK',alignment=TA_JUSTIFY)
 heading=ParagraphStyle('heading',fontName='Hei',fontSize=16,leading=24,spaceBefore=12,spaceAfter=14,keepWithNext=True,wordWrap='CJK')
 sub=ParagraphStyle('sub',parent=heading,fontSize=14,leading=22,spaceBefore=13,spaceAfter=10)
 caption=ParagraphStyle('caption',fontName='Song' if science else 'YaHei',fontSize=9.5,leading=15,alignment=TA_CENTER,spaceAfter=11,wordWrap='CJK')
 cell=ParagraphStyle('cell',fontName='Song' if science else 'YaHei',fontSize=9,leading=14,wordWrap='CJK',spaceAfter=0)
 eqstyle=ParagraphStyle('equation',fontName='YaHei',fontSize=10.3,leading=18,spaceAfter=11,spaceBefore=3,alignment=TA_CENTER,wordWrap='CJK')
 story=[];equation_number=0;table_number=0
 for i,sec in enumerate(sections):
  if i and not science:story.append(PageBreak())
  level=2 if re.match(r'^\d+\.\d+',sec['title']) else 1
  if i==0:
   story += [Spacer(1,25),Paragraph(txt(sec['title']),heading)]
  else:
   if science and sec['title'].startswith('2.3.3'):story.append(PageBreak())
   story.append(Paragraph(txt(sec['title']),sub if level==2 else heading))
  for b in sec['blocks']:
   typ=b['type']
   if typ in ['p','note']:story.append(Paragraph(txt(b['text']),body))
   elif typ=='equation':
    equation_text=b['text']
    if science and '→' not in equation_text:
     equation_number+=1;equation_text+=f'    （2-{equation_number}）'
    story.append(Paragraph(txt(equation_text,math=True),eqstyle))
   elif typ=='figure':
    path=O/'figures'/f"{b['name']}.png";w,h=PILImage.open(path).size
    iw=width;ih=iw*h/w;maxh=390 if science else 420
    if ih>maxh:iw*=maxh/ih;ih=maxh
    story.append(KeepTogether([Image(str(path),width=iw,height=ih),Spacer(1,5),Paragraph(txt(FI[b['name']]['title']),caption)]))
   elif typ=='table':
    if science:
     table_number+=1;story.append(Paragraph(f'表2-{table_number} '+('实验设置' if table_number==1 else '等预算主动感知结果' if table_number==2 else '数据故障处理结果'),caption))
    rows=[[Paragraph(txt(str(v)),cell) for v in row] for row in [b['headers']]+b['rows']]
    weights=b.get('widths') or [1]*len(b['headers']);ww=[width*x/sum(weights) for x in weights]
    tb=Table(rows,colWidths=ww,repeatRows=1,hAlign='CENTER')
    cmds=[('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),('LINEABOVE',(0,0),(-1,0),1,colors.black),('LINEBELOW',(0,0),(-1,0),.5,colors.black),('LINEBELOW',(0,-1),(-1,-1),.8,colors.black)]
    if not science:
     cmds += [('BACKGROUND',(0,0),(-1,0),colors.HexColor('#DFEAF0'))]
     for j in range(1,len(rows),2):cmds.append(('BACKGROUND',(0,j),(-1,j),colors.HexColor('#F3F6F8')))
    tb.setStyle(TableStyle(cmds));story += [tb,Spacer(1,12)]
 def footer(can,doc):
  can.saveState();can.setFont('TimesR',9)
  if science:can.drawCentredString(297.6,32,str(doc.page))
  else:
   can.setFillColor(colors.HexColor('#526775'));can.drawString(left,29,'CAVE  |  DATA REPORT  |  2026-10-27');can.drawRightString(595-right,29,str(doc.page))
  can.restoreState()
 doc=SimpleDocTemplate(str(O/name),pagesize=A4,rightMargin=right,leftMargin=left,topMargin=68 if science else 48,bottomMargin=52,title=C['science_title'] if science else C['data_title'],author='CAVE Research')
 doc.build(story,onFirstPage=footer,onLaterPages=footer)
def setfont(style,name,size):
 style.font.name='Times New Roman';style.font.size=Pt(size)
 style.element.rPr.rFonts.set(qn('w:eastAsia'),name)
def make_docx(sections,name,science=False):
 doc=Document();section=doc.sections[0];section.page_width=Cm(21);section.page_height=Cm(29.7)
 section.left_margin=Cm(3 if science else 2);section.right_margin=Cm(2.5 if science else 2);section.top_margin=Cm(2.5 if science else 2);section.bottom_margin=Cm(2.3 if science else 2)
 normal=doc.styles['Normal'];setfont(normal,'宋体' if science else '微软雅黑',12 if science else 10.5)
 normal.paragraph_format.line_spacing=1.5
 normal.paragraph_format.first_line_indent=Pt(24 if science else 0);normal.paragraph_format.space_after=Pt(6)
 for n,size in [('Title',20),('Heading 1',16),('Heading 2',14),('Heading 3',12)]:
  setfont(doc.styles[n],'黑体',size);doc.styles[n].font.color.rgb=RGBColor(0,0,0)
  doc.styles[n].paragraph_format.first_line_indent=Pt(0)
  doc.styles[n].paragraph_format.keep_with_next=True
 setfont(doc.styles['Caption'],'宋体',10.5);doc.styles['Caption'].paragraph_format.first_line_indent=Pt(0)
 equation_number=0;table_number=0
 for i,sec in enumerate(sections):
  if i and (not science or sec['title'].startswith('2.3.3')):doc.add_page_break()
  level=2 if re.match(r'^\d+\.\d+',sec['title']) else 1
  doc.add_heading(sec['title'],0 if i==0 else level)
  for b in sec['blocks']:
   if b['type'] in ['p','note']:doc.add_paragraph(b['text'])
   elif b['type']=='equation':
    equation_text=b['text']
    if science and '→' not in equation_text:
     equation_number+=1;equation_text+=f'    （2-{equation_number}）'
    par=doc.add_paragraph(equation_text);par.alignment=WD_ALIGN_PARAGRAPH.CENTER;par.paragraph_format.first_line_indent=Pt(0)
    for run in par.runs:
     run.font.size=Pt(10.5);run.font.name='Cambria Math'
   elif b['type']=='figure':
    path=O/'figures'/f"{b['name']}.png";w,h=PILImage.open(path).size;ww=6.05 if not science else 5.6;hh=ww*h/w
    if hh>5.0:ww*=5.0/hh
    par=doc.add_paragraph();par.paragraph_format.first_line_indent=Pt(0);par.alignment=WD_ALIGN_PARAGRAPH.CENTER;par.paragraph_format.keep_with_next=True
    par.add_run().add_picture(str(path),width=Inches(ww))
    cap=doc.add_paragraph(FI[b['name']]['title'],style='Caption');cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
   elif b['type']=='table':
    if science:
     table_number+=1;cap=doc.add_paragraph(f'表2-{table_number} '+('实验设置' if table_number==1 else '等预算主动感知结果' if table_number==2 else '数据故障处理结果'),style='Caption');cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
    tb=doc.add_table(rows=1,cols=len(b['headers']));tb.style='Light Shading Accent 1'
    for c,v in zip(tb.rows[0].cells,b['headers']):c.text=str(v)
    repeat=OxmlElement('w:tblHeader');tb.rows[0]._tr.get_or_add_trPr().append(repeat)
    for row in b['rows']:
     for c,v in zip(tb.add_row().cells,row):c.text=str(v)
    for row in tb.rows:
     for c in row.cells:
      for par in c.paragraphs:
       par.paragraph_format.first_line_indent=Pt(0);par.paragraph_format.line_spacing=1.15
       for r in par.runs:r.font.size=Pt(9)
    doc.add_paragraph()
 # Centered page number.
 footer=section.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER;footer.paragraph_format.first_line_indent=Pt(0)
 field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
 doc.core_properties.title=C['science_title'] if science else C['data_title'];doc.core_properties.author='CAVE Research'
 doc.save(O/name)
def make_html(sections,name):
 out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CAVE 数据与算法报告</title>',
 '<style>body{margin:0;background:#edf1f4;color:#233b4c;font:15px/1.85 "Microsoft YaHei",sans-serif}nav{position:fixed;inset:0 auto 0 0;width:230px;background:#152d3f;color:white;overflow:auto;padding:22px;box-sizing:border-box}nav a{display:block;color:#c9e0ec;text-decoration:none;font-size:12px;padding:6px 0}main{margin-left:230px;padding:35px}section{background:white;max-width:900px;margin:0 auto 28px;padding:38px 48px;box-shadow:0 4px 16px #233b4c0a}h1{font-size:25px;line-height:1.5}p{margin:14px 0}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:10px;text-align:left;vertical-align:top;border-bottom:1px solid #dce5ea}th{background:#e3edf2}figure{margin:24px 0}figure svg{width:100%;height:auto}figcaption{font-size:12px;color:#526775;text-align:center;line-height:1.7}.eq{padding:15px;background:#f3f7f9;font-family:"Cambria Math",serif;font-size:15px;text-align:center}.source{font-size:11px;color:#6c7b84}@media(max-width:800px){nav{position:relative;width:100%;max-height:180px}main{margin:0;padding:10px}section{padding:20px}}@media print{nav{display:none}main{margin:0;padding:0}section{break-before:page;box-shadow:none;padding:0}}</style>',
 '<nav><b>CAVE · REPORT V2</b>']
 for i,s in enumerate(sections):out.append(f'<a href="#s{i}">{html.escape(s["title"])}</a>')
 out.append('</nav><main>')
 for i,s in enumerate(sections):
  out.append(f'<section id="s{i}"><h1>{html.escape(s["title"])}</h1>')
  for b in s['blocks']:
   typ=b['type']
   if typ in ['p','note','equation']:out.append(f'<p class="{"eq" if typ=="equation" else ""}">{html.escape(b["text"])}</p>')
   elif typ=='table':
    out.append('<table><thead><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in b['headers'])+'</tr></thead><tbody>')
    for row in b['rows']:out.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>')
    out.append('</tbody></table>')
   elif typ=='figure':
    svg=(O/'figures'/f"{b['name']}.svg").read_text(encoding='utf-8');svg=svg[svg.index('<svg'):]
    out += ['<figure>'+svg+'<figcaption>'+html.escape(FI[b['name']]['title'])+'</figcaption><p class="source">'+html.escape(FI[b['name']]['source'])+'</p></figure>']
  out.append('</section>')
 out.append('</main></html>');(O/name).write_text('\n'.join(out),encoding='utf-8')
for science,key,stem in [(False,'data','CAVE_Data_Report_V2_CN'),(True,'science','CAVE_Theory_Experiments_CN')]:
 make_pdf(C[key],stem+'.pdf',science);make_docx(C[key],stem+'.docx',science);make_html(C[key],stem+'.html')
 md=[]
 for sec in C[key]:
  md += ['# '+sec['title'],'']
  for b in sec['blocks']:
   if b['type'] in ['p','note','equation']:md += [b['text'],'']
   elif b['type']=='figure':md += [f"![{FI[b['name']]['title']}](figures/{b['name']}.png)",'']
   elif b['type']=='table':
    md += ['| '+' | '.join(b['headers'])+' |','| '+' | '.join(['---']*len(b['headers']))+' |']
    md += ['| '+' | '.join(map(str,row))+' |' for row in b['rows']];md+=['']
 (O/(stem+'.md')).write_text('\n'.join(md),encoding='utf-8')
 print('RENDERED',stem,flush=True)
