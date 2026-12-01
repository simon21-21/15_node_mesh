"""Vector panel assembly, placed-font audits, and versioned CAVE reports.

Use the Codex primary-runtime Python (reportlab, pypdf, python-docx, PIL).
The PDF composition is vector-to-vector; SVG text remains live and editable.
"""
from pathlib import Path
import sys,json,io,re,copy,hashlib,html,subprocess,xml.etree.ElementTree as ET,zipfile,shutil
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether,Flowable
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.enums import TA_CENTER,TA_JUSTIFY
from pypdf import PdfReader,PdfWriter,Transformation
from PIL import Image,ImageDraw,ImageFont
from xml.sax.saxutils import escape
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/figure_production_20261105';STUDY=ROOT/'reports/final_study_20261030';F=OUT/'figures';D=OUT/'documents';MM=72/25.4;PLACED=155*MM
sys.stdout.reconfigure(encoding='utf-8')
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
INDEX=read(OUT/'production_manifest.json');FI={x['file']:x for x in INDEX}
POP=Path(r'C:\Users\13308\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\poppler\Library\bin\pdftoppm.exe')
for n,p,i in [('YaHei','msyh.ttc',0),('Arial','arial.ttf',0),('Song','simsun.ttc',0),('Hei','simhei.ttf',0),('TimesR','times.ttf',0),('MathF','cambria.ttc',1)]:pdfmetrics.registerFont(TTFont(n,'C:/Windows/Fonts/'+p,subfontIndex=i))

def layout(item):
 positions=[];y=1.;pending=[]
 def flush():
  nonlocal y,pending
  if not pending:return
  hh=max(p['height_mm'] for p in pending)
  for i,p in enumerate(pending):positions.append(dict(p,x_mm=i*92.,y_mm=y+7.))
  y+=hh+7.;pending=[]
 for p in item['panels']:
  if p['width_mm']>100:
   flush();positions.append(dict(p,x_mm=0.,y_mm=y+7.));y+=p['height_mm']+7.
  else:
   pending.append(p)
   if len(pending)==2 or item['cols']==1:flush()
 flush();return positions,y+1.

def svg_merge(item,positions,h):
 ns='http://www.w3.org/2000/svg';ET.register_namespace('',ns);ET.register_namespace('xlink','http://www.w3.org/1999/xlink')
 root=ET.Element('{'+ns+'}svg',{'width':'180mm','height':f'{h:g}mm','viewBox':f'0 0 {180*MM} {h*MM}','version':'1.1'})
 ET.SubElement(root,'{'+ns+'}rect',{'width':'100%','height':'100%','fill':'white'})
 for i,p in enumerate(positions):
  panel=ET.parse(OUT/'panels/svg'/(p['file']+'.svg')).getroot();prefix=p['file']+'_'
  for elem in panel.iter():
   if 'id' in elem.attrib:elem.attrib['id']=prefix+elem.attrib['id']
   for key,val in list(elem.attrib.items()):
    val=re.sub(r'url\(#([^\)]+)\)',lambda m:'url(#'+prefix+m.group(1)+')',val)
    if key.endswith('href') and val.startswith('#'):val='#'+prefix+val[1:]
    elem.attrib[key]=val
  panel.set('x',str(p['x_mm']*MM));panel.set('y',str(p['y_mm']*MM));panel.set('width',str(p['width_mm']*MM));panel.set('height',str(p['height_mm']*MM));root.append(panel)
  text=ET.SubElement(root,'{'+ns+'}text',{'x':str((p['x_mm']+1)*MM),'y':str((p['y_mm']-2)*MM),'font-family':'Arial, Microsoft YaHei, sans-serif','font-size':'12','font-weight':'bold'})
  text.text=chr(97+i)
  text=ET.SubElement(root,'{'+ns+'}text',{'x':str((p['x_mm']+7)*MM),'y':str((p['y_mm']-2)*MM),'font-family':'Arial, Microsoft YaHei, sans-serif','font-size':'10.45'})
  text.text=p['heading']
 ET.ElementTree(root).write(F/(item['file']+'.svg'),encoding='utf-8',xml_declaration=True)

def assemble():
 geometry=[]
 for item in INDEX:
  positions,h=layout(item);buffer=io.BytesIO();c=canvas.Canvas(buffer,pagesize=(180*MM,h*MM));c.setFillColor(colors.white);c.rect(0,0,180*MM,h*MM,fill=1,stroke=0)
  for i,p in enumerate(positions):
   c.setFillColor(colors.HexColor('#202A31'));c.setFont('Arial',12);c.drawString((p['x_mm']+1)*MM,(h-p['y_mm']+2)*MM,chr(97+i));c.setFont('YaHei',10.45);c.drawString((p['x_mm']+7)*MM,(h-p['y_mm']+2)*MM,p['heading'])
  c.showPage();c.save();base=PdfReader(buffer).pages[0]
  for p in positions:
   page=PdfReader(OUT/'panels/pdf'/(p['file']+'.pdf')).pages[0];base.merge_transformed_page(page,Transformation().translate(p['x_mm']*MM,(h-p['y_mm']-p['height_mm'])*MM))
  writer=PdfWriter();writer.add_page(base);writer.add_metadata({'/Title':item['title'],'/Author':'CAVE研究项目','/Subject':'冻结数据与实验输出的矢量重绘'})
  with (F/(item['file']+'.pdf')).open('wb') as fp:writer.write(fp)
  svg_merge(item,positions,h)
  subprocess.run([str(POP),'-r','360','-png','-singlefile',str(F/(item['file']+'.pdf')),str(F/item['file'])],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
  geometry.append({'file':item['file'],'export_width_mm':180,'export_height_mm':h,'report_width_mm':155,'report_height_mm':h*155/180,'panels':positions})
  print('ASSEMBLED',item['file'],f'180×{h:.1f} mm',flush=True)
 write(OUT/'audit/assembly_geometry.json',geometry)

def txt(value,equation=False):
 groups=[];buf='';last=None
 for c in str(value):
  family='Song' if ord(c)>=0x2e80 else 'MathF' if equation or ord(c)>127 else 'TimesR'
  if family!=last and buf:groups.append((last,buf));buf=''
  buf+=c;last=family
 if buf:groups.append((last,buf))
 return ''.join(f'<font name="{f}">{escape(s)}</font>' for f,s in groups).replace('\n','<br/>')

class VectorFigure(Flowable):
 def __init__(self,name,placements):
  Flowable.__init__(self);self.name=name;self.placements=placements;page=PdfReader(F/(name+'.pdf')).pages[0];self.width=PLACED;self.height=PLACED*float(page.mediabox.height)/float(page.mediabox.width);self.hAlign='CENTER'
 def draw(self):
  x,y=self.canv.absolutePosition(0,0);self.placements.append({'name':self.name,'page':self.canv.getPageNumber()-1,'x':x,'y':y,'width':self.width,'height':self.height})

def pdf_report(content,stem):
 width=PLACED;body=ParagraphStyle('Body',fontName='Song',fontSize=12,leading=20.5,firstLineIndent=24,spaceAfter=8,wordWrap='CJK',alignment=TA_JUSTIFY)
 head=ParagraphStyle('Head',fontName='Hei',fontSize=16,leading=24,spaceBefore=14,spaceAfter=12,keepWithNext=True,wordWrap='CJK');sub=ParagraphStyle('Sub',parent=head,fontSize=14,leading=22)
 cap=ParagraphStyle('Caption',fontName='Song',fontSize=10,leading=15,spaceAfter=10,alignment=TA_CENTER,wordWrap='CJK');cell=ParagraphStyle('Cell',fontName='Song',fontSize=9,leading=14,wordWrap='CJK');formula=ParagraphStyle('Formula',fontName='MathF',fontSize=10.2,leading=17,alignment=TA_CENTER,spaceBefore=4,spaceAfter=9,wordWrap='CJK')
 story=[];placements=[]
 for i,sec in enumerate(content['sections']):
  story.append(Paragraph(escape(sec['title']),sub if re.match(r'^\d+\.\d+',sec['title']) else head))
  for b in sec['blocks']:
   typ=b['type']
   if typ in ['p','note']:story.append(Paragraph(txt(b['text']),body))
   elif typ=='equation':story.append(Paragraph(txt(b['text'],True),formula))
   elif typ=='figure':
    item=FI[b['name']];caption=item['title']+'。'+item['note'];story.append(KeepTogether([VectorFigure(b['name'],placements),Spacer(1,5),Paragraph(txt(caption),cap)]))
   elif typ=='table':
    rows=[[Paragraph(txt(v),cell) for v in row] for row in [b['headers']]+b['rows']];weights=b.get('widths') or [1]*len(b['headers']);tb=Table(rows,colWidths=[width*v/sum(weights) for v in weights],repeatRows=1,hAlign='CENTER');tb.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5),('LINEABOVE',(0,0),(-1,0),.9,colors.black),('LINEBELOW',(0,0),(-1,0),.5,colors.black),('LINEBELOW',(0,-1),(-1,-1),.8,colors.black)]))
    if b.get('title'):story.append(Paragraph(txt(b['title']),cap))
    story.extend([tb,Spacer(1,10)])
 def footer(can,doc):
  can.saveState();can.setFont('Song',8);can.setFillColor(colors.HexColor('#555555'));can.drawString(85,28,'2026年11月5日 · 图表修订与落版验收');can.setFont('TimesR',9);can.drawRightString(524,28,str(doc.page));can.restoreState()
 basepath=OUT/'audit'/(stem+'_layout.pdf');doc=SimpleDocTemplate(str(basepath),pagesize=A4,leftMargin=85,rightMargin=A4[0]-85-width,topMargin=62,bottomMargin=50,title=content['title'],author='CAVE研究项目');doc.build(story,onFirstPage=footer,onLaterPages=footer)
 reader=PdfReader(basepath);writer=PdfWriter()
 for i,page in enumerate(reader.pages):
  for p in placements:
   if p['page']!=i:continue
   chart=PdfReader(F/(p['name']+'.pdf')).pages[0];scale=p['width']/float(chart.mediabox.width);page.merge_transformed_page(chart,Transformation().scale(scale).translate(p['x'],p['y']))
  writer.add_page(page);writer.pages[-1].compress_content_streams()
 writer.add_metadata({'/Title':content['title'],'/Author':'CAVE研究项目','/Subject':'2026-11-05 矢量图表修订版'})
 with (D/(stem+'.pdf')).open('wb') as fp:writer.write(fp)
 write(OUT/'audit'/(stem+'_placements.json'),placements);print('REPORT PDF',stem,len(reader.pages),'pages',flush=True)

def font(style,east,size):
 style.font.name='Times New Roman';style.font.size=Pt(size);style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),east)

def word_report(content,stem):
 doc=Document();s=doc.sections[0];s.page_width=Cm(21);s.page_height=Cm(29.7);s.left_margin=Cm(3);s.right_margin=Cm(2.5);s.top_margin=Cm(2.2);s.bottom_margin=Cm(2)
 normal=doc.styles['Normal'];font(normal,'宋体',12);normal.paragraph_format.line_spacing=1.5;normal.paragraph_format.first_line_indent=Pt(24);normal.paragraph_format.space_after=Pt(6)
 for name,size in [('Title',20),('Heading 1',16),('Heading 2',14)]:font(doc.styles[name],'黑体',size);doc.styles[name].font.color.rgb=RGBColor(0,0,0);doc.styles[name].paragraph_format.first_line_indent=Pt(0);doc.styles[name].paragraph_format.keep_with_next=True
 font(doc.styles['Caption'],'宋体',10);doc.styles['Caption'].paragraph_format.first_line_indent=Pt(0)
 for i,sec in enumerate(content['sections']):
  doc.add_heading(sec['title'],0 if i==0 else 2 if re.match(r'^\d+\.\d+',sec['title']) else 1)
  for b in sec['blocks']:
   typ=b['type']
   if typ in ['p','note']:doc.add_paragraph(b['text'])
   elif typ=='equation':
    p=doc.add_paragraph(b['text']);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Pt(0)
    for run in p.runs:run.font.name='Cambria Math';run.font.size=Pt(10.5);run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
   elif typ=='figure':
    p=doc.add_paragraph();p.paragraph_format.first_line_indent=Pt(0);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.add_run().add_picture(str(F/(b['name']+'.png')),width=Cm(15.5))
    item=FI[b['name']];p=doc.add_paragraph(item['title']+'。'+item['note'],style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
   elif typ=='table':
    if b.get('title'):p=doc.add_paragraph(b['title'],style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    tb=doc.add_table(rows=1,cols=len(b['headers']));tb.autofit=False
    for c,v in zip(tb.rows[0].cells,b['headers']):c.text=str(v)
    header=OxmlElement('w:tblHeader');tb.rows[0]._tr.get_or_add_trPr().append(header)
    for row in b['rows']:
     for c,v in zip(tb.add_row().cells,row):c.text=str(v)
    weights=b.get('widths') or [1]*len(b['headers'])
    for row in tb.rows:
     no=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(no)
     for c,weight in zip(row.cells,weights):
      c.width=Cm(15.5*weight/sum(weights))
      for p in c.paragraphs:
       p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.line_spacing=1.15
       for r in p.runs:r.font.size=Pt(9)
    doc.add_paragraph()
 footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER;footer.paragraph_format.first_line_indent=Pt(0);fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');footer._p.append(fld)
 doc.core_properties.title=content['title'];doc.core_properties.author='CAVE研究项目';doc.save(D/(stem+'.docx'))

def web_report(content,stem):
 out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>'+html.escape(content['title'])+'</title><style>body{max-width:960px;margin:40px auto;padding:0 20px;color:#202a31;font:16px/1.85 "Microsoft YaHei",sans-serif}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid #ccd4da;padding:8px;text-align:left}figure{margin:25px 0}svg{width:100%;height:auto}figcaption{font-size:13px;line-height:1.6;text-align:center}h1{font-size:23px}.eq{text-align:center;font-family:"Cambria Math",serif}</style>'];md=[]
 for sec in content['sections']:
  out.append('<h1>'+html.escape(sec['title'])+'</h1>');md.extend(['## '+sec['title'],''])
  for b in sec['blocks']:
   if b['type'] in ['p','note','equation']:out.append('<p'+(' class="eq"' if b['type']=='equation' else '')+'>'+html.escape(b['text'])+'</p>');md.extend([b['text'],''])
   elif b['type']=='figure':
    item=FI[b['name']];caption=item['title']+'。'+item['note'];svg=(F/(b['name']+'.svg')).read_text(encoding='utf-8');svg=svg[svg.index('<svg'):];out.extend(['<figure>'+svg+'<figcaption>'+html.escape(caption)+'</figcaption></figure>']);md.extend([f'![{caption}](../figures/{b["name"]}.png)',''])
   elif b['type']=='table':
    out.extend(['<table><thead><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in b['headers'])+'</tr></thead><tbody>']+['<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in b['rows']]+['</tbody></table>']);md.extend(['| '+' | '.join(b['headers'])+' |','| '+' | '.join(['---']*len(b['headers']))+' |']+['| '+' | '.join(map(str,row))+' |' for row in b['rows']]+[''])
 out.append('</html>');(D/(stem+'.html')).write_text('\n'.join(out),encoding='utf-8');(D/(stem+'.md')).write_text('\n'.join(md),encoding='utf-8')

def content_versions():
 stems=[('report_content.json','CAVE_结题报告_理论与实验修订稿_20261105'),('merged_content.json','CAVE_结题报告_合并稿_20261105')]
 common_note='2026年11月5日图表修订：本版按已确认图型重绘，原始数据、算法参数及既有实验输出保持冻结。图中配对比较以独立轨迹为统计单位，模型种子先在轨迹内平均。除图注另有说明，新增误差棒为轨迹均值的95% t区间；原结果表及其显著性检验继续采用原保存的bootstrap区间和Wilcoxon检验，两者分别标明。图中所有文字按155毫米正文宽度核验，独立矢量版宽180毫米。'
 for src,stem in stems:
  content=copy.deepcopy(read(STUDY/'documents'/src));content['date']='2026-11-05';content['sections'][0]['blocks'].insert(0,{'type':'p','text':common_note})
  # Remove figure-form claims invalidated by the type change while retaining numeric results.
  replacements={
   '本图的小提琴':'本图的经验分布','小提琴分布':'经验累积分布',
   '已形成的模式编号':'模式类别编号',
   '箱体展示中位数与四分位区间。':'经验累积分布保留零值跳跃；速度和位移另以局部窗展示最高5%的尾部。',
   '5,760分钟 × 29通道 × 5模态':'5,760分钟 × 29通道（5种模态）',
   '空间场只融合相同单位的振动速度。左列将GP均值映射为振动风险，右列给出预测标准差。两列使用相同位置和时刻。固定点以外的风险由相关结构推断，倾角、距离和水浸异常仍保留为节点级信息。':'空间场只融合相同单位的振动速度。三幅风险地图分别展示12、60和84小时的GP均值映射结果。第四幅地图单列共享的速度预测标准差，色标覆盖0—0.18毫米/秒。各图采用相同空间支持域。固定点以外的风险由相关结构推断，倾角、距离和水浸异常仍保留为节点级信息。',
  }
  for sec in content['sections']:
   for b in sec['blocks']:
    if b['type'] in ['p','note']:
     for a,z in replacements.items():b['text']=b['text'].replace(a,z)
    elif b['type']=='table':
     b['rows']=[[str(v).replace('5,760分钟 × 29通道 × 5模态','5,760分钟 × 29通道（5种模态）') for v in row] for row in b['rows']]
  content['sections'].append({'title':'图表修订说明：历史字段与空间风险的解释范围','blocks':[
   {'type':'p','text':'历史V4分布图使用全部有效原字段。速度、位移及距离的长尾采用对称对数横轴，零值和极值不作视觉删减。滚转角保留原始角字段，不将接近±180度的记录解释为小幅结构倾角。历史字段的单位、角度语义和现场标定仍按来源登记核实。'},
   {'type':'p','text':'空间图把三个时刻的速度均值风险与一幅共享速度标准差分开。无固定点支持的区域用灰色表示，不能解释为低风险。标准差的单位为毫米/秒，不是风险分数的不确定性。隐藏点一致性图分别展示三个位置，并报告模型区间宽度；时间样本数量不充当独立空间样本数量。'},
   {'type':'p','text':'模式时间图采用类别栅格，原型总数另用阶梯曲线。局部粒误差相对融合估计及既定容差计算，粒内经验方差不作为后验区间。节点选择图显示上一时刻预测变化量与当前动作的对齐关系。增生原型和验证筛选规则不直接构成感知控制输入。'}]})
  appendix={'title':'附录A 原Dataset0单轨迹实验的重绘与保留结果','blocks':[{'type':'p','text':'以下七组图保留原Dataset0的单轨迹协议。其随机种子、时间块和预测时刻属于同一模拟轨迹，不与新增10条最终留出轨迹合并作独立重复。图型统一调整，数值沿用已保存结果。融合编码串联图补算冻结模型的逐块推理，汇总误差与原记录逐项一致。'}]}
  order=['legacy_E01_forecast','legacy_E02_fault_quality','legacy_E03_active_budget','legacy_E04_compression','legacy_E05_knowledge_evolution','legacy_E06_knowledge_feedback','legacy_E07_joint_pipeline']
  for i,name in enumerate(order):
   FI[name]['title']=f'附图A{i+1} '+REC_TITLE(name)
   appendix['blocks'].append({'type':'figure','name':name})
  content['sections'].append(appendix);write(D/src,content);yield content,stem

def REC_TITLE(name):
 titles={'legacy_E01_forecast':'逐模态预测误差与模型种子范围','legacy_E02_fault_quality':'故障识别与真实变化保留','legacy_E03_active_budget':'单轨迹主动准入与配对策略差值','legacy_E04_compression':'编码精度、模型摊销与字节构成','legacy_E05_knowledge_evolution':'原型计数、新颖性与风险演化','legacy_E06_knowledge_feedback':'新颖性反馈与下一分钟动作对齐','legacy_E07_joint_pipeline':'质量处理与融合编码的逐块配对结果'}
 return titles[name]

def reports():
 for content,stem in content_versions():
  pdf_report(content,stem);word_report(content,stem);web_report(content,stem)
 write(F/'figure_index.json',list(FI.values()))

if __name__=='__main__':
 stages=sys.argv[1:] or ['assemble','reports']
 if 'assemble' in stages:assemble()
 if 'reports' in stages:reports()
