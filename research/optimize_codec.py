"""Lossless adaptive bitwise temporal grains with complete decoding metadata."""
from __future__ import annotations

import json
import struct
import time
import zlib
import numpy as np

from .common import ART, write_json, read_json
from .dataset import Windows
from .optimize import DEST, acceptance


def encode(arrays):
    entries = []; chunks = []
    for key, value in arrays.items():
        a = np.asarray(value)
        options = []
        for order in ['C', 'F']:
            b = np.frombuffer(a.tobytes(order=order), np.uint8).reshape(-1,a.dtype.itemsize).copy()
            for delta in [False, True]:
                v = b.copy()
                if delta and len(v)>1:
                    v[1:] = np.bitwise_xor(b[1:], b[:-1])
                for shuffle in [False, True]:
                    raw = v.T.tobytes() if shuffle else v.tobytes()
                    payload = zlib.compress(raw, level=6)
                    options.append((len(payload), order, delta, shuffle, payload))
        size, order, delta, shuffle, payload = min(options,key=lambda r:r[0])
        entries.append(dict(key=key,shape=a.shape,dtype=a.dtype.str,order=order,
                            xor=delta,shuffle=shuffle,bytes=size))
        chunks.append(payload)
    header = json.dumps(entries,separators=(',',':')).encode()
    return b'TSG1'+struct.pack('<I',len(header))+header+b''.join(chunks)


def decode(payload):
    if payload[:4]!=b'TSG1':
        raise ValueError('Invalid temporal grain header')
    size, = struct.unpack('<I',payload[4:8]); entries=json.loads(payload[8:8+size])
    cursor=8+size; arrays={}
    for e in entries:
        raw=zlib.decompress(payload[cursor:cursor+e['bytes']]); cursor+=e['bytes']
        dtype=np.dtype(e['dtype']); width=dtype.itemsize
        v=np.frombuffer(raw,np.uint8)
        v=v.reshape(width,-1).T.copy() if e['shuffle'] else v.reshape(-1,width).copy()
        if e['xor']:
            v=np.bitwise_xor.accumulate(v,axis=0)
        arrays[e['key']]=np.frombuffer(v.tobytes(),dtype).reshape(e['shape'],order=e['order']).copy()
    if cursor!=len(payload):
        raise ValueError('Trailing temporal grain bytes')
    return arrays


def run():
    ds=Windows(3); a=ds.a; rows=[]; details=[]
    baseline=read_json(DEST/'baseline/processing/codec.json')['results']
    for sid in np.unique(a['session']):
        ix=np.flatnonzero((a['session']==sid)&(a['partition']==3))
        if not len(ix): continue
        x,m=ds.x[ix],ds.m[ix]
        # Channel-major sparse values retain every observed float32 bit exactly.
        transposed_mask=m.transpose(1,2,0)
        arrays=dict(shape=np.array(x.shape,np.int64),
            mask_bits=np.packbits(transposed_mask.reshape(-1),bitorder='little'),
            observed_values=x.transpose(1,2,0)[transposed_mask],
            time=a['time'][ix],center=ds.center,scale=ds.scale,
            line=a['line'][ix],epoch=a['epoch'][ix])
        start=time.perf_counter(); payload=encode(arrays); encoding_ms=1000*(time.perf_counter()-start)
        start=time.perf_counter(); restored=decode(payload); decoding_ms=1000*(time.perf_counter()-start)
        shape=tuple(restored['shape']); mt=np.unpackbits(restored['mask_bits'],bitorder='little')[:np.prod(shape)]
        mt=mt.reshape(shape[1],shape[2],shape[0]).astype(bool)
        xt=np.zeros_like(x.transpose(1,2,0)); xt[mt]=restored['observed_values']
        decoded=xt.transpose(2,0,1); rm=mt.transpose(2,0,1)
        assert np.array_equal(m,rm)
        assert np.array_equal(decoded[m].view(np.uint32),x[m].view(np.uint32))
        for key in ['time','center','scale','line','epoch']:
            assert np.array_equal(restored[key],arrays[key])
        out=DEST/f'session_{sid}.tsg'; out.write_bytes(payload)
        base=min(r['full_serialized_zlib_bytes'] for r in baseline if r['session_id']==sid)
        rows.append(acceptance(f'session_{sid}.bytes',base,len(payload)))
        details.append(dict(session_id=int(sid),baseline_bytes=base,bytes=len(payload),
            compression_ratio=base/len(payload),encoding_ms=encoding_ms,decoding_ms=decoding_ms,
            exact_observed_float_bits=True,exact_mask=True,exact_metadata=True,
            protected_event_error=0.,schema='TSG1 channel-major sparse bitwise temporal grains, zlib6'))
    write_json(DEST/'observation_codec.json',dict(acceptance=rows,results=details,
        model_cost_bytes=0,side_information_included=True,lossless=True,
        invariants='every observation and event preserved exactly; missing values remain missing'))
    return rows
