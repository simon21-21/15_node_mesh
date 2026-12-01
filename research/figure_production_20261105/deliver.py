"""Validate the frozen release, write its inventory, and package local deliverables."""
from pathlib import Path
import sys,json,csv,hashlib,zipfile,html,re,math,platform,importlib.metadata as metadata
import numpy as np
from PIL import Image
from pypdf import PdfReader
from docx import Document
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/figure_production_20261105';CODE=Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding='utf-8')
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else x.tolist() if isinstance(x,np.ndarray) else str(x)),encoding='utf-8')

def extra_source_data():
 sp=read(ROOT/'cave_monitor/dist/assets/Dataset0/spatial.json');cells=sp['cells'];ids=read(ROOT/'reports/data_report_v2/study_protocol.json')['nodes'];weights=np.array([c['weights'] for c in cells]);risk={}
 for h,day in [(12,1),(60,3),(84,4)]:
  frames=read(ROOT/f'cave_monitor/dist/assets/Dataset0/day-{day}.json');fr=next(f for f in frames if f['time_s']==h*3600);nodes={n['node_id']:n for n in fr['nodes']};v=np.array([nodes[i]['velocity'] for i in ids]);risk[h]=np.clip((.08+weights@(v-.08)-.18)/.67,0,1)
 path=OUT/'source_data/spatial_risk_support.csv'
 with path.open('w',encoding='utf-8-sig',newline='') as fp:
  writer=csv.writer(fp);writer.writerow(['模拟x_米','模拟y_米','有固定点支持','速度标准差_毫米每秒','12小时风险','60小时风险','84小时风险'])
  for i,c in enumerate(cells):writer.writerow([c['x'],c['y'],int(c['supported']),c['sd'],risk[12][i],risk[60][i],risk[84][i]])
 rows=read(ROOT/'reports/final_study_20261030/results/confirmatory_results.json')['results']
 def scene_values(policy,ab):
  rr=[r for r in rows if r['k']==6 and r['policy']==policy and r['ablation']==ab]
  return np.array([np.mean([r['normalized_mae'] for r in rr if r['scene_id']==s]) for s in range(36,46)])
 full=scene_values('Full','none');rr=scene_values('RoundRobin','none');interaction=scene_values('Full','no_fusion')+rr-full-scene_values('RoundRobin','no_active_no_fusion')
 k=read(ROOT/'reports/final_study_20261030/results/confirmatory_knowledge_results.json')
 checks={'supported_velocity_sd_range_mm_s':[min(c['sd'] for c in cells if c['supported']),max(c['sd'] for c in cells if c['supported'])],
  'exported_sd_scale_upper_mm_s':.18,'sd_scale_covers_supported_values':max(c['sd'] for c in cells if c['supported'])<=.18,
  'full_nmae':float(full.mean()),'round_robin_nmae':float(rr.mean()),'full_minus_rr':float((full-rr).mean()),
  'interaction_formula':'R10 + R01 - R11 - R00; 1=active / hybrid fusion, 0=round-robin / local readout',
  'interaction_mean':float(interaction.mean()),'negative_rule_means_retained':sum(np.mean([t['gain'] for t in r['test']])<0 for r in k['relations'] if r['accepted']),
  'ari_summary_count_per_k':{str(i):len(set(r['seed_pair_ari'] for r in k['granularity'] if r['k']==i)) for i in [6,12,24]}}
 write(OUT/'audit/numerical_checks.json',checks)
 assert checks['sd_scale_covers_supported_values'] and checks['negative_rule_means_retained']==2
 assert abs(checks['interaction_mean']+.000069)<.000002
 return checks

def main():
 index=read(OUT/'production_manifest.json');figs=read(OUT/'audit/figure_pdf_audit.json');report_fonts=read(OUT/'audit/report_font_audit.json');integrity=read(OUT/'audit/source_integrity.json');geometry=read(OUT/'audit/assembly_geometry.json');panels=read(OUT/'audit/panel_fonts.json')
 assert len(index)==34 and sum(len(x['panels']) for x in index)==113
 assert not integrity['changed_source_files'] and not integrity['previous_protected_changed'] and not integrity['trajectory_hash_errors']
 assert not any(r['out_of_bounds_glyphs'] or r['type3_fonts'] for r in figs)
 assert all(abs(r['width_mm']-180)<.001 and r['height_mm']<=210.001 for r in figs)
 assert all(r['min_report_font_pt']>=5 and r['max_report_font_pt']<=12.001 for r in figs)
 assert all(max(r['files_mb'].values())<50 and r['svg_live_text_objects']>0 for r in figs)
 assert not any(p['violations'] for p in panels)
 assert all(p['actual_min_pt']>=5 and p['actual_max_pt']<=12.001 and abs(p['placed_width_mm']-155)<.001 for r in report_fonts for p in r['placements'])
 # Check SVG references and raster metadata, and DOCX's actual placed widths.
 svg_errors=[];png=[]
 for item in index:
  name=item['file'];root=ET.parse(OUT/'figures'/(name+'.svg')).getroot();ids={e.attrib['id'] for e in root.iter() if 'id' in e.attrib}
  for e in root.iter():
   for key,val in e.attrib.items():
    refs=re.findall(r'url\(#([^\)]+)\)',val)+([val[1:]] if key.endswith('href') and val.startswith('#') else [])
    svg_errors.extend([{'file':name,'missing_reference':ref} for ref in refs if ref not in ids])
  with Image.open(OUT/'figures'/(name+'.png')) as im:
   row={'file':name,'pixels':list(im.size),'mode':im.mode,'dpi':list(im.info.get('dpi',(0,0))),'report_ppi':im.width/(155/25.4)};png.append(row)
   assert row['mode']=='RGB' and min(row['dpi'])>=300 and row['report_ppi']>=300
 assert not svg_errors
 word=[]
 for p in (OUT/'documents').glob('*.docx'):
  doc=Document(p);widths=[s.width/360000 for s in doc.inline_shapes];word.append({'file':p.name,'figure_count':len(widths),'placed_width_cm':sorted(set(round(v,6) for v in widths))});assert all(abs(v-15.5)<.001 for v in widths)
 assert sorted(w['figure_count'] for w in word)==[23,34]
 write(OUT/'audit/format_checks.json',{'png':png,'svg_reference_errors':svg_errors,'docx_geometry':word})
 numbers=extra_source_data()
 # Remove only unused generated panel files inside this release, left by an
 # intermediate layout. Original inputs and earlier report versions are retained.
 names={p['file'] for item in index for p in item['panels']}
 for folder in [OUT/'panels/pdf',OUT/'panels/svg',OUT/'panels/png',OUT/'legends/pdf',OUT/'legends/svg',OUT/'legends/png']:
  for p in folder.iterdir():
   if p.is_file() and p.stem not in names and p.suffix in ['.pdf','.svg','.png']:p.unlink()
 for p in (OUT/'source_data').glob('*_plot_unused.json'):p.unlink()
 stale=OUT/'source_data/10_codec_d.json'
 if stale.exists():stale.unlink()
 pdfmap={r['file']:r for r in figs};geomap={r['file']:r for r in geometry}
 with (OUT/'图表落版清单.csv').open('w',encoding='utf-8-sig',newline='') as fp:
  w=csv.writer(fp);w.writerow(['图表文件名','图题','子图数','独立图宽_mm','独立图高_mm','正文图宽_mm','落版最小字号_pt_含上下标','落版最大字号_pt','PNG有效分辨率_ppi'])
  for item in index:
   r=pdfmap[item['file']];w.writerow([item['file'],item['title'],len(item['panels']),180,round(r['height_mm'],2),155,round(r['min_report_font_pt'],3),round(r['max_report_font_pt'],3),round(next(p['report_ppi'] for p in png if p['file']==item['file']),1)])
 mainfont=min(x['min_report_font_pt'] for x in figs);maxfont=max(x['max_report_font_pt'] for x in figs)
 summary={'status':'passed','date':'2026-11-05','figures':len(index),'panels':sum(len(x['panels']) for x in index),
  'separate_figure_formats':['PDF','SVG','PNG'],'figure_width_mm':180,'report_figure_width_mm':155,
  'figure_height_max_mm':max(r['height_mm'] for r in figs),'regular_axis_report_pt':8.9986111111,'annotation_report_pt':9.4980555556,'report_font_min_including_math_pt':mainfont,'report_font_max_pt':maxfont,
  'out_of_bounds_glyphs':sum(len(r['out_of_bounds_glyphs']) for r in figs),'type3_font_count':sum(len(r['type3_fonts']) for r in figs),
  'svg_reference_errors':len(svg_errors),'CRITICAL':0,'MAJOR':0,'MINOR':0,
  'protected_source_files':integrity['source_files_checked'],'protected_previous_files':integrity['previous_protected_files_checked'],
  'trajectory_hash_checks':integrity['synthetic_trajectories_checked'],
  'reports':[{'file':p.name,'pages':len(PdfReader(p).pages)} for p in (OUT/'documents').glob('*.pdf')],
  'word_pagination':'Word page count depends on its renderer; image placement widths verified in DOCX XML',
  'font_choices':'Arial for Latin; Microsoft YaHei for Chinese fallback; embedded TrueType PDF and live SVG text',
  'confidence_intervals':'Figure means and paired differences use 95% trajectory-level t intervals unless noted; original numeric tables retain stored bootstrap intervals',
  'no_original_data_or_algorithms_changed':True}
 write(OUT/'audit/final_validation.json',summary)
 versions={'python':platform.python_version()}
 for package in ['numpy','Pillow','pypdf','reportlab','pdfplumber','python-docx']:
  try:versions[package]=metadata.version(package)
  except metadata.PackageNotFoundError:pass
 write(OUT/'audit/document_environment.json',versions)
 inventory=['| 文件名 | 子图数 | 独立图尺寸/mm | 正文宽度/mm |','|---|---:|---:|---:|']
 for item in index:inventory.append(f"| {item['file']} | {len(item['panels'])} | 180 × {pdfmap[item['file']]['height_mm']:.1f} | 155 |")
 report_text='；'.join(f"{r['file']}：{r['pages']}页" for r in summary['reports'])
 text=f'''# CAVE图表与结题报告：2026年11月5日版

本版共34组图、113个独立子图。原始数据、算法及已有实验结果保持冻结。图型沿用已确认方案，正文、图注和引用已同步更新。历史单轨迹七组实验放入附录A，未与十条最终留出轨迹合并计算独立重复。

## 文件与版式

`documents/`包含合并稿、理论与实验修订稿的PDF、Word、HTML、Markdown，以及结构化正文JSON。{report_text}。PDF中直接嵌入矢量图。Word使用360 dpi PNG，并统一插入为15.5厘米宽。

`figures/`的34个同名文件各有PDF、SVG、PNG三种格式。独立图宽180毫米，最高{summary['figure_height_max_mm']:.1f}毫米。`panels/`保留113个独立子图，`legends/`保留可单独放置的图例。PDF文字使用嵌入式TrueType字体，SVG文字保持可编辑。中文采用微软雅黑，拉丁文字采用Arial。

## 落版检查

报告插图宽155毫米。坐标与刻度约9.00 pt，图内数据注释约9.50 pt，子图字母约10.33 pt。包含数学上下标后，实际最小字号约{mainfont:.2f} pt，最大约{maxfont:.2f} pt。全部图宽、真实Text对象和导出PDF均已检查。PNG为RGB、360 dpi，正文插入后的有效分辨率约418 dpi。

最终检查：文字越界0处，Type 3字体0个，SVG引用缺失0处，CRITICAL/MAJOR/MINOR均为0。独立图中文字比传统5—7 pt的出版字号更大，以适应中文报告阅读；上下标仍保持在5 pt以上。`audit/report_font_audit.json`记录实际报告页中的字号，`图表落版清单.csv`逐图列出尺寸和字号。

## 图型与编码

历史原字段改为全量ECDF，保留零值、极值及尾部局部窗。能力矩阵与质量矩阵保持离散编码，历史覆盖改用两个会话的真实经过时间。多源信号以节点×时间热图配合同一节点波形展示。逐日ECDF使用节点·分钟等权。

空间图分列三个时刻的均值风险与一幅共享速度标准差。无支持域使用灰色。标准差色标为0—0.18毫米/秒，覆盖有效支持域的最大值{numbers['supported_velocity_sd_range_mm_s'][1]:.5f}。风险分数和速度标准差保持不同量纲。隐藏位置密度图按三个位置分面，同时给出区间宽度。

模态组合使用成员矩阵与配对差值。故障类型使用类别×方法点阵。区域关联展示六条验证筛选规则的留出收益，保留两个负均值。模式编号采用类别栅格，原型总数另用阶梯曲线。消融图同时提供全范围和零附近放大图，二因素交互沿用原报告R10+R01−R11−R00的方向。

## 统计与来源

模型种子先在轨迹内平均。除图注另有说明，新增误差棒为独立轨迹均值或配对差值的95% t区间。原数值表保留原有bootstrap区间与Wilcoxon检验，两者在文中分别标明。跨种子ARI每个粒度只有一个汇总值，未将重复行视为独立重复。单轨迹时间块与随机种子不作为独立工程场景。

`source_data/`保存绘图数值和轴信息，空间风险另提供逐六边形CSV。旧串联编码图的三个配置补算了冻结模型逐块推理，汇总误差与原结果一致；未重新训练。`production_manifest.json`对应图型、子图、来源和图注。`audit/`保存字体、几何、SVG引用、数据哈希及数值检查。55个直接来源、31个旧版受保护文件及46条扩充轨迹的哈希检查均通过。

## 可重复运行

在项目根目录依次运行绘图、矢量组装与报告、审查、打包。保留当前项目的原数据与结果目录。绘图环境需要numpy、scipy、matplotlib、scikit-learn、threadpoolctl和torch；文档环境需要reportlab、pypdf、pdfplumber、python-docx和Pillow。PNG组装预览使用Poppler。中文字体来自本机Windows字体。

```powershell
.\\research\\.venv\\Scripts\\python.exe .\\research\\figure_production_20261105\\produce_panels.py
```

其余三个脚本使用安装了文档依赖的Python依次执行：`assemble_report.py assemble reports`、`audit_delivery.py figures sources reports`、`deliver.py`。绘图风格模块保存在`research/figure_production_20261105/vendor/`，附原作者MIT许可。两种运行环境的版本信息保存在审查目录。

## 逐图清单

'''+'\n'.join(inventory)+'\n'
 (OUT/'README.md').write_text(text,encoding='utf-8')
 (OUT/'audit/落版与导出验收.md').write_text(f'''# 图表最终验收

日期：2026年11月5日。34组图、113个子图均通过检查。

| 检查项 | 结果 |
|---|---|
| 独立图宽 | 全部180 mm |
| 正文实际插入宽 | 全部155 mm |
| 常规坐标与刻度字号 | 约9.00 pt |
| 图内注释字号 | 约9.50 pt |
| 数学上下标最小字号 | {mainfont:.2f} pt |
| 子图字母字号 | 约10.33 pt |
| PDF矢量与字体 | 嵌入TrueType；Type 3为0 |
| SVG可编辑性 | 有效live text，引用错误0 |
| PNG | RGB，360 dpi |
| 文字越界 | 0 |
| 原始与旧版文件 | 55来源、31旧文件、46轨迹哈希均未改变 |
| 严重程度 | CRITICAL 0；MAJOR 0；MINOR 0 |

采用Arial与中文微软雅黑组合以覆盖中文字符；数学上下标低于常规文字但高于5 pt。PDF报告直接嵌入矢量图，Word按15.5 cm宽插入相同360 dpi图。Word页数随本机分页引擎变化；实际图宽已核验。
''',encoding='utf-8')
 gallery=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>CAVE全部图表</title><style>body{max-width:1100px;margin:30px auto;padding:20px;font:15px/1.7 "Microsoft YaHei",sans-serif;color:#202a31}figure{margin:40px 0;border-top:1px solid #ccd4da;padding-top:18px}img{width:100%;height:auto}a{color:#007F73}figcaption{margin-top:15px}</style><h1>CAVE图表目录 · 2026年11月5日</h1><p>34组图，点击下方格式链接获取独立文件。全部使用实际冻结数据或标明的方法示意。</p>']
 for item in index:
  name=item['file'];gallery.append('<figure><h2>'+html.escape(item['title'])+'</h2><img loading="lazy" src="figures/'+name+'.png"><figcaption>'+html.escape(item['note'])+'</figcaption><p>'+' · '.join('<a href="figures/'+name+'.'+ext+'">'+ext.upper()+'</a>' for ext in ['pdf','svg','png'])+'</p></figure>')
 gallery.append('</html>');(OUT/'图表浏览.html').write_text('\n'.join(gallery),encoding='utf-8')
 # A self-contained release inventory lets later modifications be detected.
 files=[p for p in OUT.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not p.name.endswith('_layout.pdf') and p.name!='release_checksums.json']
 checksums={str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
 codefiles=[p for p in CODE.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
 checksums.update({str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in codefiles})
 write(OUT/'release_checksums.json',checksums)
 files.append(OUT/'release_checksums.json');dest=ROOT/'deliverables';dest.mkdir(exist_ok=True);archive=dest/'CAVE_Figures_Report_20261105.zip'
 with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for p in files+codefiles:z.write(p,str(p.relative_to(ROOT)))
  z.writestr('README.md','解压后请打开 reports/figure_production_20261105/图表浏览.html 或 documents 中的报告。下文的输出目录均相对于 reports/figure_production_20261105/；绘图代码位于 research/figure_production_20261105/。\n\n'+text)
 with zipfile.ZipFile(archive) as z:assert z.testzip() is None;count=len(z.namelist())
 print('VALIDATED',summary,flush=True);print('ZIP',str(archive),round(archive.stat().st_size/1024**2,2),'MiB',count,'entries',flush=True)

if __name__=='__main__':main()
