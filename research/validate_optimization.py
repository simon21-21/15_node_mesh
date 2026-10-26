"""Recheck invariants, decoded artifacts, and the isolated optimization suite."""
from __future__ import annotations

import io
import unittest
import joblib
import numpy as np
from threadpoolctl import threadpool_limits

from .common import ROOT,ART,read_json,write_json,sha256,verify_protected
from .optimize import DEST,summarize
from .optimize_codec import decode
from .optimize_active import predict
from .optimize_forecast import unpack
from .dataset import Windows


def run():
    stream=io.StringIO()
    suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    (DEST/'tests.log').write_text(stream.getvalue(),encoding='utf-8')
    assert result.wasSuccessful(),stream.getvalue()
    integrity=verify_protected()
    dataset=sha256(ART/'dataset/observations.npz')
    assert dataset==read_json(DEST/'contract.json')['dataset_sha256']
    for p in DEST.glob('*.tsg'):
        arrays=decode(p.read_bytes())
        assert arrays
    # Reproduce both versions of the saved forecast feature adapter. The old
    # active replay must remain runnable after adding new trend experts.
    d=Windows(3);x,m,y,ym=unpack(d)
    shapes={}
    with threadpool_limits(2):
        for name in ['forecast.joblib','forecast_first_iteration.joblib']:
            b=joblib.load(DEST/name);p=predict(x[:4],m[:4],b)
            assert p.shape==(4,15,20) and np.isfinite(p).all()
            shapes[name]=list(p.shape)
    report=summarize()
    implementation={str(p.relative_to(ROOT)):sha256(p) for p in ROOT.rglob('*.py')
                    if not any(part.endswith('venv') for part in p.parts) and 'artifacts' not in p.parts}
    write_json(DEST/'implementation_manifest.json',implementation)
    validation=dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
        passed=result.wasSuccessful(),integrity=integrity,dataset_sha256=dataset,
        predictor_adapter_shapes=shapes,baseline_intact=report['baseline_intact'],
        reached_overall_target=report['achieved'])
    write_json(DEST/'validation.json',validation)
    return validation


if __name__=='__main__':print(run(),flush=True)
