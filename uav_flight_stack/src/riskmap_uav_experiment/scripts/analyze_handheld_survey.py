#!/usr/bin/env python3
"""Analyze a pure-LiDAR (+ optional MAVROS + D435i) handheld survey rosbag.

Outputs:
  - survey_report.json / survey_report.txt
  - hover_frames/stop_XX_raw.jpg + stop_XX_seg.jpg (TPSegFormer TensorRT)
  - suggested_inspection_targets.yaml (ready to review & calibrate for real flight)
"""
import argparse
import json
import math
import pathlib
import re
import sys
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
import rosbag
import yaml


def quat_to_yaw(q) -> float:
    siny = 2.0 * (q.w * q.z + q.x * q.y)
    cosy = 1.0 - 2.0 * (q.y * q.y + q.z * q.z)
    return math.atan2(siny, cosy)


def wrap_angle(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def circular_mean(angles: List[float]) -> float:
    if not angles:
        return 0.0
    return math.atan2(sum(math.sin(a) for a in angles), sum(math.cos(a) for a in angles))


def compute_topic_stats(timestamps: List[float]) -> Dict[str, Any]:
    if len(timestamps) < 2:
        return {"count": len(timestamps), "hz": 0.0, "max_gap_s": None}
    dur = timestamps[-1] - timestamps[0]
    gaps = [timestamps[i] - timestamps[i - 1] for i in range(1, len(timestamps))]
    return {
        "count": len(timestamps),
        "hz": round((len(timestamps) - 1) / max(dur, 1e-6), 2),
        "max_gap_s": round(max(gaps), 3),
        "duration_s": round(dur, 2),
    }


def detect_hover_plateaus(
    poses: List[Tuple[float, float, float, float, float]],
    min_dwell_s: float = 2.5,
    max_radius_m: float = 0.22,
    edge_margin_s: float = 4.0,
) -> List[Dict[str, Any]]:
    """Detect stationary hover stops (excluding start/end stationary windows)."""
    if len(poses) < 15:
        return []
    t_start = poses[0][0]
    t_end = poses[-1][0]
    win = 1.0
    static_flags = []
    n = len(poses)
    j0 = 0
    j1 = 0
    for i in range(n):
        ti = poses[i][0]
        while j0 < i and poses[j0][0] < ti - win:
            j0 += 1
        while j1 + 1 < n and poses[j1 + 1][0] <= ti + win:
            j1 += 1
        xs = [poses[k][1] for k in range(j0, j1 + 1)]
        ys = [poses[k][2] for k in range(j0, j1 + 1)]
        zs = [poses[k][3] for k in range(j0, j1 + 1)]
        mx, my, mz = sum(xs) / len(xs), sum(ys) / len(ys), sum(zs) / len(zs)
        r_max = max(math.sqrt((x - mx) ** 2 + (y - my) ** 2 + (z - mz) ** 2) for x, y, z in zip(xs, ys, zs))
        static_flags.append(r_max <= max_radius_m)

    raw_stops = []
    i = 0
    while i < n:
        if not static_flags[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and static_flags[j + 1]:
            j += 1
        dt = poses[j][0] - poses[i][0]
        if dt >= min_dwell_s:
            t_mid = 0.5 * (poses[i][0] + poses[j][0])
            seg = poses[i : j + 1]
            mx = sum(p[1] for p in seg) / len(seg)
            my = sum(p[2] for p in seg) / len(seg)
            mz = sum(p[3] for p in seg) / len(seg)
            myaw = circular_mean([p[4] for p in seg])
            d_origin = math.hypot(mx - poses[0][1], my - poses[0][2])
            is_start = (poses[i][0] - t_start) < edge_margin_s and d_origin < 0.5
            is_end = (t_end - poses[j][0]) < edge_margin_s and d_origin < 0.5
            if not is_start and not is_end:
                raw_stops.append(
                    {
                        "t_start": round(poses[i][0] - t_start, 2),
                        "t_end": round(poses[j][0] - t_start, 2),
                        "t_mid_unix": t_mid,
                        "dwell_s": round(dt, 2),
                        "pose": [round(mx, 3), round(my, 3), round(mz, 3), round(myaw, 4)],
                        "yaw_deg": round(math.degrees(myaw), 1),
                    }
                )
        i = j + 1
    return raw_stops


def sample_corridor_waypoints(
    poses: List[Tuple[float, float, float, float, float]],
    spacing_m: float = 1.0,
) -> List[List[float]]:
    """Sample outbound centerline waypoints from start to farthest point."""
    if len(poses) < 2:
        return []
    sx, sy = poses[0][1], poses[0][2]
    far_idx = max(range(len(poses)), key=lambda i: math.hypot(poses[i][1] - sx, poses[i][2] - sy))
    outbound = poses[: far_idx + 1]
    wps = [[0.0, 0.0, 1.1, 0.0]]
    last_x, last_y = outbound[0][1], outbound[0][2]
    for p in outbound[1:]:
        d = math.hypot(p[1] - last_x, p[2] - last_y)
        if d >= spacing_m:
            yaw = math.atan2(p[2] - last_y, p[1] - last_x)
            wps.append([round(p[1] - sx, 3), round(p[2] - sy, 3), 1.1, round(yaw, 4)])
            last_x, last_y = p[1], p[2]
    end = outbound[-1]
    if math.hypot(end[1] - last_x, end[2] - last_y) > 0.35:
        yaw = math.atan2(end[2] - last_y, end[1] - last_x)
        wps.append([round(end[1] - sx, 3), round(end[2] - sy, 3), 1.1, round(yaw, 4)])
    return wps


def run_tpsegformer_on_images(image_paths: List[pathlib.Path], seg_dir: pathlib.Path) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    if not image_paths:
        return results
    sys.path.insert(0, str(seg_dir))
    try:
        from infer import TensorRTRunner, resolve_model, segment

        class _Args:
            engine = None
            metadata = None
            model_config = str(seg_dir / "active_model.json")

        engine, metadata = resolve_model(_Args())
        meta = json.loads(metadata.read_text())
        runner = TensorRTRunner(engine)
        for _ in range(2):
            runner(np.zeros(meta["input_shape"], np.float32))
        for p in image_paths:
            img = cv2.imread(str(p))
            if img is None:
                continue
            mask, overlay, infer_ms = segment(runner, img, meta)
            total = max(1, mask.size)
            crack_ratio = float(np.count_nonzero(mask == 1)) / total
            peel_ratio = float(np.count_nonzero(mask == 2)) / total
            out_seg = p.with_name(p.stem.replace("_raw", "") + "_seg.jpg")
            banner = f"Crack {crack_ratio*100:.2f}% | Peeling {peel_ratio*100:.2f}% | {infer_ms:.0f}ms"
            cv2.rectangle(overlay, (0, 0), (overlay.shape[1], 34), (15, 22, 18), -1)
            cv2.putText(overlay, banner, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (140, 255, 200), 2)
            cv2.imwrite(str(out_seg), overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            results[p.name] = {
                "seg_image": str(out_seg),
                "crack_ratio": round(crack_ratio, 5),
                "peeling_ratio": round(peel_ratio, 5),
                "defect_detected": (crack_ratio > 0.002 or peel_ratio > 0.002),
                "infer_ms": round(infer_ms, 1),
            }
    except Exception as exc:
        results["_error"] = str(exc)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("survey_dir", help="Survey directory containing survey*.bag")
    ap.add_argument("--no-seg", action="store_true", help="Skip TensorRT TPSegFormer verification on extracted stop frames")
    ap.add_argument("--min-dwell", type=float, default=2.5, help="Min stationary stop duration (s) to detect target board")
    args = ap.parse_args()

    sdir = pathlib.Path(args.survey_dir).resolve()
    def _bag_num(p: pathlib.Path) -> int:
        m = re.search(r"_(\d+)\.bag$", p.name)
        return int(m.group(1)) if m else 0
    bags = sorted(sdir.glob("*.bag"), key=_bag_num)
    if not bags:
        print(f"ERROR: No .bag files found in {sdir}", file=sys.stderr)
        return 1

    ts_map: Dict[str, List[float]] = {}
    lio_poses: List[Tuple[float, float, float, float, float]] = []
    mav_poses: List[Tuple[float, float, float, float, float]] = []
    healthy_vals: List[bool] = []
    cloud_counts: List[int] = []
    battery_pcts: List[float] = []
    battery_volts: List[float] = []
    img_index: List[Tuple[float, bytes]] = []

    print(f"[analyze] Reading {len(bags)} bag(s) from {sdir}...", flush=True)
    for bp in bags:
        with rosbag.Bag(str(bp), "r") as bag:
            for topic, msg, t in bag.read_messages():
                ts = t.to_sec()
                ts_map.setdefault(topic, []).append(ts)
                if topic == "/riskmap_lio/odometry":
                    p = msg.pose.pose.position
                    y = quat_to_yaw(msg.pose.pose.orientation)
                    lio_poses.append((ts, float(p.x), float(p.y), float(p.z), y))
                elif topic == "/mavros/local_position/odom":
                    p = msg.pose.pose.position
                    y = quat_to_yaw(msg.pose.pose.orientation)
                    mav_poses.append((ts, float(p.x), float(p.y), float(p.z), y))
                elif topic == "/riskmap_lidar/healthy":
                    healthy_vals.append(bool(msg.data))
                elif topic == "/riskmap_lidar/cloud_map":
                    cloud_counts.append(int(msg.width) * int(msg.height))
                elif topic == "/mavros/battery":
                    if math.isfinite(msg.percentage):
                        battery_pcts.append(float(msg.percentage))
                    if math.isfinite(msg.voltage):
                        battery_volts.append(float(msg.voltage))
                elif topic == "/camera/color/image_raw/compressed":
                    if not img_index or (ts - img_index[-1][0]) >= 0.30:
                        img_index.append((ts, bytes(msg.data)))

    primary_name = "/mavros/local_position/odom" if len(mav_poses) >= 20 else "/riskmap_lio/odometry"
    primary_poses = mav_poses if primary_name == "/mavros/local_position/odom" else lio_poses

    report: Dict[str, Any] = {
        "survey_dir": str(sdir),
        "primary_pose_topic": primary_name,
        "topic_stats": {k: compute_topic_stats(v) for k, v in sorted(ts_map.items())},
        "checks": {},
    }

    def pose_metrics(poses: List[Tuple[float, float, float, float, float]]) -> Dict[str, Any]:
        if len(poses) < 10:
            return {"count": len(poses)}
        s0 = poses[: min(15, len(poses))]
        s1 = poses[-min(15, len(poses)) :]
        x0, y0, z0 = sum(p[1] for p in s0) / len(s0), sum(p[2] for p in s0) / len(s0), sum(p[3] for p in s0) / len(s0)
        yaw0 = circular_mean([p[4] for p in s0])
        x1, y1, z1 = sum(p[1] for p in s1) / len(s1), sum(p[2] for p in s1) / len(s1), sum(p[3] for p in s1) / len(s1)
        yaw1 = circular_mean([p[4] for p in s1])
        steps = [
            math.sqrt((poses[i][1] - poses[i - 1][1]) ** 2 + (poses[i][2] - poses[i - 1][2]) ** 2 + (poses[i][3] - poses[i - 1][3]) ** 2)
            for i in range(1, len(poses))
        ]
        xs = [p[1] for p in poses]
        ys = [p[2] for p in poses]
        zs = [p[3] for p in poses]
        return {
            "count": len(poses),
            "duration_s": round(poses[-1][0] - poses[0][0], 2),
            "total_length_m": round(sum(steps), 2),
            "max_step_m": round(max(steps) if steps else 0.0, 4),
            "bbox": {
                "x": [round(min(xs), 3), round(max(xs), 3)],
                "y": [round(min(ys), 3), round(max(ys), 3)],
                "z": [round(min(zs), 3), round(max(zs), 3)],
            },
            "start_pose": [round(x0, 3), round(y0, 3), round(z0, 3), round(yaw0, 4)],
            "end_pose": [round(x1, 3), round(y1, 3), round(z1, 3), round(yaw1, 4)],
            "loop_closure": {
                "xy_m": round(math.hypot(x1 - x0, y1 - y0), 4),
                "z_m": round(abs(z1 - z0), 4),
                "yaw_deg": round(abs(math.degrees(wrap_angle(yaw1 - yaw0))), 2),
            },
        }

    report["lio_metrics"] = pose_metrics(lio_poses)
    report["mavros_metrics"] = pose_metrics(mav_poses)

    if len(lio_poses) >= 10 and len(mav_poses) >= 10:
        pos_diffs, yaw_diffs = [], []
        j = 0
        for t_l, lx, ly, lz, lyaw in lio_poses:
            while j + 1 < len(mav_poses) and abs(mav_poses[j + 1][0] - t_l) < abs(mav_poses[j][0] - t_l):
                j += 1
            if abs(mav_poses[j][0] - t_l) <= 0.10:
                _, mx, my, mz, myaw = mav_poses[j]
                pos_diffs.append(math.sqrt((lx - mx) ** 2 + (ly - my) ** 2 + (lz - mz) ** 2))
                yaw_diffs.append(abs(math.degrees(wrap_angle(lyaw - myaw))))
        if pos_diffs:
            report["lio_vs_mavros"] = {
                "matched_samples": len(pos_diffs),
                "mean_pos_diff_m": round(sum(pos_diffs) / len(pos_diffs), 4),
                "max_pos_diff_m": round(max(pos_diffs), 4),
                "max_yaw_diff_deg": round(max(yaw_diffs), 2),
            }

    if healthy_vals:
        report["lidar_healthy_ratio"] = round(sum(1 for v in healthy_vals if v) / len(healthy_vals), 4)
    if cloud_counts:
        sc = sorted(cloud_counts)
        report["cloud_map_points"] = {"min": sc[0], "median": sc[len(sc) // 2], "max": sc[-1]}
    if battery_volts:
        report["battery"] = {
            "voltage_min": round(min(battery_volts), 2),
            "voltage_max": round(max(battery_volts), 2),
            "pct_min": round(min(battery_pcts) * 100.0, 1) if battery_pcts else None,
        }

    marks_file = sdir / "marks.jsonl"
    manual_marks = []
    if marks_file.is_file():
        for line in marks_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    manual_marks.append(json.loads(line))
                except Exception:
                    pass
    report["manual_marks"] = manual_marks

    stops = detect_hover_plateaus(primary_poses, min_dwell_s=args.min_dwell)
    if primary_poses:
        x0, y0, z0, yaw0 = report["mavros_metrics" if primary_name == "/mavros/local_position/odom" else "lio_metrics"]["start_pose"]
        for idx, st in enumerate(stops, 1):
            px, py, pz, pyaw = st["pose"]
            st["stop_index"] = idx
            st["relative_to_start"] = [
                round(px - x0, 3),
                round(py - y0, 3),
                round(pz - z0, 3),
                round(wrap_angle(pyaw - yaw0), 4),
            ]
            if primary_name == "/mavros/local_position/odom" and lio_poses:
                lp = min(lio_poses, key=lambda q: abs(q[0] - st["t_mid_unix"]))
                st["lio_pose"] = [round(lp[1], 3), round(lp[2], 3), round(lp[3], 3), round(lp[4], 4)]

    frames_dir = sdir / "hover_frames"
    frames_dir.mkdir(exist_ok=True)
    extracted_paths: List[pathlib.Path] = []
    for st in stops:
        t_mid = st["t_mid_unix"]
        cands = [(ts, b) for ts, b in img_index if abs(ts - t_mid) <= 1.5]
        if not cands and img_index:
            cands = [min(img_index, key=lambda q: abs(q[0] - t_mid))]
        best_img = None
        best_sharp = -1.0
        for _ts, raw_b in cands:
            arr = np.frombuffer(raw_b, dtype=np.uint8)
            im = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if im is None:
                continue
            sharp = float(cv2.Laplacian(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
            if sharp > best_sharp:
                best_sharp = sharp
                best_img = im
        if best_img is not None:
            out_raw = frames_dir / f"stop_{st['stop_index']:02d}_raw.jpg"
            cv2.imwrite(str(out_raw), best_img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            st["raw_image"] = str(out_raw)
            st["image_sharpness"] = round(best_sharp, 1)
            extracted_paths.append(out_raw)

    if not args.no_seg and extracted_paths:
        seg_dir = pathlib.Path("/home/nvidia/28com_uav_riskmap/tpsegformer")
        seg_res = run_tpsegformer_on_images(extracted_paths, seg_dir)
        report["segmentation_check"] = seg_res
        for st in stops:
            raw_p = st.get("raw_image")
            if raw_p:
                name = pathlib.Path(raw_p).name
                if name in seg_res:
                    st["segmentation"] = seg_res[name]

    report["detected_stops"] = stops

    lio_st = report["topic_stats"].get("/riskmap_lio/odometry", {})
    cam_st = report["topic_stats"].get("/camera/color/image_raw/compressed", {})
    lc = report["lio_metrics"].get("loop_closure", {})
    checks = {
        "lio_rate_ok": lio_st.get("hz", 0) >= 8.0 and (lio_st.get("max_gap_s") or 99) < 0.35,
        "camera_rate_ok": cam_st.get("hz", 0) >= 8.0 and (cam_st.get("max_gap_s") or 99) < 1.0,
        "loop_closure_ok": lc.get("xy_m", 99) < 0.20 and lc.get("z_m", 99) < 0.15,
        "max_step_ok": report["lio_metrics"].get("max_step_m", 99) < 0.30,
        "lidar_healthy_ok": report.get("lidar_healthy_ratio", 0.0) >= 0.95 if healthy_vals else None,
        "stops_found_count": len(stops),
    }
    report["checks"] = checks

    corridor_wps = sample_corridor_waypoints(primary_poses, spacing_m=1.0)
    suggested: Dict[str, Any] = {
        "calibrated": False,
        "calibration_note": f"Auto-generated from {sdir.name} ({primary_name}). Verify poses & geofence, then set calibrated: true.",
        "frame_id": "map",
        "home_pose": [0.0, 0.0, 1.10, 0.0],
        "active_targets": [i + 1 for i in range(min(3, len(stops)))] or [1, 2, 3],
        "target_source": "config",
        "corridor_waypoints": corridor_wps,
        "targets": {},
    }
    for i, st in enumerate(stops[:3], 1):
        rel = st["relative_to_start"]
        suggested["targets"][i] = {
            "id": i,
            "node_id": [14, 12, 11][i - 1],
            "name": f"目标板{i}",
            "pose": [rel[0], rel[1], 1.10, rel[3]],
            "measured_z": rel[2],
            "hover_settle_s": 2.0,
            "burst_frames": 3,
        }

    (sdir / "suggested_inspection_targets.yaml").write_text(
        yaml.safe_dump(suggested, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    (sdir / "survey_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        "================ HANDHELD PURE-LIDAR SURVEY REPORT ================",
        f"Survey dir     : {sdir}",
        f"Primary pose   : {primary_name}",
        f"LIO metrics    : len={report['lio_metrics'].get('total_length_m')}m, max_step={report['lio_metrics'].get('max_step_m')}m, loop_closure={lc}",
    ]
    if "lio_vs_mavros" in report:
        lines.append(f"LIO vs MAVROS  : {report['lio_vs_mavros']}")
    if healthy_vals:
        lines.append(f"LiDAR healthy  : {report['lidar_healthy_ratio']*100:.1f}%")
    if cloud_counts:
        lines.append(f"Cloud map pts  : {report['cloud_map_points']}")
    lines.append(f"Camera stream  : {cam_st}")
    lines.append(f"Checks         : {checks}")
    lines.append("---------------- Detected Hover Stops (relative to start) ----------------")
    for st in stops:
        seg = st.get("segmentation", {})
        seg_str = (
            f"crack={seg['crack_ratio']*100:.2f}% peel={seg['peeling_ratio']*100:.2f}% ({seg['infer_ms']}ms)"
            if "crack_ratio" in seg
            else "no_seg"
        )
        lines.append(
            f"  Stop #{st['stop_index']} [t={st['t_start']}..{st['t_end']}s, dwell={st['dwell_s']}s]: "
            f"rel_xyz_yaw={st['relative_to_start']} (yaw={st['yaw_deg']}deg) | {seg_str}"
        )
    lines.append(f"Suggested YAML : {sdir / 'suggested_inspection_targets.yaml'}")
    txt = "\n".join(lines) + "\n"
    (sdir / "survey_report.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
