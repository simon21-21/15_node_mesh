
from pathlib import Path
import json,re
O=Path('reports/data_report_v2')
# Fix observed-record count wording; all records are counted before the validity gate.
p=O/'build_visuals.py';s=p.read_text(encoding='utf-8-sig').replace('每分钟平均有效振动观测数','每分钟平均上报观测数');p.write_text(s,encoding='utf-8')
prefix=s[:s.index('# capability matrix')]
block=s[s.index('# adaptive period heatmap'):s.index('# Experiments:')]
extra="\nframes=sum([read(ROOT/f'cave_monitor/dist/assets/Dataset0/day-{i}.json') for i in range(1,5)],[])\n"
exec(compile(prefix+extra+block,str(p),'exec'),{'__file__':str(p.resolve())})
# Sequential captions in the formal technology report.
p=O/'figure_index.json';index=json.loads(p.read_text(encoding='utf-8'));num={'E01':1,'E03':2,'E02':3,'E04':4,'E07':5,'E05':6,'E06':7}
for r in index:
 prefix=r['file'][:3]
 if prefix in num:r['title']=re.sub(r'^图2-\d+',f'图2-{num[prefix]}',r['title'])
p.write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
# Keep authoring reproducible: apply caption references before writing content.
p=O/'author_reports.py';s=p.read_text(encoding='utf-8-sig')
anchor="# Each main data section keeps its old section number."
patch="""# Figure references follow appearance order in the formal report.
for sec in T:
 for b in sec['blocks']:
  if b['type']!='p':continue
  if sec['title'].startswith('2.3.3.2'):b['text']=b['text'].replace('图2-3','图2-2')
  elif sec['title'].startswith('2.3.3.3'):b['text']=b['text'].replace('图2-2','图2-3')
  elif sec['title'].startswith('2.3.3.5'):b['text']=re.sub(r'图2-[56]',lambda m:{'图2-5':'图2-6','图2-6':'图2-7'}[m.group(0)],b['text'])
"""
s=s.replace('import json,csv,math','import json,csv,math,re').replace(anchor,patch+anchor);p.write_text(s,encoding='utf-8')
# Preserve the caption order when figure generation is rerun.
p=O/'build_visuals.py';s=p.read_text(encoding='utf-8')
anchor="(O/'figure_index.json').write_text("
patch="""for r in index:
 mapping={'E01':1,'E03':2,'E02':3,'E04':4,'E07':5,'E05':6,'E06':7}
 if r['file'][:3] in mapping:
  import re
  r['title']=re.sub(r'^图2-\\d+',f"图2-{mapping[r['file'][:3]]}",r['title'])
"""
s=s.replace(anchor,patch+anchor);p.write_text(s,encoding='utf-8')
# Formal equation and table numbering.
p=O/'render_documents.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace("story=[]\n for i,sec", "story=[];equation_number=0;table_number=0\n for i,sec")
s=s.replace("elif typ=='equation':story.append(Paragraph(txt(b['text']),eqstyle))","""elif typ=='equation':
    equation_text=b['text']
    if science and '→' not in equation_text:
     equation_number+=1;equation_text+=f'    （2-{equation_number}）'
    story.append(Paragraph(txt(equation_text),eqstyle))""")
s=s.replace("elif typ=='table':\n    rows=", """elif typ=='table':
    if science:
     table_number+=1;story.append(Paragraph(f'表2-{table_number} '+('实验设置' if table_number==1 else '等预算主动感知结果' if table_number==2 else '数据故障处理结果'),caption))
    rows=""")
s=s.replace("for i,sec in enumerate(sections):\n  if i and (not science", "equation_number=0;table_number=0\n for i,sec in enumerate(sections):\n  if i and (not science")
s=s.replace("par=doc.add_paragraph(b['text']);par.alignment=WD_ALIGN_PARAGRAPH.CENTER;", """equation_text=b['text']
    if science and '→' not in equation_text:
     equation_number+=1;equation_text+=f'    （2-{equation_number}）'
    par=doc.add_paragraph(equation_text);par.alignment=WD_ALIGN_PARAGRAPH.CENTER;""")
s=s.replace("elif b['type']=='table':\n    tb=doc.add_table", """elif b['type']=='table':
    if science:
     table_number+=1;cap=doc.add_paragraph(f'表2-{table_number} '+('实验设置' if table_number==1 else '等预算主动感知结果' if table_number==2 else '数据故障处理结果'),style='Caption');cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
    tb=doc.add_table""")
p.write_text(s,encoding='utf-8')
