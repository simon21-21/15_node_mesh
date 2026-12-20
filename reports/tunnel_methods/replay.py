"""Replay archived masks without opening a gateway or sending commands."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from tools.visual_inspection import VisualSamplingPolicy
from tools.sensor_fusion import fuse_modalities

policy = VisualSamplingPolicy()
rows = []
for mission in ("flight_20261211_151120", "flight_20261211_165453"):
    src = ROOT / "uav_missions" / mission / "mission_summary.json"
    for result in json.loads(src.read_text(encoding="utf8"))["results"]:
        cap = result["result"]["capture"]
        assert cap["simulated"] is False
        inputs = dict(node_id=cap["nodeId"], confidence_source="area_proxy",
                      confidence=cap["confidence"], prior_risk=0.50,
                      crack_ratio=cap["crack_ratio"], peeling_ratio=cap["peeling_ratio"])
        rows.append(dict(mission=mission, frame=cap["frame"], **inputs) |
                    policy.evaluate(defect_detected=True, **inputs))
def dump(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n", encoding="utf8")

dump(ROOT / "cave_monitor/dist/assets/policy-replay.json", rows)
grid = []
for i in range(2, 51):
    d = policy.evaluate(node_id=14, confidence=0.97, confidence_source="area_proxy",
                        defect_detected=True, crack_ratio=i/1000, peeling_ratio=0)
    grid.append(dict(area=i/10, **d))
fusion = [dict(vibration=i/100, **fuse_modalities({"inclination":.8,"vibration":i/100})) for i in range(101)]
dump(HERE / "source.json", dict(archive=rows, grid=grid, fusion=fusion))
for r in rows:
    print(r["node_id"], r["visual_severity"], r["risk_bounds"],r["demand_percent"],r["poll_bounds_ms"],r["hold_seconds"])

