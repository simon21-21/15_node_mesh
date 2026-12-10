"""Embed actual recorded C++ trace payload into an offline demonstration page."""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parent
def main():
    payload=ROOT/'results/demo_payload.json'
    data=json.loads(payload.read_text(encoding='utf-8'))
    assert set(data['methods'])=={'fixed_threshold','deep_online'} and len(data['cases'])==3
    content=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    template=(ROOT/'player.template.html').read_text(encoding='utf-8');assert template.count('__PAYLOAD__')==1
    (ROOT/'demo.html').write_text(template.replace('__PAYLOAD__',content),encoding='utf-8')
    print('Built offline player:',(ROOT/'demo.html').stat().st_size,'bytes; payload SHA256',hashlib.sha256(payload.read_bytes()).hexdigest())
if __name__=='__main__':main()
