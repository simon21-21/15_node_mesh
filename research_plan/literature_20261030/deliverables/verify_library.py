"""Verify the delivered literature library without third-party Python packages."""
from pathlib import Path
import hashlib
import json
import sys

root=Path(__file__).resolve().parent
records=json.loads((root/'literature_manifest.json').read_text(encoding='utf8'))
errors=[]; hashes=set(); total=0
for r in records:
 p=root/r['local_pdf']
 if not p.is_file():errors.append(f'{r["id"]}: missing file');continue
 data=p.read_bytes();digest=hashlib.sha256(data).hexdigest();total+=len(data)
 if digest!=r['sha256']:errors.append(f'{r["id"]}: SHA-256 mismatch')
 if len(data)!=r['bytes']:errors.append(f'{r["id"]}: size mismatch')
 if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-4096:]:errors.append(f'{r["id"]}: invalid PDF envelope')
 if digest in hashes:errors.append(f'{r["id"]}: duplicate content')
 hashes.add(digest)
if len(records)!=100 or len(list((root/'papers').glob('*.pdf')))!=100:errors.append('expected exactly 100 records and PDFs')
print(json.dumps({'records':len(records),'unique_files':len(hashes),'total_bytes':total,'passed':not errors,'errors':errors},ensure_ascii=False,indent=2))
sys.exit(1 if errors else 0)
