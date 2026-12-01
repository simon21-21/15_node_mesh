#!/usr/bin/env python3
"""Latest-frame camera segmentation with preview, MJPEG and model hot reload."""
import argparse
import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from infer import TensorRTRunner, preprocess
from model_manager import sha256

ROOT = Path(__file__).resolve().parent


class LatestCapture:
    """A single capture owner overwrites one frame slot instead of queuing frames."""
    def __init__(self, settings):
        self.condition = threading.Condition()
        self.stop = threading.Event()
        self.frame = None
        self.seq = 0
        self.error = None
        self.finished = False
        self.properties = {}
        self.thread = threading.Thread(target=self._read, args=(settings,), daemon=True)
        self.thread.start()

    def _read(self, settings):
        cap = None
        try:
            source = settings['source']
            source = int(source) if str(source).isdigit() else str(source)
            backend = settings['backend']
            if backend == 'auto':
                backend = 'v4l2' if isinstance(source, int) or str(source).startswith('/dev/') else 'any'
            if backend == 'gstreamer' and 'GStreamer:                   YES' not in cv2.getBuildInformation():
                raise RuntimeError('This OpenCV build has no GStreamer support; USB cameras can use v4l2')
            cap = cv2.VideoCapture(source, {'any': cv2.CAP_ANY, 'v4l2': cv2.CAP_V4L2,
                                          'gstreamer': cv2.CAP_GSTREAMER}[backend])
            if not cap.isOpened():
                raise RuntimeError('Cannot open camera {}; check device path and other camera programs'.format(source))
            if backend == 'v4l2':
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*settings['fourcc']))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings['width'])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings['height'])
                cap.set(cv2.CAP_PROP_FPS, settings['fps'])
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.properties = dict(source=str(source), backend=cap.getBackendName(),
                                   width=cap.get(cv2.CAP_PROP_FRAME_WIDTH),
                                   height=cap.get(cv2.CAP_PROP_FRAME_HEIGHT),
                                   fps=cap.get(cv2.CAP_PROP_FPS))
            print('Camera:', json.dumps(self.properties), flush=True)
            while not self.stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    if backend == 'v4l2' or backend == 'gstreamer':
                        raise RuntimeError('Camera stopped delivering frames')
                    break
                with self.condition:
                    self.frame = (frame, time.perf_counter())
                    self.seq += 1
                    self.condition.notify_all()
        except Exception as e:
            self.error = str(e)
        finally:
            if cap is not None:
                cap.release()
            with self.condition:
                self.finished = True
                self.condition.notify_all()

    def get(self, after, timeout=12):
        with self.condition:
            ready = self.condition.wait_for(lambda: self.seq > after or self.finished, timeout)
            if self.seq > after:
                return self.seq, self.frame[0], self.frame[1]
            if self.error:
                raise RuntimeError(self.error)
            if not ready:
                raise RuntimeError('Timed out waiting for camera frame')
            return None

    def close(self):
        self.stop.set()
        self.thread.join(timeout=12)


class PreviewServer:
    def __init__(self, bind, port):
        self.condition = threading.Condition()
        self.jpeg = None
        self.status = {}
        self.seq = 0
        self.stopped = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split('?', 1)[0]
                if path == '/':
                    body = b'<!doctype html><meta name="viewport" content="width=device-width"><title>NX Camera Segmentation</title><body style="background:#111;color:#eee;font-family:sans-serif"><h2>NX Camera Segmentation</h2><img src="/stream.mjpg" style="max-width:100%"><p>Latest processed frame. Stop with Ctrl+C on the NX.</p>'
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == '/status.json':
                    with owner.condition:
                        payload = dict(owner.status)
                        payload.setdefault('online', owner.jpeg is not None)
                        payload['seq'] = owner.seq
                    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == '/latest.jpg':
                    with owner.condition:
                        jpeg = owner.jpeg
                    if jpeg is None:
                        self.send_error(503, 'No frame yet')
                        return
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.send_header('Content-Length', str(len(jpeg)))
                    self.end_headers()
                    self.wfile.write(jpeg)
                elif path == '/stream.mjpg':
                    self.send_response(200)
                    self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    seq = -1
                    try:
                        while not owner.stopped:
                            with owner.condition:
                                owner.condition.wait_for(lambda: owner.seq != seq or owner.stopped, 2)
                                if owner.stopped:
                                    return
                                if owner.jpeg is None or seq == owner.seq:
                                    continue
                                jpeg, seq = owner.jpeg, owner.seq
                            self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(jpeg)).encode() + b'\r\n\r\n' + jpeg + b'\r\n')
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                else:
                    self.send_error(404)

        self.server = ThreadingHTTPServer((bind, port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        print('HTTP preview: http://{}:{}/'.format(bind, self.server.server_port), flush=True)

    def publish(self, frame, status=None):
        ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            raise RuntimeError('JPEG encoding failed')
        with self.condition:
            self.jpeg = encoded.tobytes()
            if status is not None:
                self.status = status
            self.seq += 1
            self.condition.notify_all()

    def close(self):
        self.stopped = True
        with self.condition:
            self.condition.notify_all()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class LiveModel:
    def __init__(self, config, engine=None, metadata=None):
        self.config = Path(config).resolve()
        self.explicit = (engine, metadata) if engine else None
        self.signature = None
        self.model = None
        self.events = []
        self.reload(force=True)

    def reload(self, force=False):
        signature = self.config.stat().st_mtime_ns if self.config.exists() else None
        if self.model and (self.explicit or (not force and signature == self.signature)):
            return
        try:
            if self.explicit:
                engine, metadata = [Path(x).resolve() for x in self.explicit]
                data = dict(name=engine.stem)
            elif signature is not None:
                data = json.loads(self.config.read_text())
                engine, metadata = [(self.config.parent / data[k]).resolve() for k in ('engine', 'metadata')]
                report_file = (self.config.parent / data['validation']).resolve()
                report = json.loads(report_file.read_text())
                if not report.get('passed') or report.get('engine_sha256') != sha256(engine) or report.get('metadata_sha256') != sha256(metadata):
                    raise RuntimeError('Active model does not match its successful validation report')
            else:
                engine, metadata = ROOT / 'model_fp32.engine', ROOT / 'metadata.json'
                data = dict(name='baseline_fp32')
            meta = json.loads(metadata.read_text())
            runner = TensorRTRunner(engine)
            inp, output = runner.tensors[runner.inputs[0]], runner.tensors[runner.outputs[0]]
            if list(inp.shape) != meta['input_shape'] or list(output.shape) != meta['output_shape']:
                raise ValueError('Engine binding shapes differ from metadata')
            if inp.dtype != torch.float32 or len(meta['classes']) != output.shape[1] or len(meta['display_palette']) != output.shape[1]:
                raise ValueError('Input dtype/classes/palette differ from engine')
            warm = preprocess(np.full((512, 512, 3), 127, np.uint8), meta)
            for _ in range(3):
                y = runner(warm)
            if not torch.isfinite(y).all().item():
                raise RuntimeError('Warmup produced non-finite logits')
            self.model = (runner, meta, data['name'])
            event = dict(name=data['name'], engine=str(engine), at=time.time())
            self.events.append(event)
            print('MODEL_LOADED', json.dumps(event), flush=True)
        except Exception as e:
            if self.model is None:
                raise
            print('MODEL_RELOAD_FAILED; keeping {}: {}'.format(self.model[2], e), flush=True)
        self.signature = signature


def render(runner, meta, frame, display_width, alpha):
    x = preprocess(frame, meta)
    t = time.perf_counter()
    y = runner(x)
    infer_ms = (time.perf_counter() - t) * 1000
    if not torch.isfinite(y).all().item():
        raise RuntimeError('Non-finite output logits')
    scale = min(1., display_width / frame.shape[1])
    w, h = int(frame.shape[1] * scale), int(frame.shape[0] * scale)
    preview = cv2.resize(frame, (w, h)) if scale < 1 else frame.copy()
    # Interpolate logits directly to preview size to keep postprocessing inexpensive.
    logits = F.interpolate(y.float(), size=(h, w), mode='bilinear',
                           align_corners=meta['align_corners'])[0]
    probs = torch.softmax(logits, dim=0)
    conf_map, pred_map = probs.max(dim=0)
    mask = pred_map.byte().cpu().numpy()
    crack_mask = (mask == 1)
    peeling_mask = (mask == 2)
    defect_mask = crack_mask | peeling_mask
    total_px = float(mask.size) if mask.size else 1.0
    crack_ratio = float(crack_mask.sum()) / total_px
    peeling_ratio = float(peeling_mask.sum()) / total_px
    defect_ratio = crack_ratio + peeling_ratio
    defect_detected = (crack_ratio >= 0.002) or (peeling_ratio >= 0.002)
    bbox = None
    defect_conf = None
    if defect_detected:
        conf_np = conf_map.cpu().numpy()
        defect_conf = float(conf_np[defect_mask].mean())
        ys, xs = np.where(defect_mask)
        if ys.size > 0:
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            bbox = [
                round(x0 / float(w), 4),
                round(y0 / float(h), 4),
                round(max(1, x1 - x0 + 1) / float(w), 4),
                round(max(1, y1 - y0 + 1) / float(h), 4),
            ]
    if crack_ratio >= 0.002 and peeling_ratio >= 0.002:
        defect_en, defect_cn = 'Crack + Peeling', '裂缝 + 剥落'
    elif crack_ratio >= 0.002:
        defect_en, defect_cn = 'Crack', '裂缝'
    elif peeling_ratio >= 0.002:
        defect_en, defect_cn = 'Peeling', '剥落'
    else:
        defect_en, defect_cn = 'Normal', '正常表面'
    metrics = dict(
        width=w, height=h,
        crack_ratio=round(crack_ratio, 5),
        peeling_ratio=round(peeling_ratio, 5),
        defect_ratio=round(defect_ratio, 5),
        defect_detected=defect_detected,
        defect_en=defect_en,
        defect_cn=defect_cn,
        confidence=round(defect_conf, 4) if defect_conf is not None else None,
        bbox=bbox,
    )
    palette = np.asarray(meta['display_palette'], np.uint8)[:, ::-1]
    overlay = cv2.addWeighted(preview, 1 - alpha, palette[mask], alpha, 0)
    return mask, overlay, infer_ms, metrics


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--camera-config', default=str(ROOT / 'camera_config.json'))
    p.add_argument('--model-config', default=str(ROOT / 'active_model.json'))
    p.add_argument('--engine', help='Explicit engine disables config hot reload')
    p.add_argument('--metadata')
    p.add_argument('--source', help='USB index/device path, video path, or GStreamer pipeline')
    p.add_argument('--backend', choices=['auto', 'v4l2', 'any', 'gstreamer'])
    for name in ['width', 'height', 'fps', 'display-width']:
        p.add_argument('--' + name, type=int)
    p.add_argument('--alpha', type=float)
    p.add_argument('--fourcc')
    p.add_argument('--no-display', action='store_true')
    p.add_argument('--http-port', type=int, default=0)
    p.add_argument('--bind', default='127.0.0.1')
    p.add_argument('--save-video', action='store_true')
    p.add_argument('--record-fps', type=float, default=10)
    p.add_argument('--snapshot-last', action='store_true')
    p.add_argument('--output', default='live_results/' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    p.add_argument('--max-frames', type=int, default=0)
    p.add_argument('--duration', type=float, default=0)
    args = p.parse_args()
    if bool(args.engine) != bool(args.metadata):
        p.error('--engine and --metadata must be supplied together')
    settings = json.loads(Path(args.camera_config).read_text())
    for key in ['source', 'backend', 'width', 'height', 'fps', 'display_width', 'alpha', 'fourcc']:
        value = getattr(args, key)
        if value is not None:
            settings[key] = value
    if any(settings[k] <= 0 for k in ('width', 'height', 'fps', 'display_width')) or not 0 <= settings['alpha'] <= 1 or len(settings['fourcc']) != 4 or args.record_fps <= 0 or args.duration < 0 or args.max_frames < 0:
        p.error('Invalid capture, output or duration parameters')
    if not args.no_display and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        p.error('No desktop display. Use --no-display --http-port 8080 --bind 0.0.0.0 for browser preview')
    if not args.no_display and os.environ.get('DISPLAY') and shutil.which('xdpyinfo'):
        try:
            check = subprocess.run(['xdpyinfo'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=3)
        except subprocess.TimeoutExpired:
            p.error('Desktop display did not respond; use --no-display for browser preview')
        if check.returncode:
            p.error('Cannot access desktop display. Run inside the NX desktop terminal, or use --no-display --http-port 8080 --bind 0.0.0.0')
    torch.set_num_threads(2)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    live = LiveModel(args.model_config, args.engine, args.metadata)
    capture = None
    server = None
    writer = None
    last = None
    stats = []
    count, seq = 0, 0
    started = time.perf_counter()
    last_status = started
    last_reload = started
    previous_output = started
    window = 'NX segmentation: Q quit / S snapshot / R reload'
    reason = 'completed'
    try:
        server = PreviewServer(args.bind, args.http_port) if args.http_port else None
        capture = LatestCapture(settings)
        if not args.no_display:
            cv2.namedWindow(window, cv2.WINDOW_NORMAL)
        while not args.max_frames or count < args.max_frames:
            loop_start = time.perf_counter()
            if args.duration and loop_start - started >= args.duration:
                break
            if loop_start - last_reload >= 1:
                live.reload()
                last_reload = loop_start
            item = capture.get(seq)
            if item is None:
                break
            frame_seq, frame, captured_at = item
            dropped = max(0, frame_seq - seq - 1)
            seq = frame_seq
            runner, meta, name = live.model
            mask, overlay, infer_ms, metrics = render(runner, meta, frame, settings['display_width'], settings['alpha'])
            count += 1
            now = time.perf_counter()
            age_ms = (now - captured_at) * 1000
            process_ms = (now - loop_start) * 1000
            fps = 1 / max(now - previous_output, .000001)
            previous_output = now
            cv2.rectangle(overlay, (0, 0), (overlay.shape[1], min(64, overlay.shape[0])), (24, 24, 24), -1)
            cv2.putText(overlay, '{} | {:.1f} FPS | infer {:.0f}ms | age {:.0f}ms'.format(name, fps, infer_ms, age_ms),
                        (8, 22), cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(overlay, ' / '.join('{}:{}'.format(i, n) for i, n in enumerate(meta['classes'])),
                        (8, 46), cv2.FONT_HERSHEY_SIMPLEX, .38, (230, 230, 230), 1, cv2.LINE_AA)
            last = (mask, overlay, name)
            if server:
                seg_status = dict(
                    online=True,
                    frame=count,
                    timestamp=time.time(),
                    model=name,
                    fps=round(fps, 2),
                    inference_ms=round(infer_ms, 2),
                    frame_age_ms=round(age_ms, 1),
                    classes=meta['classes'],
                )
                seg_status.update(metrics)
                server.publish(overlay, seg_status)
            if args.save_video:
                if writer is None:
                    writer = cv2.VideoWriter(str(out / 'overlay.mp4'), cv2.VideoWriter_fourcc(*'mp4v'),
                                             args.record_fps, (overlay.shape[1], overlay.shape[0]))
                    if not writer.isOpened():
                        raise RuntimeError('Cannot create recording')
                writer.write(overlay)
            key = -1
            if not args.no_display:
                cv2.imshow(window, overlay)
                key = cv2.waitKey(1) & 0xff
                if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                    break
            if key in (27, ord('q'), ord('Q')):
                break
            if key in (ord('r'), ord('R')):
                live.reload(force=True)
            if key in (ord('s'), ord('S')):
                cv2.imwrite(str(out / '{}_mask.png'.format(count)), mask)
                cv2.imwrite(str(out / '{}_overlay.jpg'.format(count)), overlay)
            record = dict(frame=count, capture_sequence=seq, skipped_frames=dropped, model=name,
                          inference_ms=infer_ms, frame_age_ms=age_ms,
                          process_ms=(time.perf_counter() - loop_start) * 1000)
            stats.append(record)
            if len(stats) > 1000:
                stats.pop(0)
            if time.perf_counter() - last_status >= 2:
                print(json.dumps(record), flush=True)
                last_status = time.perf_counter()
    except KeyboardInterrupt:
        reason = 'interrupted'
    except Exception as e:
        reason = str(e)
        raise
    finally:
        if capture:
            capture.close()
        if server:
            server.close()
        if writer:
            writer.release()
        if not args.no_display:
            cv2.destroyAllWindows()
        if last and args.snapshot_last:
            cv2.imwrite(str(out / 'last_mask.png'), last[0])
            cv2.imwrite(str(out / 'last_overlay.jpg'), last[1])
        report = dict(frames=count, reason=reason, settings=settings,
                      camera=capture.properties if capture else {}, model_events=live.events,
                      mean_inference_ms=float(np.mean([s['inference_ms'] for s in stats])) if stats else None,
                      mean_process_ms=float(np.mean([s['process_ms'] for s in stats])) if stats else None,
                      statistics_window=len(stats), recent_frames=stats,
                      recording_fps=args.record_fps if args.save_video else None,
                      mask_note='Preview-resolution raw class IDs; logits resized before argmax')
        (out / 'session.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print('SESSION_SAVED', str(out / 'session.json'), flush=True)
    if not count:
        raise RuntimeError('No frames processed')


if __name__ == '__main__':
    main()
