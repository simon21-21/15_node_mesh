"""Freeze Dataset0 metadata and SHA256 after generation, exports and validation."""
from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parents[1];d=r/'data/Dataset0';web=r/'dist/assets/Dataset0'
m=json.loads((d/'summary.json').read_text(encoding='utf-8'));m['files']=[]
for p in sorted(d.iterdir()):
 if p.is_file() and p.name!='manifest.json':
  with p.open('rb') as stream: digest=hashlib.file_digest(stream,'sha256').hexdigest()
  m['files'].append(dict(path=p.name,bytes=p.stat().st_size,sha256=digest))
m['total_file_bytes']=sum(f['bytes'] for f in m['files']);(d/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
print('Frozen',len(m['files']),'files,',round(m['total_file_bytes']/1048576,1),'MiB')
