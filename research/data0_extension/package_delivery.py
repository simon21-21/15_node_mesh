"""Package reports/evidence, the full generated dataset and all experiment outputs separately."""
from pathlib import Path
import json,hashlib,zipfile,sys

ROOT=Path(__file__).resolve().parents[2];O=ROOT/'reports/final_study_20261030';P=O/'deliverables';P.mkdir(exist_ok=True)
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def archive(path,files):
 rows=[]
 with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
  for p in sorted(set(files)):
   relative=str(p.relative_to(ROOT)).replace('\\','/');kind=zipfile.ZIP_STORED if p.suffix in ['.npz','.pt','.docx','.bin','.png'] else zipfile.ZIP_DEFLATED
   z.write(p,relative,compress_type=kind);rows.append(dict(path=relative,bytes=p.stat().st_size,sha256=digest(p)))
  z.writestr('PACKAGE_CONTENTS.json',json.dumps(rows,ensure_ascii=False,indent=2))
 with zipfile.ZipFile(path) as z:assert z.testzip() is None
 return dict(name=path.name,path=str(path),files=len(rows),bytes=path.stat().st_size,sha256=digest(path))
def main():
 assert read(O/'audit/validation.json')['passed'] and read(O/'audit/document_validation.json')['passed']
 evidence=[]
 for folder in ['documents','figures','audit','literature']:
  evidence.extend(p for p in (O/folder).rglob('*') if p.is_file())
 evidence.extend(p for p in (ROOT/'research/data0_extension').glob('*') if p.is_file() and p.suffix in ['.py','.txt','.md'])
 evidence.extend(p for p in (ROOT/'reports/data_report_v2/vendor').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
 for name in ['report_content.json','figure_index.json'] :evidence.append(ROOT/'reports/data_report_v2'/name)
 # Retained legacy figures already exist under the new figures tree.
 for p in (O/'results').rglob('*'):
  if not p.is_file():continue
  if p.suffix in ['.json','.csv','.jsonl','.bin','.pt'] or p.name.startswith('model_') or p.parent.name in ['advanced','advanced_confirmatory'] or p.name in ['confirmatory_trace_36_11_6_Full_none.npz','codec_example.npz','quality_analysis_view_example.npz']:evidence.append(p)
 evidence.extend(p for p in (O/'data').rglob('*.json'));evidence.append(O/'data/confirmatory/scene_36.npz');evidence.append(ROOT/'cave_monitor/data/Dataset0/nodes.json');evidence.append(O/'runtime/environment.json');evidence.append(O/'README_CN.md')
 records=[];records.append(archive(P/'CAVE_Data0_Final_Evidence_20261030.zip',evidence))
 records.append(archive(P/'Data0_Extended_Dataset_20261030.zip',[p for p in (O/'data').rglob('*') if p.is_file()]))
 records.append(archive(P/'Data0_All_Experiment_Outputs_20261030.zip',[p for p in (O/'results').rglob('*') if p.is_file()]))
 reportfiles=[p for name in ['documents','figures','literature'] for p in (O/name).rglob('*') if p.is_file()]
 records.append(archive(P/'CAVE_Reports_Figures_20261030.zip',reportfiles))
 manifest=dict(created='2026-10-30',archives=records,main_documents=read(O/'audit/document_validation.json')['documents'],data=read(O/'data/manifest.json')['split_roles'],raw_new_observations='synthetic proxy only',scope='evidence archive has all aggregate results and representative traces; dataset and complete raw experiment outputs are separate archives')
 (P/'delivery_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
 md=['# 交付清单','', '合并稿保留已有数据、风险和巡检章节，后篇加入本轮理论与实验。理论与实验修订稿可直接并入结题材料。两者位于documents，提供PDF、Word、Markdown和离线HTML。','', '| 文件 | 大小／MiB | 内容 |','|---|---:|---|']
 descriptions=['报告、文献设计、数据卡、代码、配置、16组中文图、全部汇总结果、冻结模型和代表轨迹；含重生成说明','46条完整四天模拟轨迹、配置、来源、独立划分、事件与哈希','全部开发与留出实验输出，包括全部轨迹记录、检查点、失败结果及修正记录','合并报告与理论实验修订稿的四种格式，全部图表、绘图数据、文献设计与数据卡；不含程序代码']
 for r,desc in zip(records,descriptions):md.append(f"| {r['name']} | {r['bytes']/2**20:.2f} | {desc} |")
 md += ['', '每个压缩包内含PACKAGE_CONTENTS.json，逐文件列出相对路径、字节数和SHA-256。压缩包本身的哈希见delivery_manifest.json。原始历史数据、原Dataset0和既有代码未覆盖。','', '主要结论：互补融合修复低秩局部信息损失。最终留出上主动反馈nMAE为0.02796，轮询为0.02767，主动策略约高1.02%。跨区域关联与整体协同收益保留未通过的结果。全部新增数据为模拟，现场计量与工程信息待补。']
 (P/'交付清单.md').write_text('\n'.join(md),encoding='utf-8');print(json.dumps(records,ensure_ascii=False),flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
