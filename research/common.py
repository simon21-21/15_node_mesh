from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
ART = ROOT / 'artifacts'
FIELDS = ([f'{p}_{a}_{u}' for p, u in [('acc', 'g'), ('vel', 'mm_s'),
          ('disp', 'um'), ('freq', 'hz')] for a in 'xyz']
          + ['sensor_temp_c', 'distance_mm', 'roll_deg', 'pitch_deg', 'yaw_deg',
             'ambient_temp_c', 'relative_humidity_pct', 'leak_raw'])
BITS = np.array([1] * 13 + [2] + [4] * 3 + [8, 16, 32])
MODALITIES = {'vibration': list(range(13)), 'distance': [13], 'inclination': [14, 15, 16],
              'environment': [17, 18], 'water': [19]}
TARGETS = {'vibration': list(range(12)), 'distance': [13], 'inclination': [14, 15, 16]}
EXPECTED = {1: 3, 2: 5, 4: 57, 5: 25, 6: 35}
KINDS = {**{n: 1 for n in range(1, 4)}, **{n: 2 for n in range(4, 7)},
         **{n: 4 for n in range(7, 10)}, **{n: 5 for n in range(10, 13)},
         **{n: 6 for n in range(13, 16)}}
FLOOR = np.array([.002] * 3 + [.02] * 3 + [1.] * 3 + [.1] * 3
                 + [.1, 1., .02, .02, .02, .1, .5, 1.], dtype=np.float32)
LO = np.array([-16.] * 3 + [0.] * 9 + [-60., .001, -180., -180., -180., -60., 0., 0.])
HI = np.array([16.] * 3 + [655.35] * 3 + [65535.] * 3 + [6553.5] * 3
              + [150., 99999., 180., 180., 180., 100., 100., 1.])
CAPABILITY = np.stack([(BITS & EXPECTED[KINDS[n]]) > 0 for n in range(1, 16)])


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False,
                               default=lambda x: x.item() if hasattr(x, 'item') else str(x)),
                    encoding='utf-8')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_protected():
    baseline = read_json(ART / 'protected_files.json')
    changed = [p for p, h in baseline.items()
               if not (ROOT.parent / p).exists() or sha256(ROOT.parent / p) != h]
    snapshot_changed = []
    for item in read_json(ART / 'snapshot_manifest.json')['files']:
        if sha256(ART / 'snapshot' / item['name']) != item['sha256']:
            snapshot_changed.append(item['name'])
    result = {'checked': len(baseline), 'unchanged': not changed, 'changed': changed,
              'snapshot_hashes_unchanged': not snapshot_changed, 'snapshot_changed': snapshot_changed}
    write_json(ART / 'integrity.json', result)
    if changed or snapshot_changed:
        raise RuntimeError(f'Protected files changed: {changed}; snapshots changed: {snapshot_changed}')
    return result


def robust_scale(values, masks):
    """Fit on train observations only; measurement floors protect constant channels."""
    center = np.zeros(values.shape[1:], dtype=np.float32)
    scale = np.broadcast_to(FLOOR, center.shape).copy()
    for n in range(values.shape[1]):
        for c in range(values.shape[2]):
            v = values[:, n, c][masks[:, n, c]]
            if len(v):
                center[n, c] = np.median(v)
                scale[n, c] = max(float(np.percentile(v, 75) - np.percentile(v, 25)), FLOOR[c])
    return center, scale
