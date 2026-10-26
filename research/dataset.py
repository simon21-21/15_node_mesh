from __future__ import annotations

import csv
import datetime as dt
import io
from collections import Counter
from pathlib import Path

import numpy as np

from .common import (ART, ROOT, FIELDS, BITS, KINDS, EXPECTED, LO, HI,
                     read_json, write_json, sha256, robust_scale)


def semantic_check(row):
    """Return per-channel validity. A corrupt channel never invalidates other modalities."""
    reasons = []
    try:
        node, kind, bits = int(row['node_id']), int(row['node_kind']), int(row['valid_mask'])
        if node not in KINDS or kind != KINDS[node]:
            return None, None, ['node_identity']
        if bits < 0 or bits & ~EXPECTED[kind]:
            return None, None, ['unexpected_valid_bits']
    except (ValueError, TypeError, KeyError):
        return None, None, ['identity_parse']
    v, mask = np.zeros(20, np.float32), np.zeros(20, bool)
    for c, field in enumerate(FIELDS):
        if not bits & int(BITS[c]):
            continue
        try:
            value = float(row.get(field, ''))
        except (ValueError, TypeError):
            reasons.append(f'{field}:missing'); continue
        if not np.isfinite(value) or not LO[c] <= value <= HI[c] or (c == 19 and value not in (0, 1)):
            reasons.append(f'{field}:range'); continue
        v[c], mask[c] = value, True
    # A modality is a sensor register block. Incomplete blocks are not mixed into
    # apparently valid vectors; independently valid other sensors remain usable.
    for channels in [list(range(13)), [14, 15, 16], [17, 18]]:
        if any((bits & int(BITS[c])) and not mask[c] for c in channels):
            mask[channels] = False
            reasons.append('incomplete_sensor_block:' + FIELDS[channels[0]])
    return v, mask, reasons


def audit(snapshot=None):
    snapshot = Path(snapshot or ART / 'snapshot')
    mapping = read_json(ROOT / 'configs' / 'sessions.json') if (ROOT / 'configs' / 'sessions.json').exists() else {}
    summary = []
    for p in sorted(snapshot.glob('sensor_mesh_*.csv')):
        if '_labeled' in p.stem:
            continue
        meta = p.with_name(p.stem + '_session.json')
        metadata = read_json(meta) if meta.exists() else {}
        cfg = mapping.get(p.stem, {})
        protocol = cfg.get('protocol_version', metadata.get('protocol_version'))
        unit = cfg.get('units', 'v4_physical' if protocol == 4 else 'unverified')
        counts = Counter(); reasons = Counter(); nodes = Counter()
        first = last = None
        with p.open(encoding='utf-8-sig', newline='') as f:
            rd = csv.DictReader(f)
            columns = rd.fieldnames
            for r in rd:
                counts['rows'] += 1
                _, m, rs = semantic_check(r)
                reasons.update(rs)
                if m is not None and m.any():
                    counts['rows_with_valid_channels'] += 1
                nodes[r.get('node_id', '?')] += 1
                first = first or r.get('pc_time_iso'); last = r.get('pc_time_iso')
        summary.append(dict(session=p.stem, sha256=sha256(p), columns=len(columns),
                            protocol=protocol, units=unit, demo=metadata.get('demo', None),
                            domain=cfg.get('domain', 'unknown'), site_id=cfg.get('site_id', 'unknown'),
                            eligible=protocol == 4 and unit == 'v4_physical' and not metadata.get('demo', False),
                            counts=dict(counts), reasons=dict(reasons), nodes=dict(nodes),
                            start=first, end=last))
    write_json(ART / 'audit.json', summary)
    return summary


def source_identity(previous, uptime, sequence):
    """Distinguish wrap, reboot, and reordered messages without treating them as clocks."""
    if previous is None:
        return 0, 'start'
    epoch, old_up, old_seq = previous
    if old_up > 0xF0000000 and uptime < 0x10000000:
        return epoch + 1, 'uptime_wrap'
    if old_up - uptime > 5000 and sequence <= 4 and old_seq > 8:
        return epoch + 1, 'reboot'
    return epoch, 'out_of_order' if uptime < old_up else 'normal'


def load_session(info):
    p = ART / 'snapshot' / (info['session'] + '.csv')
    rows = []; quarantined = []; seen = set(); previous = {}; clock_times = {}; bases = {}; counts = Counter()
    with p.open(encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f), 2):
            v, mask, rs = semantic_check(row)
            counts['raw_rows'] += 1
            try:
                t = dt.datetime.fromisoformat(row['pc_time_iso']).timestamp()
                node = int(row['node_id']); up = int(row['sample_uptime_ms']); seq = int(row['sequence'])
                if up < 0 or up > 0xFFFFFFFF or seq < 0 or seq > 65535:
                    raise ValueError('counter range')
            except (KeyError, TypeError, ValueError):
                rs.append('timestamp_or_counter'); mask = None
            if mask is None:
                quarantined.append(dict(source=p.name, line=line, reasons=rs, row=row)); continue
            epoch, event = source_identity(previous.get(node), up, seq)
            if node in previous:
                old_up = previous[node][1]
                elapsed_ms = max(0., t - clock_times[node]) * 1000
                delta = (up - old_up) % (2 ** 32) if event == 'uptime_wrap' else up - old_up
                if (event != 'reboot' and delta > elapsed_ms * 1.2 + 10000) or (event == 'out_of_order' and delta < -10000):
                    quarantined.append(dict(source=p.name, line=line,
                        reasons=rs + ['implausible_source_clock_jump'], row=row))
                    counts['clock_quarantine'] += 1
                    continue  # Never let a corrupt timestamp poison subsequent epoch inference.
            if event != 'out_of_order':
                previous[node] = (epoch, up, seq)
                clock_times[node] = t
            counts[event] += 1
            key = node, epoch, up
            if key in seen:
                counts['duplicates'] += 1; continue
            seen.add(key)
            if rs:
                quarantined.append(dict(source=p.name, line=line, reasons=rs, row=row))
                counts['partial_quality'] += 1
            # Initial observation reference, fitted before any evaluated window.
            for c in [13, 14, 15, 16]:
                if mask[c]:
                    base = bases.setdefault((node, epoch, c), float(v[c]))
                    v[c] = ((v[c] - base + 180.) % 360. - 180.) if c in [14, 15, 16] else v[c] - base
            rows.append((t, node, epoch, up, seq, line, int(row.get('report_interval_ms', 1000)), v, mask))
    rows.sort(key=lambda r: r[0])
    return rows, quarantined, dict(counts), {str(k): v for k, v in bases.items()}


def split_labels(length, history, horizon, fractions=(.6, .75, .85)):
    """An entire input and future target must lie inside one partition."""
    boundaries = [0] + [int(length * x) for x in fractions] + [length]
    labels = np.full(length, -1, np.int8)
    for part, (a, b) in enumerate(zip(boundaries[:-1], boundaries[1:])):
        start, end = a + history, b - horizon
        if start < end:
            labels[start:end] = part
    return labels, boundaries


def build(history=32, horizon=3, stride=3):
    infos = audit(); output = ART / 'dataset'; output.mkdir(exist_ok=True)
    frames = []; masks = []; times = []; sample_lines = []; packet_count = []; ages = []; ids = []; epoch_arrays = []
    partitions = []; endpoints = []; card = []; quarantine = []
    offset = 0
    for info in infos:
        if not info['eligible']:
            continue
        rows, bad, counts, bases = load_session(info)
        if not rows:
            continue
        start = np.floor(rows[0][0]); length = int(rows[-1][0] - start) + 1
        x = np.zeros((length, 15, 20), np.float32); m = np.zeros_like(x, bool)
        line_refs = np.zeros((length, 15), np.int32); packets = np.zeros_like(line_refs)
        epoch_map = np.full_like(line_refs, -1)
        arrival = np.full_like(x, -1., dtype=np.float64)
        for t, n, epoch, up, seq, line, interval, v, valid in rows:
            i = int(t - start); n -= 1
            packets[i, n] += 1
            # All packets in a 1-second bucket arrive before its right boundary.
            x[i, n] = v; m[i, n] = valid; line_refs[i, n] = line; epoch_map[i, n] = epoch
            arrival[i, n, valid] = t
        labels, bounds = split_labels(length, history, horizon)
        end = np.arange(history, length - horizon, stride)
        end = end[(labels[end] >= 0) & m[end + horizon].any(axis=(1, 2))]
        # Do not let context cross a node reboot/wrap event.
        for n in range(15):
            present = np.flatnonzero(epoch_map[:, n] >= 0)
            changes = present[1:][epoch_map[present[1:], n] != epoch_map[present[:-1], n]]
            for change in changes:
                end = end[~((end >= change) & (end < change + history))]
        age = np.zeros_like(x)
        last = np.full((15, 20), -1e12)
        for i in range(length):
            last[m[i]] = arrival[i][m[i]]
            age[i] = np.minimum((start + i + 1) - last, 3600)
        sid = len(card)
        frames.append(x); masks.append(m); ages.append(age); sample_lines.append(line_refs)
        packet_count.append(packets); epoch_arrays.append(epoch_map)
        times.append(start + np.arange(length) + 1); ids.append(np.full(length, sid, np.int16))
        partitions.append(labels); endpoints.extend((end + offset).tolist())
        card.append(dict(**info, frame_start=offset, frame_end=offset + length,
                         partition_boundaries=[offset + b for b in bounds],
                         unique_counts=counts, references=bases, windows=len(end)))
        quarantine.extend(bad); offset += length
    if not frames:
        raise RuntimeError('No verified V4 data. Complete configs/sessions.json first.')
    x = np.concatenate(frames); m = np.concatenate(masks); labels = np.concatenate(partitions)
    train_rows = labels == 0
    center, scale = robust_scale(x[train_rows], m[train_rows])
    arr = dict(values=x, mask=m, age=np.concatenate(ages), time=np.concatenate(times),
               session=np.concatenate(ids), line=np.concatenate(sample_lines),
               packets=np.concatenate(packet_count), epoch=np.concatenate(epoch_arrays),
               partition=labels, endpoints=np.array(endpoints, np.int64), center=center, scale=scale)
    np.savez_compressed(output / 'observations.npz', **arr)
    with (output / 'quarantine.jsonl').open('w', encoding='utf-8') as f:
        import json
        for r in quarantine:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    write_json(output / 'manifest.json', dict(history=history, horizon=horizon, stride=stride,
               fields=FIELDS, partitions=['train', 'validation', 'calibration', 'test'], sessions=card,
               partition_counts={str(k): int(np.sum(labels[arr['endpoints']] == k)) for k in range(4)},
               protocol='purged_within_session_temporal_fallback',
               reference='initial valid observation per node/epoch; not independent structural truth',
               spatial_validation='pending installation map', real_event_validation='pending external annotations'))
    return read_json(output / 'manifest.json')


class Windows:
    def __init__(self, split, history=None, horizon=None, step=1):
        self.meta = read_json(ART / 'dataset' / 'manifest.json')
        with np.load(ART / 'dataset' / 'observations.npz') as arrays:
            self.a = {key: arrays[key] for key in arrays.files}
        self.history = history or self.meta['history']; self.horizon = horizon or self.meta['horizon']
        self.center, self.scale = self.a['center'], self.a['scale']
        self.x = (self.a['values'] - self.center) / self.scale
        self.m = self.a['mask']; self.x[~self.m] = 0
        self.x = self.x.astype(np.float32)
        self.age = self.a['age'].astype(np.float32)
        self.ends = self.a['endpoints'][self.a['partition'][self.a['endpoints']] == split][::step]

    def __len__(self):
        return len(self.ends)

    def __getitem__(self, index):
        t = self.ends[index]; sl = slice(t - self.history + 1, t + 1)
        return (self.x[sl].copy(), self.m[sl].astype(np.float32),
                np.minimum(self.age[sl], 60) / 60., self.x[t + self.horizon].copy(),
                self.m[t + self.horizon].astype(np.float32), np.int64(t))
