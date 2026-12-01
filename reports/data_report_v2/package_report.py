
"""Package the revised report with source, trained outputs and small replay assets."""
from pathlib import Path
import zipfile,hashlib,json
ROOT=Path(__file__).resolve().parents[2];O=Path(__file__).resolve().parent
target=O/'CAVE_Report_V2_Complete.zip'
files=[]
for p in O.rglob('*'):
 if not p.is_file() or p==target:continue
 rel=p.relative_to(O)
 if any(x in rel.parts for x in ['runtime','__pycache__']):continue
 if p.name in ['science_report_template.txt','package_manifest.json']:continue
 files.append(p)
for name in ['audit_summary.json','real_clean_view.npz','dataset0_view.npz','spatial_holdout.csv','data_dictionary.csv','historical_sessions.csv']:
 p=ROOT/'reports/data_report_20261027'/name
 if p.exists():files.append(p)
for name in ['site-constraints.json','coverage-inspections.json','Dataset0/spatial.json','Dataset0/day-1.json','Dataset0/day-2.json','Dataset0/day-3.json','Dataset0/day-4.json']:
 p=ROOT/'cave_monitor/dist/assets'/name
 if p.exists():files.append(p)
for name in ['nodes.json','events.json','manifest.json','feedback.json','pilot.json']:
 p=ROOT/'cave_monitor/data/Dataset0'/name
 if p.exists():files.append(p)
# Minimal helper module used by the V1 spatial validation inputs.
for name in ['cave_monitor/scripts/dataset0_model.py']:
 p=ROOT/name
 if p.exists():files.append(p)
manifest=[dict(path=str(p.relative_to(ROOT)).replace('\\','/'),bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(set(files))]
(O/'package_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
files.append(O/'package_manifest.json')
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in sorted(set(files)):z.write(p,str(p.relative_to(ROOT)))
 z.writestr('README_Report_V2_CN.md',(O/'README_CN.md').read_text(encoding='utf-8'))
with zipfile.ZipFile(target) as z:assert z.testzip() is None
print(json.dumps(dict(archive=str(target),bytes=target.stat().st_size,files=len(files)+1,sha256=hashlib.sha256(target.read_bytes()).hexdigest())))

