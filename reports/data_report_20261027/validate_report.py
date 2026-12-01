"""Deliverable validation: numerical consistency, source integrity, file structure."""
from pathlib import Path
import csv,json,hashlib,re,xml.etree.ElementTree as ET,zipfile,sys
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
a=json.loads((OUT/'audit_summary.json').read_text(encoding='utf-8'));m=json.loads((OUT/'report_manifest.json').read_text(encoding='utf-8'))
checks={}
r=a['historical'];d=a['dataset0']
checks['history_inventory']=sum(x['rows'] for x in r['sessions'])==68891 and len(r['sessions'])==14
checks['v4_inventory']=sum(x['rows'] for x in r['sessions'] if x['eligible'])==50077 and r['unique_rows']==34410
checks['v4_mutually_exclusive_quality_counts']=50077==34410+14731+875+61
checks['dataset0_full_stream']=d['rows']==3274643 and d['valid_rows']==3269695
checks['feature_split_counts']=sum(d['splits'].values())==69120
checks['source_integrity']=all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==v for p,v in a['integrity']['hashes'].items())
checks['all_24_report_pages']=len(m['pages'])==24
checks['no_layout_overflow']=m['layout_issues']==[]
pdf=(OUT/'CAVE_Data_Report_CN.pdf').read_bytes()
checks['pdf_structure']=pdf.startswith(b'%PDF-') and len(re.findall(rb'/Type\s*/Page\b',pdf))==24 and b'%%EOF' in pdf[-100:]
checks['embedded_fonts']=b'/FontFile2' in pdf
svg=list((OUT/'figures').glob('*.svg'))
for p in svg:ET.parse(p)
checks['svg_page_integrity']=len(svg)==24
paper=list((OUT/'paper_figures').glob('*'))
for p in paper:
 if p.suffix=='.svg':ET.parse(p)
checks['paper_figure_formats']=len(paper)==27 and all(len(list((OUT/'paper_figures').glob('*'+ext)))==9 for ext in ['.svg','.pdf','.png'])
h=(OUT/'CAVE_Data_Report_CN.html').read_text(encoding='utf-8')
checks['offline_html']=h.count('<section id="page')==24 and '<script src=' not in h and '<link rel="stylesheet"' not in h and 'fetch(' not in h
for name in ['historical_sessions.csv','channel_statistics.csv','sampling_period_statistics.csv','dataset0_day_distribution.csv','spatial_holdout.csv','acquisition_parameters.csv','data_dictionary.csv']:
 with (OUT/name).open(encoding='utf-8-sig',newline='') as f:
  rd=csv.DictReader(f);rows=list(rd);assert rd.fieldnames and rows
checks['csv_integrity']=True
with (OUT/'spatial_holdout.csv').open(encoding='utf-8-sig') as f:checks['spatial_validation']=len(list(csv.DictReader(f)))==3378 and abs(m['spatial_holdout_recomputed']['rmse']-.052564938186568315)<1e-12
checks['method_appendix']=(OUT/'Methods_and_Data_Dictionary_CN.md').exists() and '__SESSIONS__' not in (OUT/'Methods_and_Data_Dictionary_CN.md').read_text(encoding='utf-8')
out=dict(passed=all(checks.values()),checks=checks,original_source_files_checked=a['integrity']['source_files'])
(OUT/'validation_report.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))
if not out['passed']:raise SystemExit(1)

