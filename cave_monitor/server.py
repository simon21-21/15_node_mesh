"""Local web server + read-only gateway bridge + UAV telemetry/segmentation proxy + robot evidence interface."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
from pathlib import Path
import argparse, re, base64, ipaddress, json, mimetypes, os, threading, time, uuid, sys, webbrowser

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from joint_dispatch import JointDispatchCoordinator
EVENTS = []
LOCK = threading.Lock()
CACHE = {}
CACHE_LOCK = threading.Lock()
UAV_CACHE = {}
UAV_CACHE_LOCK = threading.Lock()
UAV_PUSH_LOCK = threading.Lock()
UAV_PUSH_STATE = {
    'connected': False,
    'timestamp': 0.0,
    'monotonic': 0.0,
    'pose': {'valid': False, 'x': 0.0, 'y': 0.0, 'z': 0.0, 'yaw': 0.0},
    'trajectory': [],
    'segmentation': {'online': False},
    'captures': [],
    'latest_jpeg': None,
}
UGV_PUSH_STATE = {
    'connected': False,
    'timestamp': 0.0,
    'monotonic': 0.0,
    'pose': {'valid': False, 'x': 0.0, 'y': 0.0, 'z': 0.0, 'yaw': 0.0},
    'trajectory': [],
    'segmentation': {'online': False},
    'captures': [],
    'latest_jpeg': None,
}
CGNAT_NET = ipaddress.ip_network('100.64.0.0/10')


def _validate_private_http(raw_url: str, label: str = 'Gateway') -> str:
    target = (raw_url or '').strip().rstrip('/')
    u = urlparse(target)
    if u.scheme != 'http' or u.username or u.password or u.path not in ('', '/') or u.query:
        raise ValueError(f'{label} must be an HTTP host and port')
    host = u.hostname
    if host not in ('localhost',):
        ip = ipaddress.ip_address(host)
        if not (ip.is_private or ip.is_loopback or ip in CGNAT_NET):
            raise ValueError(f'{label} must be local or on a private/CGNAT network')
    return target


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / 'dist'), **kwargs)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()

    def json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode('utf8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _uav_target(self, q):
        raw = q.get('uav', [getattr(self.server, 'uav', 'http://100.78.101.166:8090')])[0]
        return _validate_private_http(raw, 'UAV bridge')

    def _inspection_proxy(self,body=None,telemetry=False):
        gateway=_validate_private_http(self.server.gateway,'Gateway')
        target=gateway+('/api/inspection/telemetry' if telemetry else '/api/inspection/source' if body is not None else '/api/inspection')
        request=Request(target,data=json.dumps(body).encode('utf-8') if body is not None else None,
                        headers={'Content-Type':'application/json'})
        with urlopen(request,timeout=2.) as response:return json.loads(response.read(200000))

    def _joint(self):
        coord = getattr(self.server, 'joint', None)
        if coord is None:
            coord = JointDispatchCoordinator(
                gateway_url=getattr(self.server, 'gateway', 'http://127.0.0.1:8765'),
                uav_cmd_url=getattr(self.server, 'uav_cmd', 'http://100.118.209.118:8095'),
                ugv_cmd_url=getattr(self.server, 'ugv_cmd', ''),
                validate_url=_validate_private_http,
            )
            self.server.joint = coord
        return coord

    def do_GET(self):
        p = urlparse(self.path)
        q = parse_qs(p.query)

        if p.path == '/api/joint/status':
            poll_v = q.get('poll_vehicles', ['0'])[0] in ('1', 'true', 'yes')
            self.json(self._joint().snapshot(refresh=True, poll_vehicles=poll_v))
            return

        if p.path=='/api/inspection':
            try:self.json(self._inspection_proxy())
            except Exception as exc:self.json({'error':str(exc)},503)
            return
        if p.path == '/api/dataset0/download':
            name = q.get('file', [''])[0]
            allowed = {
                'observations.csv.gz', 'ground_truth.csv.gz', 'estimates.csv.gz',
                'manifest.json', 'summary.json', 'nodes.json', 'events.json',
                'feedback.json', 'missions.json', 'splits.json', 'sampling_changes.json',
                'validation.json', 'README_CN.md', 'features_60s.csv.gz',
                'features_schema.json', 'routes-validation.json',
            }
            if name not in allowed:
                self.json({'error': 'Unknown Dataset0 file'}, 400)
                return
            file = ROOT / 'data' / 'Dataset0' / name
            if not file.is_file():
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header(
                'Content-Type',
                'application/gzip' if name.endswith('.gz')
                else 'application/json' if name.endswith('.json')
                else 'text/markdown; charset=utf-8',
            )
            self.send_header('Content-Length', str(file.stat().st_size))
            self.send_header('Content-Disposition', 'attachment; filename="Dataset0-' + name + '"')
            self.end_headers()
            with file.open('rb') as stream:
                while chunk := stream.read(1024 * 1024):
                    self.wfile.write(chunk)
            return

        if p.path == '/api/live':
            gateway = q.get('gateway', [self.server.gateway])[0].rstrip('/')
            try:
                gateway = _validate_private_http(gateway, 'Gateway')
                with CACHE_LOCK:
                    cached = CACHE.get(gateway)
                    if cached and time.monotonic() - cached[0] < 0.095:
                        data = cached[1]
                    else:
                        with urlopen(gateway + '/api/snapshot?limit=1', timeout=0.8) as response:
                            raw = response.read(2_000_000)
                        data = json.loads(raw)
                        CACHE[gateway] = (time.monotonic(), data)
                self.json(data)
            except Exception as e:
                self.json({'error': str(e), 'connected': False}, 503)
            return

        if p.path == '/api/ugv/telemetry':
            with UAV_PUSH_LOCK:
                fresh = UGV_PUSH_STATE['connected'] and (time.monotonic() - UGV_PUSH_STATE['monotonic']) < 15.0
                payload = {k: v for k, v in UGV_PUSH_STATE.items() if k not in ('latest_jpeg', 'monotonic')}
                payload['connected'] = bool(fresh)
                payload['vehicle_id'] = 'UGV-01'
                payload['source'] = 'push'
            self.json(payload)
            return

        if p.path == '/api/uav/telemetry':
            # If a recent pushed telemetry frame exists and no explicit remote URL is requested, serve it
            explicit_uav = q.get('uav', [''])[0].strip()
            with UAV_PUSH_LOCK:
                push_fresh = (
                    UAV_PUSH_STATE['connected']
                    and (time.monotonic() - UAV_PUSH_STATE['monotonic']) < 5.0
                )
                ugv_fresh = (
                    UGV_PUSH_STATE['connected']
                    and (time.monotonic() - UGV_PUSH_STATE['monotonic']) < 15.0
                )
                ugv_payload = {k: v for k, v in UGV_PUSH_STATE.items() if k not in ('latest_jpeg', 'monotonic')} if ugv_fresh else None
                if push_fresh and not explicit_uav:
                    payload = {k: v for k, v in UAV_PUSH_STATE.items() if k not in ('latest_jpeg', 'monotonic')}
                    payload['source'] = 'push'
                    if ugv_payload is not None:
                        payload['ugv'] = ugv_payload
                    self.json(payload)
                    return
            try:
                uav_url = self._uav_target(q)
                with UAV_CACHE_LOCK:
                    cached = UAV_CACHE.get(uav_url)
                    if cached and time.monotonic() - cached[0] < 0.08:
                        data = cached[1]
                    else:
                        try:
                            with urlopen(uav_url + '/api/uav/telemetry', timeout=1.0) as response:
                                data = json.loads(response.read(4_000_000))
                        except Exception:
                            # Fallback if user pointed directly at camera_live.py (:8080)
                            with urlopen(uav_url + '/status.json', timeout=1.0) as response:
                                seg = json.loads(response.read(1_000_000))
                            data = {
                                'connected': True,
                                'uav_id': 'UAV-01',
                                'timestamp': time.time(),
                                'ros_connected': False,
                                'pose': {'valid': False, 'x': 0.0, 'y': 0.0, 'z': 0.0, 'yaw': 0.0},
                                'trajectory': [],
                                'segmentation': seg,
                                'captures': [],
                            }
                        data['source'] = 'pull'
                        UAV_CACHE[uav_url] = (time.monotonic(), data)
                self.json(data)
            except Exception as e:
                with UAV_PUSH_LOCK:
                    if UAV_PUSH_STATE['connected'] and (time.monotonic() - UAV_PUSH_STATE['monotonic']) < 5.0:
                        payload = {k: v for k, v in UAV_PUSH_STATE.items() if k not in ('latest_jpeg', 'monotonic')}
                        payload['source'] = 'push'
                        self.json(payload)
                        return
                self.json({'error': str(e), 'connected': False}, 503)
            return

        if p.path == '/api/uav/stream.mjpg':
            try:
                uav_url = self._uav_target(q)
                upstream = None
                for suffix in ('/api/uav/stream.mjpg', '/stream.mjpg'):
                    try:
                        upstream = urlopen(uav_url + suffix, timeout=4.0)
                        break
                    except Exception:
                        upstream = None
                if upstream is None:
                    self.send_error(503, 'UAV MJPEG stream unavailable')
                    return
                try:
                    self.send_response(200)
                    self.send_header(
                        'Content-Type',
                        upstream.headers.get('Content-Type', 'multipart/x-mixed-replace; boundary=frame'),
                    )
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    while True:
                        chunk = upstream.read(16384)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    try:
                        upstream.close()
                    except Exception:
                        pass
            except Exception as e:
                self.json({'error': str(e)}, 503)
            return

        if p.path == '/api/uav/latest.jpg':
            try:
                uav_url = self._uav_target(q)
                data = None
                for suffix in ('/api/uav/latest.jpg', '/latest.jpg'):
                    try:
                        with urlopen(uav_url + suffix, timeout=1.5) as resp:
                            data = resp.read(5_000_000)
                        break
                    except Exception:
                        data = None
                if data is None:
                    with UAV_PUSH_LOCK:
                        data = UAV_PUSH_STATE.get('latest_jpeg')
                if not data:
                    self.send_error(503, 'No UAV frame available')
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except Exception as e:
                self.json({'error': str(e)}, 503)
            return

        if p.path.startswith('/api/uav/captures/'):
            name = os.path.basename(p.path)
            if not re.fullmatch(r'[A-Za-z0-9_-]+\.jpg', name):
                self.send_error(400)
                return
            try:
                uav_url = self._uav_target(q)
                with urlopen(uav_url + '/api/uav/captures/' + name, timeout=2.0) as resp:
                    data = resp.read(5_000_000)
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except Exception as e:
                self.json({'error': str(e)}, 404)
            return

        if p.path == '/api/evidence':
            with LOCK:
                self.json({'events': EVENTS.copy()})
            return

        if p.path.startswith('/evidence-files/'):
            name = p.path.rsplit('/', 1)[-1]
            file = ROOT / 'runtime/evidence' / name
            if not file.is_file():
                self.send_error(404)
                return
            data = file.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(name)[0] or 'application/octet-stream')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if p.path == '/api/health':
            self.json({
                'ok': True,
                'service': 'cave-risk-observatory',
                'gateway': self.server.gateway,
                'uav': getattr(self.server, 'uav', 'http://100.78.101.166:8090'),
                'render': 'browser requestAnimationFrame',
                'bridge_max_hz': 10,
            })
            return

        super().do_GET()

    def do_POST(self):
        if urlparse(self.path).path=='/api/inspection/source':
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=4096:raise ValueError('Invalid body length')
                body=json.loads(self.rfile.read(length))
                if not isinstance(body,dict):raise ValueError('Expected object')
                self.json(self._inspection_proxy(body))
            except Exception as exc:self.json({'error':str(exc)},400)
            return
        p = urlparse(self.path)
        q = parse_qs(p.query)
        length = int(self.headers.get('Content-Length', '0') or '0')
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).hostname not in ('localhost', '127.0.0.1', '::1'):
            self.json({'error': 'Only local origins may write'}, 403)
            return

        if p.path == '/api/joint/config':
            try:
                body = json.loads(self.rfile.read(min(length, 16384)) or b'{}') if length > 0 else {}
                self.json(self._joint().configure(body))
            except Exception as exc:
                self.json({'error': str(exc)}, 400)
            return

        if p.path == '/api/joint/standby':
            try:
                body = json.loads(self.rfile.read(min(length, 16384)) or b'{}') if length > 0 else {}
                self.json(self._joint().enter_standby(anomaly_nodes=body.get('anomaly_nodes')))
            except Exception as exc:
                self.json({'error': str(exc)}, 400)
            return

        if p.path == '/api/joint/launch':
            try:
                body = json.loads(self.rfile.read(min(length, 16384)) or b'{}') if length > 0 else {}
                self.json(self._joint().launch(
                    platforms=body.get('platforms'),
                    auto_arm=bool(body.get('auto_arm', False)),
                    force=bool(body.get('force', False)),
                ))
            except Exception as exc:
                self.json({'error': str(exc)}, 400)
            return

        if p.path == '/api/joint/abort':
            self.json(self._joint().abort())
            return

        if p.path == '/api/joint/reset':
            self.json(self._joint().reset())
            return

        if p.path == '/api/joint/simulate':
            try:
                body = json.loads(self.rfile.read(min(length, 16384)) or b'{}') if length > 0 else {}
                nodes = body.get('nodes') or []
                self.json(self._joint().simulate_anomalies(nodes))
            except Exception as exc:
                self.json({'error': str(exc)}, 400)
            return

        if p.path == '/api/uav/reset_trajectory':
            with UAV_PUSH_LOCK:
                UAV_PUSH_STATE['trajectory'] = []
            try:
                uav_url = self._uav_target(q)
                req = Request(uav_url + '/api/uav/reset_trajectory', data=b'{}', method='POST')
                with urlopen(req, timeout=1.2) as resp:
                    self.json(json.loads(resp.read()))
                    return
            except Exception:
                self.json({'ok': True, 'local_only': True})
                return

        if p.path == '/api/uav/capture':
            try:
                uav_url = self._uav_target(q)
                req = Request(uav_url + '/api/uav/capture', data=b'{}', method='POST')
                with urlopen(req, timeout=2.5) as resp:
                    data = json.loads(resp.read(1_000_000))
                self.json(data, 201)
            except Exception as e:
                self.json({'error': str(e)}, 503)
            return

        if p.path in ('/api/uav/telemetry', '/api/ugv/telemetry'):
            if not 0 < length < 12_000_000:
                self.json({'error': 'Invalid telemetry payload size'}, 413)
                return
            try:
                body = json.loads(self.rfile.read(length))
                vehicle_id = str(body.get('vehicle_id') or ('UGV-01' if p.path == '/api/ugv/telemetry' else body.get('uav_id') or 'UAV-01'))
                is_ugv = p.path == '/api/ugv/telemetry' or vehicle_id.upper().startswith('UGV')
                target_state = UGV_PUSH_STATE if is_ugv else UAV_PUSH_STATE
                with UAV_PUSH_LOCK:
                    target_state['connected'] = True
                    target_state['timestamp'] = time.time()
                    target_state['monotonic'] = time.monotonic()
                    if isinstance(body.get('pose'), dict):
                        pose = body['pose']
                        target_state['pose'] = pose
                        if pose.get('valid') and 'trajectory' not in body:
                            traj = target_state['trajectory']
                            pt = [float(pose['x']), float(pose['y']), float(pose.get('z', 0.35 if is_ugv else 1.1)), time.time()]
                            traj.append(pt)
                            del traj[:-2000]
                    if isinstance(body.get('trajectory'), list):
                        target_state['trajectory'] = body['trajectory'][-2000:]
                    if isinstance(body.get('segmentation'), dict):
                        target_state['segmentation'] = body['segmentation']
                    if isinstance(body.get('captures'), list):
                        target_state['captures'] = body['captures'][-40:]
                    if isinstance(body.get('image_base64'), str):
                        jpg = base64.b64decode(body['image_base64'], validate=True)
                        if jpg.startswith(b'\xff\xd8\xff'):
                            target_state['latest_jpeg'] = jpg
                try:
                    fwd = {k: body[k] for k in ('connected', 'pose', 'segmentation', 'simulated', 'hover_confirmed', 'target_node_id') if k in body}
                    fwd['vehicle_id'] = vehicle_id
                    self._inspection_proxy(fwd, telemetry=True)
                except Exception:
                    pass  # Node leases expire independently if the dashboard is unavailable.
                self.json({'ok': True, 'vehicle_id': vehicle_id}, 200)
            except Exception as e:
                self.json({'error': str(e)}, 400)
            return

        if p.path == '/api/recording':
            if not 0 < length < 300_000_000:
                self.json({'error': 'Invalid recording size'}, 413)
                return
            name = parse_qs(p.query).get('name', ['cave-inspection-demo.webm'])[0]
            if (
                name not in {f'cave-inspection-demo{suffix}.{ext}' for suffix in ('', '-west', '-opposite', '-inside') for ext in ('webm', 'mp4')}
                and not re.fullmatch(r'cave-inspection-demo-dataset0-m[0-9]{1,3}\.(?:webm|mp4)', name)
            ):
                self.json({'error': 'Invalid recording filename'}, 400)
                return
            folder = ROOT / 'recordings'
            folder.mkdir(exist_ok=True)
            file = folder / name
            with file.open('wb') as stream:
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ConnectionError('Recording upload interrupted')
                    stream.write(chunk)
                    remaining -= len(chunk)
            self.json({'ok': True, 'name': name, 'bytes': length})
            return

        if p.path == '/api/evidence':
            if not 0 < length < 12_000_000:
                self.json({'error': 'Invalid evidence size'}, 413)
                return
            try:
                event = json.loads(self.rfile.read(length))
                node = int(event['nodeId'])
                if not 1 <= node <= 15:
                    raise ValueError('nodeId must be 1..15')
                identifier = uuid.uuid4().hex
                if 'image_base64' in event:
                    mime = event.get('mime', 'image/jpeg')
                    if mime not in ('image/jpeg', 'image/png'):
                        raise ValueError('JPEG or PNG required')
                    data = base64.b64decode(event['image_base64'], validate=True)
                    if not (data.startswith(b'\xff\xd8\xff') or data.startswith(b'\x89PNG\r\n\x1a\n')):
                        raise ValueError('Invalid image signature')
                    ext = '.jpg' if mime == 'image/jpeg' else '.png'
                    folder = ROOT / 'runtime/evidence'
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / (identifier + ext)).write_bytes(data)
                    url = '/evidence-files/' + identifier + ext
                else:
                    url = str(event['url'])
                    if not url.startswith(('assets/', '/evidence-files/', '/api/uav/captures/')):
                        raise ValueError('Use image_base64 or a local image URL')
                result = {
                    'id': identifier,
                    'nodeId': node,
                    'url': url,
                    'caption': str(event.get('caption', ''))[:300],
                    'confidence': event.get('confidence'),
                    'simulated': bool(event.get('simulated', False)),
                    'timestamp': time.time(),
                }
                result['defect'] = str(event.get('defect', ''))[:80]
                result['defect_en'] = str(event.get('defect_en', ''))[:80]
                pos = event.get('position')
                if isinstance(pos, dict) and all(isinstance(pos.get(k), (int, float)) for k in ('x', 'y', 'z')):
                    result['position'] = {'x': float(pos['x']), 'y': float(pos['y']), 'z': float(pos['z'])}
                annotation = event.get('annotation')
                if annotation is not None:
                    if not isinstance(annotation, dict):
                        raise ValueError('Invalid annotation')
                    box = annotation.get('box')
                    polygon = annotation.get('polygon')
                    if box is not None and (
                        not isinstance(box, list)
                        or len(box) != 4
                        or not all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in box)
                        or box[0] + box[2] > 1
                        or box[1] + box[3] > 1
                    ):
                        raise ValueError('Box coordinates must be normalized inside the image')
                    if polygon is not None and (
                        not isinstance(polygon, list)
                        or not 3 <= len(polygon) <= 32
                        or not all(
                            isinstance(pt, list)
                            and len(pt) == 2
                            and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in pt)
                            for pt in polygon
                        )
                    ):
                        raise ValueError('Polygon coordinates must be normalized inside the image')
                    result['annotation'] = {'box': box, 'polygon': polygon}
                with LOCK:
                    EVENTS.append(result)
                    del EVENTS[:-100]
                self.json(result, 201)
            except Exception as e:
                self.json({'error': str(e)}, 400)
            return

        self.send_error(404)


def main():
    mimetypes.add_type('text/javascript', '.js')
    p = argparse.ArgumentParser()
    p.add_argument('--bind', default='127.0.0.1')
    p.add_argument('--port', type=int, default=8790)
    p.add_argument('--gateway', default='http://127.0.0.1:8765')
    p.add_argument('--uav', default='http://100.118.209.118:8090')
    p.add_argument('--uav-cmd', default='http://100.118.209.118:8095')
    p.add_argument('--ugv-cmd', default='')
    p.add_argument('--trigger-nodes', type=int, default=3)
    p.add_argument('--open-browser', action='store_true')
    p.add_argument('--path', default='')
    a = p.parse_args()
    url = f'http://127.0.0.1:{a.port}{a.path}'
    if not (ROOT / 'dist/index.html').is_file():
        print('ERROR: dist/index.html is missing. Keep start.cmd, server.py and dist together.', flush=True)
        return 1
    try:
        server = ThreadingHTTPServer((a.bind, a.port), Handler)
    except OSError as error:
        print(f'ERROR: Cannot listen on {a.bind}:{a.port}: {error}', flush=True)
        print('If another CAVE window is already running, use its page. Otherwise try: python server.py --port 8791 --open-browser', flush=True)
        return 1
    server.gateway = a.gateway
    server.uav = a.uav
    server.uav_cmd = a.uav_cmd
    server.ugv_cmd = a.ugv_cmd
    server.joint = JointDispatchCoordinator(
        gateway_url=a.gateway,
        uav_cmd_url=a.uav_cmd,
        ugv_cmd_url=a.ugv_cmd,
        trigger_min_nodes=a.trigger_nodes,
        validate_url=_validate_private_http,
    )
    print(f'CAVE observatory READY: {url} (gateway={a.gateway}, uav={a.uav}, uav_cmd={a.uav_cmd}, ugv_cmd={a.ugv_cmd or "unset"})', flush=True)
    print('Keep this window open while using the interface. Press Ctrl+C to stop.', flush=True)
    if a.open_browser:
        def open_page():
            try:
                webbrowser.open(url, new=2)
            except Exception as error:
                print(f'Browser could not open automatically: {error}. Open {url} manually.', flush=True)
        threading.Thread(target=open_page, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
