"""Local web server + read-only gateway bridge + robot evidence interface."""
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
from urllib.request import urlopen
from pathlib import Path
import argparse,base64,ipaddress,json,mimetypes,threading,time,uuid,sys,webbrowser
ROOT=Path(__file__).resolve().parent
EVENTS=[];LOCK=threading.Lock()
CACHE={};CACHE_LOCK=threading.Lock()
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'dist'),**kwargs)
 def end_headers(self):
  self.send_header('Cache-Control','no-cache')
  self.send_header('X-Content-Type-Options','nosniff')
  super().end_headers()
 def json(self,payload,status=200):
  data=json.dumps(payload,ensure_ascii=False).encode('utf8');self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
 def do_GET(self):
  p=urlparse(self.path);q=parse_qs(p.query)
  if p.path=='/api/live':
   gateway=q.get('gateway',[self.server.gateway])[0].rstrip('/')
   try:
    u=urlparse(gateway)
    if u.scheme!='http' or u.username or u.password or u.path not in ('','/') or u.query:raise ValueError('Gateway must be an HTTP host and port')
    host=u.hostname
    if host not in ('localhost',):
     ip=ipaddress.ip_address(host)
     if not (ip.is_private or ip.is_loopback):raise ValueError('Gateway must be local or on a private network')
    with CACHE_LOCK:
     cached=CACHE.get(gateway)
     if cached and time.monotonic()-cached[0]<.095:data=cached[1]
     else:
      with urlopen(gateway+'/api/snapshot?limit=1',timeout=.8) as response:
       raw=response.read(2_000_000)
      data=json.loads(raw);CACHE[gateway]=(time.monotonic(),data)
    self.json(data)
   except Exception as e:self.json({'error':str(e),'connected':False},503)
   return
  if p.path=='/api/evidence':
   with LOCK:self.json({'events':EVENTS.copy()})
   return
  if p.path.startswith('/evidence-files/'):
   name=p.path.rsplit('/',1)[-1];file=ROOT/'runtime/evidence'/name
   if not file.is_file():self.send_error(404);return
   data=file.read_bytes();self.send_response(200);self.send_header('Content-Type',mimetypes.guess_type(name)[0] or 'application/octet-stream');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
  if p.path=='/api/health':self.json({'ok':True,'service':'cave-risk-observatory','gateway':self.server.gateway,'render':'browser requestAnimationFrame','bridge_max_hz':10});return
  super().do_GET()
 def do_POST(self):
  p=urlparse(self.path);length=int(self.headers.get('Content-Length','0'))
  origin=self.headers.get('Origin')
  if origin and urlparse(origin).hostname not in ('localhost','127.0.0.1','::1'):self.json({'error':'Only local origins may write'},403);return
  if p.path=='/api/recording':
   if not 0<length<300_000_000:self.json({'error':'Invalid recording size'},413);return
   name=parse_qs(p.query).get('name',['cave-inspection-demo.webm'])[0]
   if name not in {f'cave-inspection-demo{suffix}.{ext}' for suffix in ('','-west','-opposite','-inside') for ext in ('webm','mp4')}:self.json({'error':'Invalid recording filename'},400);return
   folder=ROOT/'recordings';folder.mkdir(exist_ok=True);file=folder/name
   with file.open('wb') as stream:
    remaining=length
    while remaining:
     chunk=self.rfile.read(min(1024*1024,remaining))
     if not chunk:raise ConnectionError('Recording upload interrupted')
     stream.write(chunk);remaining-=len(chunk)
   self.json({'ok':True,'name':name,'bytes':length});return
  if p.path=='/api/evidence':
   if not 0<length<12_000_000:self.json({'error':'Invalid evidence size'},413);return
   try:
    event=json.loads(self.rfile.read(length));node=int(event['nodeId'])
    if not 1<=node<=15:raise ValueError('nodeId must be 1..15')
    identifier=uuid.uuid4().hex
    if 'image_base64' in event:
     mime=event.get('mime','image/jpeg')
     if mime not in ('image/jpeg','image/png'):raise ValueError('JPEG or PNG required')
     data=base64.b64decode(event['image_base64'],validate=True)
     if not (data.startswith(b'\xff\xd8\xff') or data.startswith(b'\x89PNG\r\n\x1a\n')):raise ValueError('Invalid image signature')
     ext='.jpg' if mime=='image/jpeg' else '.png';folder=ROOT/'runtime/evidence';folder.mkdir(parents=True,exist_ok=True);(folder/(identifier+ext)).write_bytes(data);url='/evidence-files/'+identifier+ext
    else:
     url=str(event['url'])
     if not url.startswith(('assets/','/evidence-files/')):raise ValueError('Use image_base64 or a local image URL')
    result={'id':identifier,'nodeId':node,'url':url,'caption':str(event.get('caption',''))[:300],'confidence':event.get('confidence'),'simulated':bool(event.get('simulated',False)),'timestamp':time.time()}
    result['defect']=str(event.get('defect',''))[:80]
    result['defect_en']=str(event.get('defect_en',''))[:80]
    annotation=event.get('annotation')
    if annotation is not None:
     if not isinstance(annotation,dict):raise ValueError('Invalid annotation')
     box=annotation.get('box');polygon=annotation.get('polygon')
     if box is not None and (not isinstance(box,list) or len(box)!=4 or not all(isinstance(v,(int,float)) and 0<=v<=1 for v in box) or box[0]+box[2]>1 or box[1]+box[3]>1):raise ValueError('Box coordinates must be normalized inside the image')
     if polygon is not None and (not isinstance(polygon,list) or not 3<=len(polygon)<=32 or not all(isinstance(p,list) and len(p)==2 and all(isinstance(v,(int,float)) and 0<=v<=1 for v in p) for p in polygon)):raise ValueError('Polygon coordinates must be normalized inside the image')
     result['annotation']={'box':box,'polygon':polygon}
    with LOCK:
     EVENTS.append(result)
     del EVENTS[:-100]
    self.json(result,201)
   except Exception as e:self.json({'error':str(e)},400)
   return
  self.send_error(404)

def main():
 mimetypes.add_type('text/javascript','.js')
 p=argparse.ArgumentParser()
 p.add_argument('--port',type=int,default=8790)
 p.add_argument('--gateway',default='http://127.0.0.1:8765')
 p.add_argument('--open-browser',action='store_true')
 a=p.parse_args()
 url=f'http://127.0.0.1:{a.port}'
 if not (ROOT/'dist/index.html').is_file():
  print('ERROR: dist/index.html is missing. Keep start.cmd, server.py and dist together.',flush=True)
  return 1
 try:
  server=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
 except OSError as error:
  print(f'ERROR: Cannot listen on {url}: {error}',flush=True)
  print('If another CAVE window is already running, use its page. Otherwise try: python server.py --port 8791 --open-browser',flush=True)
  return 1
 server.gateway=a.gateway
 print(f'CAVE observatory READY: {url}',flush=True)
 print('Keep this window open while using the interface. Press Ctrl+C to stop.',flush=True)
 if a.open_browser:
  # The listening socket already exists. Serve requests as the browser opens.
  def open_page():
   try:webbrowser.open(url,new=2)
   except Exception as error:print(f'Browser could not open automatically: {error}. Open {url} manually.',flush=True)
  threading.Thread(target=open_page,daemon=True).start()
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close()
 return 0

if __name__=='__main__':
 sys.exit(main())
