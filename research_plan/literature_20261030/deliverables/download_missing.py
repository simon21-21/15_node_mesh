"""Restore missing PDFs from recorded public URLs. Existing files are never overwritten."""
from pathlib import Path
import hashlib
import json
import time
import urllib.request

root=Path(__file__).resolve().parent
records=json.loads((root/'literature_manifest.json').read_text(encoding='utf8'))
for r in records:
 target=root/r['local_pdf']
 if target.exists():continue
 target.parent.mkdir(exist_ok=True)
 print('Downloading',r['id'],r['title'],flush=True)
 partial=target.with_suffix('.part')
 for attempt in range(3):
  try:
   request=urllib.request.Request(r['pdf_url'],headers={'User-Agent':'PersonalResearchLibrary/1.0'})
   with urllib.request.urlopen(request,timeout=60) as response, partial.open('wb') as f:
    while True:
     block=response.read(262144)
     if not block:break
     f.write(block)
   data=partial.read_bytes()
   if not data.startswith(b'%PDF-'):raise ValueError('source did not return a PDF')
   if hashlib.sha256(data).hexdigest()!=r['sha256']:
    different=target.with_suffix('.unverified.pdf');partial.replace(different)
    print('Source version changed; preserved for manual review:',different.name,flush=True)
   else:partial.replace(target);print('Verified',r['id'],flush=True)
   break
  except Exception as e:
   print('Attempt',attempt+1,'failed:',str(e),flush=True)
   if attempt<2:time.sleep(5)
 time.sleep(3)
