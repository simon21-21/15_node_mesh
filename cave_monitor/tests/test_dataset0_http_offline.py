"""Offline transport-handler checks for sandbox environments without loopback access."""
import io,json,sys,tempfile
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
original=server.ROOT
base=Path(__file__).resolve().parents[1]/'runtime'
base.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=base) as folder:
    assert Path(folder).resolve().is_relative_to(base.resolve())
    server.ROOT=Path(folder); data=server.ROOT/'data/Dataset0';data.mkdir(parents=True);(data/'features_60s.csv.gz').write_bytes(b'offline-fixture')
    def call(path):
        h=object.__new__(server.Handler);h.path=path;h.server=SimpleNamespace(gateway='http://127.0.0.1:8765');h.wfile=io.BytesIO();h.response_headers={}
        h.send_response=lambda code:setattr(h,'code',code);h.send_header=lambda k,v:h.response_headers.update({k:v});h.end_headers=lambda:None;h.send_error=lambda code:setattr(h,'code',code)
        h.do_GET();return h
    result=call('/api/dataset0/download?file=features_60s.csv.gz');assert result.code==200 and result.wfile.getvalue()==b'offline-fixture' and result.response_headers['Content-Type']=='application/gzip'
    result=call('/api/dataset0/download?file=../server.py');assert result.code==400
    result=call('/api/dataset0/download?file=observations.csv.gz');assert result.code==404
    result=call('/api/health');assert result.code==200 and json.loads(result.wfile.getvalue())['ok']
    payload=b'video-fixture'
    h=object.__new__(server.Handler);h.path='/api/recording?name=cave-inspection-demo-dataset0-m23.webm';h.headers={'Content-Length':str(len(payload)),'Origin':'http://127.0.0.1:8790'};h.rfile=io.BytesIO(payload);h.wfile=io.BytesIO();h.send_response=lambda code:setattr(h,'code',code);h.send_header=lambda *a:None;h.end_headers=lambda:None
    h.do_POST();assert h.code==200;assert (server.ROOT/'recordings/cave-inspection-demo-dataset0-m23.webm').read_bytes()==payload
server.ROOT=original
print('PASS: offline HTTP handlers: file whitelist, streamed body, content type, missing file, health; actual loopback not verified')
