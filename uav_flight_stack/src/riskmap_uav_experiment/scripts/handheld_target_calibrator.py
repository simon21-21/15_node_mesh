#!/usr/bin/env python3
"""Handheld live-segmentation target pose optimizer & config updater.

Usage:
  1. Record & optimize live while carrying the UAV around a new target location:
       handheld_target_calibrator.py record \
         --out-dir /home/nvidia/28com_uav_riskmap/logs/target_calib/calib_xxx \
         --target-id 3 \
         --align-json .../start_alignment_result.json \
         --ref-config .../inspection_targets_ref_20261209.yaml

  2. Apply the best (or chosen --rank 1..5) candidate into inspection_targets.yaml:
       handheld_target_calibrator.py apply \
         --calib-dir /home/nvidia/28com_uav_riskmap/logs/target_calib/latest \
         --config .../inspection_targets.yaml \
         --ref-config .../inspection_targets_ref_20261209.yaml \
         --rank 1
"""
import argparse
import collections
import copy
import json
import math
import os
import pathlib
import shutil
import signal
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import yaml


def wrap_angle(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def quat_to_rpy(qx: float, qy: float, qz: float, qw: float) -> Tuple[float, float, float]:
    """Convert quaternion to ENU (roll, pitch, yaw) in radians.

    In ENU (X-forward, Y-left, Z-up): pitch > 0 is nose DOWN, pitch < 0 is nose UP.
    """
    sinr_cosp = 2.0 * (qw * qx + qy * qz)
    cosr_cosp = 1.0 - 2.0 * (qx * qx + qy * qy)
    roll = math.atan2(sinr_cosp, cosr_cosp)

    sinp = 2.0 * (qw * qy - qz * qx)
    if abs(sinp) >= 1.0:
        pitch = math.copysign(math.pi / 2.0, sinp)
    else:
        pitch = math.asin(sinp)

    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    yaw = math.atan2(siny_cosp, cosy_cosp)
    return roll, pitch, yaw


def transform_pose_new_to_ref(
    pose_new: List[float],
    dx: float,
    dy: float,
    dyaw: float,
    z_ground: float = 0.0,
) -> List[float]:
    """Exact inverse of localize_start_against_prior.transform_pose_ref_to_new.

    localize_start_against_prior defines: p_ref = R(dyaw) * p_new + [dx, dy], yaw_ref = yaw_new + dyaw.
    """
    c, s = math.cos(dyaw), math.sin(dyaw)
    nx, ny, nz, nyaw = float(pose_new[0]), float(pose_new[1]), float(pose_new[2]), float(pose_new[3])
    rx = c * nx - s * ny + dx
    ry = s * nx + c * ny + dy
    rz = nz - z_ground
    ryaw = wrap_angle(nyaw + dyaw)
    return [round(rx, 3), round(ry, 3), round(rz, 3), round(ryaw, 4)]


def write_json_fsync(path: pathlib.Path, obj: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    tmp.replace(path)


def evaluate_segmentation_frame(
    mask: np.ndarray,
    sharpness: float,
    speed_mps: float,
    yaw_rate_rps: float,
    roll_deg: float,
    pitch_deg: float,
    lidar_healthy: bool,
    other_target_conflict: bool,
    defect_type: str = "any",
    min_defect_ratio: float = 0.002,
) -> Dict[str, Any]:
    """Compute a comprehensive framing, stability, attitude, and defect quality score (0..100)."""
    h, w = mask.shape[:2]
    total = max(1, h * w)
    crack_mask = mask == 1
    peel_mask = mask == 2
    crack_ratio = float(np.count_nonzero(crack_mask)) / total
    peel_ratio = float(np.count_nonzero(peel_mask)) / total

    if defect_type == "crack":
        active_mask = crack_mask
        defect_ratio = crack_ratio
    elif defect_type == "peeling":
        active_mask = peel_mask
        defect_ratio = peel_ratio
    else:
        active_mask = crack_mask | peel_mask
        defect_ratio = crack_ratio + peel_ratio

    ys, xs = np.nonzero(active_mask)
    if len(xs) > 0:
        cx = float(xs.mean()) / max(1, w)
        cy = float(ys.mean()) / max(1, h)
        u_min = float(xs.min()) / max(1, w)
        u_max = float(xs.max()) / max(1, w)
        v_min = float(ys.min()) / max(1, h)
        v_max = float(ys.max()) / max(1, h)

        # Penalize defects clipped near frame borders (top 8% includes overlay banner)
        m_top = min(1.0, max(0.0, (v_min - 0.02) / 0.12))
        m_bot = min(1.0, max(0.0, (0.98 - v_max) / 0.12))
        m_left = min(1.0, max(0.0, (u_min - 0.02) / 0.10))
        m_right = min(1.0, max(0.0, (0.98 - u_max) / 0.10))
        edge_margin_score = 0.25 * (m_top + m_bot + m_left + m_right)
        # Extra penalty if any border is severely clipped
        if v_min < 0.05 or v_max > 0.96 or u_min < 0.04 or u_max > 0.96:
            edge_margin_score *= 0.65

        # Reward centroid near vertical & horizontal center (0.50, 0.50)
        dist_center = math.hypot(cx - 0.50, (cy - 0.50) * 1.15)
        center_score = max(0.0, 1.0 - 1.55 * dist_center)
    else:
        cx, cy = 0.5, 0.5
        u_min, u_max, v_min, v_max = 0.0, 0.0, 0.0, 0.0
        edge_margin_score = 0.0
        center_score = 0.0

    # Steadiness score: prefer low motion for crisp image + accurate pose sync
    lin_s = max(0.0, min(1.0, 1.0 - max(0.0, speed_mps - 0.10) / 0.35))
    yaw_s = max(0.0, min(1.0, 1.0 - max(0.0, yaw_rate_rps - 0.15) / 0.45))
    steady_score = 0.60 * lin_s + 0.40 * yaw_s

    # Level attitude score: autonomous hover holds pitch=0, roll=0; strongly prefer level handheld shots!
    pitch_s = max(0.0, min(1.0, 1.0 - max(0.0, abs(pitch_deg) - 2.5) / 14.0))
    roll_s = max(0.0, min(1.0, 1.0 - max(0.0, abs(roll_deg) - 4.0) / 18.0))
    level_score = 0.72 * pitch_s + 0.28 * roll_s

    sharpness_score = max(0.0, min(1.0, sharpness / 260.0))

    reject_reason = ""
    if not lidar_healthy:
        reject_reason = "lidar_unhealthy"
    elif other_target_conflict:
        reject_reason = "near_other_target"
    elif defect_ratio < min_defect_ratio:
        reject_reason = "no_defect"
    elif speed_mps > 0.45 or yaw_rate_rps > 0.65:
        reject_reason = "moving_too_fast"

    if reject_reason:
        quality_score = 0.0
    else:
        area_term = min(1.0, math.sqrt(defect_ratio / 0.022))
        base = (
            0.34 * area_term
            + 0.25 * center_score
            + 0.17 * edge_margin_score
            + 0.13 * level_score
            + 0.07 * steady_score
            + 0.04 * sharpness_score
        )
        quality_score = 100.0 * base * (0.62 + 0.38 * edge_margin_score) * (0.68 + 0.32 * steady_score)

    return {
        "quality_score": round(quality_score, 2),
        "reject_reason": reject_reason,
        "crack_ratio": round(crack_ratio, 5),
        "peeling_ratio": round(peel_ratio, 5),
        "defect_ratio": round(defect_ratio, 5),
        "centroid_uv": [round(cx, 3), round(cy, 3)],
        "bbox_uv": [round(u_min, 3), round(v_min, 3), round(u_max, 3), round(v_max, 3)],
        "scores": {
            "center": round(center_score, 3),
            "edge_margin": round(edge_margin_score, 3),
            "level": round(level_score, 3),
            "steady": round(steady_score, 3),
            "sharpness": round(sharpness_score, 3),
        },
        "sharpness": round(sharpness, 1),
    }


def is_near_other_target(
    pose_ref: List[float],
    ref_cfg: Dict[str, Any],
    target_id: int,
    dist_thresh_m: float = 1.40,
    yaw_thresh_deg: float = 50.0,
) -> Tuple[bool, Optional[int]]:
    """Return True if pose_ref is close to AND facing the same direction as another existing target."""
    for k, tcfg in (ref_cfg.get("targets") or {}).items():
        tid = int(tcfg.get("id", k))
        if tid == int(target_id):
            continue
        tp = tcfg.get("pose") or []
        if len(tp) < 4:
            continue
        d_xy = math.hypot(pose_ref[0] - float(tp[0]), pose_ref[1] - float(tp[1]))
        d_yaw = abs(math.degrees(wrap_angle(pose_ref[3] - float(tp[3]))))
        if d_xy <= dist_thresh_m and d_yaw <= yaw_thresh_deg:
            return True, tid
    return False, None


def compute_corridor_and_geofence_plan(
    new_pose_ref: List[float],
    ref_cfg: Dict[str, Any],
    trajectory_ref: List[List[float]],
    target_id: int,
) -> Dict[str, Any]:
    """Determine best corridor_index, optional new corridor waypoints, and geofence updates."""
    corridor = [list(map(float, p)) for p in (ref_cfg.get("corridor_waypoints") or [])]
    if not corridor:
        corridor = [list(map(float, ref_cfg.get("home_pose", [0.0, 0.0, 1.15, 0.0])))]
    cruise_z = float(corridor[0][2])

    dists = [math.hypot(new_pose_ref[0] - w[0], new_pose_ref[1] - w[1]) for w in corridor]
    best_idx = int(np.argmin(dists))
    min_dist = float(dists[best_idx])

    # Check if new target is beyond the end of existing corridor or far (>1.05m) from nearest corridor wp
    extra_waypoints: List[List[float]] = []
    recommended_corridor_index = best_idx
    if min_dist > 1.05:
        # Sample safe intermediate waypoints from the walked trajectory (or straight segment if sparse)
        anchor = corridor[best_idx]
        # Find trajectory segment connecting near anchor -> near new_pose_ref
        if len(trajectory_ref) >= 5:
            traj_xy = np.array([[p[0], p[1]] for p in trajectory_ref], dtype=np.float64)
            d_to_target = np.hypot(traj_xy[:, 0] - new_pose_ref[0], traj_xy[:, 1] - new_pose_ref[1])
            d_to_anchor = np.hypot(traj_xy[:, 0] - anchor[0], traj_xy[:, 1] - anchor[1])
            i_tgt = int(np.argmin(d_to_target))
            # Pick the anchor index closest in time before i_tgt
            pre = d_to_anchor[: max(1, i_tgt + 1)]
            i_anc = int(np.argmin(pre))
            if i_tgt > i_anc and float(pre[i_anc]) < 1.2:
                seg = traj_xy[i_anc : i_tgt + 1]
                last_pt = np.array([anchor[0], anchor[1]], dtype=np.float64)
                for pt in seg[1:]:
                    if float(np.hypot(pt[0] - last_pt[0], pt[1] - last_pt[1])) >= 0.95:
                        hdg = math.atan2(float(pt[1] - last_pt[1]), float(pt[0] - last_pt[0]))
                        extra_waypoints.append([round(float(pt[0]), 3), round(float(pt[1]), 3), cruise_z, round(hdg, 4)])
                        last_pt = pt
        if not extra_waypoints:
            n_seg = max(1, int(math.ceil(min_dist / 0.95)))
            hdg = math.atan2(new_pose_ref[1] - anchor[1], new_pose_ref[0] - anchor[0])
            for k in range(1, n_seg + 1):
                frac = k / n_seg
                wx = anchor[0] + (new_pose_ref[0] - anchor[0]) * frac
                wy = anchor[1] + (new_pose_ref[1] - anchor[1]) * frac
                extra_waypoints.append([round(wx, 3), round(wy, 3), cruise_z, round(hdg, 4)])

        # If extending from the last waypoint, we can append cleanly without disturbing indices of T1/T2!
        if best_idx == len(corridor) - 1:
            recommended_corridor_index = len(corridor) + len(extra_waypoints) - 1
        else:
            # Keep existing waypoints untouched and note that manual review is recommended if branching mid-corridor
            recommended_corridor_index = best_idx

    fence = dict(ref_cfg.get("safety", {}).get("geofence", {}))
    pad = 0.80
    geofence_needs_expand = False
    new_fence = dict(fence)
    if new_pose_ref[0] < float(fence["x_min"]) + 0.3:
        new_fence["x_min"] = round(new_pose_ref[0] - pad, 2)
        geofence_needs_expand = True
    if new_pose_ref[0] > float(fence["x_max"]) - 0.3:
        new_fence["x_max"] = round(new_pose_ref[0] + pad, 2)
        geofence_needs_expand = True
    if new_pose_ref[1] < float(fence["y_min"]) + 0.3:
        new_fence["y_min"] = round(new_pose_ref[1] - pad, 2)
        geofence_needs_expand = True
    if new_pose_ref[1] > float(fence["y_max"]) - 0.3:
        new_fence["y_max"] = round(new_pose_ref[1] + pad, 2)
        geofence_needs_expand = True
    if new_pose_ref[2] > float(fence["z_max"]) - 0.15:
        new_fence["z_max"] = round(max(float(fence["z_max"]), new_pose_ref[2] + 0.30), 2)
        geofence_needs_expand = True
    if new_pose_ref[2] < float(fence["z_min"]) + 0.15:
        new_fence["z_min"] = round(min(float(fence["z_min"]), max(0.35, new_pose_ref[2] - 0.25)), 2)
        geofence_needs_expand = True

    return {
        "nearest_existing_corridor_index": best_idx,
        "dist_to_nearest_corridor_m": round(min_dist, 3),
        "extends_corridor_tail": bool(extra_waypoints and best_idx == len(corridor) - 1),
        "extra_corridor_waypoints": extra_waypoints if (extra_waypoints and best_idx == len(corridor) - 1) else [],
        "recommended_corridor_index": recommended_corridor_index,
        "geofence_needs_expand": geofence_needs_expand,
        "recommended_geofence": new_fence,
        "target_id": int(target_id),
    }


def render_contact_sheet(
    out_dir: pathlib.Path,
    top_candidates: List[Dict[str, Any]],
    prior_npz: Optional[pathlib.Path],
    ref_cfg: Dict[str, Any],
    trajectory_ref: List[List[float]],
    target_id: int,
) -> Optional[pathlib.Path]:
    """Render a 2x3 visual summary sheet: Top-5 candidate overlays + 2D top-down map."""
    if not top_candidates:
        return None
    tw, th = 640, 360
    grid = np.full((th * 2, tw * 3, 3), (18, 22, 20), dtype=np.uint8)

    for idx, cand in enumerate(top_candidates[:5]):
        r, c = divmod(idx, 3)
        seg_path = out_dir / "candidates" / cand["seg_file"]
        if seg_path.is_file():
            im = cv2.imread(str(seg_path))
            if im is not None:
                im = cv2.resize(im, (tw, th), interpolation=cv2.INTER_AREA)
                p = cand["pose_ref"]
                line2 = (
                    f"#{idx+1} Score {cand['quality_score']:.1f} | "
                    f"({p[0]:.2f},{p[1]:.2f},{p[2]:.2f}) yaw={math.degrees(p[3]):+.0f}deg pitch={cand['pitch_deg']:+.1f}deg"
                )
                cv2.rectangle(im, (0, th - 28), (tw, th), (12, 18, 14), -1)
                cv2.putText(im, line2, (8, th - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (140, 255, 190), 1)
                grid[r * th : (r + 1) * th, c * tw : (c + 1) * tw] = im

    # Bottom-right cell: Top-down map of prior walls, trajectory, old targets & new best target
    mp = np.full((th, tw, 3), (14, 19, 17), dtype=np.uint8)
    pts_all = []
    prior_xy = None
    if prior_npz and prior_npz.is_file():
        try:
            prior_xy = np.load(str(prior_npz))["wall_2d"].astype(np.float32)
            pts_all.append(prior_xy)
        except Exception:
            prior_xy = None
    if trajectory_ref:
        pts_all.append(np.array([[p[0], p[1]] for p in trajectory_ref], dtype=np.float32))
    best_p = top_candidates[0]["pose_ref"]
    pts_all.append(np.array([[best_p[0], best_p[1]]], dtype=np.float32))

    if pts_all:
        cat = np.vstack(pts_all)
        xmin, ymin = float(cat[:, 0].min()) - 1.0, float(cat[:, 1].min()) - 1.0
        xmax, ymax = float(cat[:, 0].max()) + 1.0, float(cat[:, 1].max()) + 1.0
        sc = min((tw - 30) / max(1e-3, xmax - xmin), (th - 55) / max(1e-3, ymax - ymin))

        def to_px(x: float, y: float) -> Tuple[int, int]:
            return int(15 + (x - xmin) * sc), int(th - 15 - (y - ymin) * sc)

        if prior_xy is not None:
            for x, y in prior_xy[::2]:
                px, py = to_px(float(x), float(y))
                if 0 <= px < tw and 0 <= py < th:
                    mp[py, px] = (120, 130, 125)

        wps = ref_cfg.get("corridor_waypoints") or []
        for i in range(1, len(wps)):
            cv2.line(mp, to_px(wps[i - 1][0], wps[i - 1][1]), to_px(wps[i][0], wps[i][1]), (180, 130, 70), 1)

        for i in range(1, len(trajectory_ref)):
            cv2.line(mp, to_px(trajectory_ref[i - 1][0], trajectory_ref[i - 1][1]), to_px(trajectory_ref[i][0], trajectory_ref[i][1]), (80, 220, 240), 2)

        for tid, tcfg in (ref_cfg.get("targets") or {}).items():
            tp = tcfg["pose"]
            pt = to_px(float(tp[0]), float(tp[1]))
            col = (90, 90, 170) if int(tid) == int(target_id) else (70, 120, 255)
            cv2.circle(mp, pt, 5, col, -1)
            lbl = f"OLD_T{tid}" if int(tid) == int(target_id) else f"T{tid}"
            cv2.putText(mp, lbl, (pt[0] + 6, pt[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)

        pb = to_px(best_p[0], best_p[1])
        ptip = to_px(best_p[0] + 0.9 * math.cos(best_p[3]), best_p[1] + 0.9 * math.sin(best_p[3]))
        cv2.circle(mp, pb, 7, (80, 255, 130), -1)
        cv2.arrowedLine(mp, pb, ptip, (80, 255, 130), 2, tipLength=0.35)
        cv2.putText(mp, f"NEW_T{target_id}", (pb[0] + 8, pb[1] + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (80, 255, 130), 2)

    cv2.rectangle(mp, (0, 0), (tw, 30), (10, 14, 12), -1)
    cv2.putText(
        mp,
        f"Map (Ref Frame) | NEW T{target_id}=({best_p[0]:.2f},{best_p[1]:.2f},{best_p[2]:.2f})",
        (8, 21),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (130, 255, 200),
        1,
    )
    grid[th : th * 2, tw * 2 : tw * 3] = mp

    out_path = out_dir / "top_candidates_contact_sheet.jpg"
    cv2.imwrite(str(out_path), grid, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    return out_path


def apply_calibration_to_config(
    calib_dir: pathlib.Path,
    config_path: pathlib.Path,
    ref_config_path: Optional[pathlib.Path] = None,
    rank: int = 1,
    use_pitch_compensated_z: bool = False,
) -> Dict[str, Any]:
    """Update inspection_targets.yaml (and optional ref YAML) with the selected calibrated target pose."""
    res_path = calib_dir / "calibration_result.json"
    if not res_path.is_file():
        raise FileNotFoundError(f"Missing calibration_result.json in {calib_dir}")
    data = json.loads(res_path.read_text(encoding="utf-8"))
    if not data.get("ok") or not data.get("top_candidates"):
        raise RuntimeError(f"Calibration did not find a valid defect candidate: {data.get('error', 'no_candidates')}")

    cands = data["top_candidates"]
    if rank < 1 or rank > len(cands):
        raise ValueError(f"Requested rank {rank} out of range 1..{len(cands)}")
    chosen = cands[rank - 1]
    target_id = int(data["target_id"])
    new_pose = list(chosen["pose_ref"])
    if use_pitch_compensated_z and chosen.get("z_level_suggested") is not None:
        new_pose[2] = float(chosen["z_level_suggested"])

    # Clamp z into safe indoor flight band [0.65, 1.85]
    new_pose[2] = round(max(0.65, min(1.85, float(new_pose[2]))), 3)

    paths_to_update = [config_path]
    if ref_config_path and ref_config_path.resolve() != config_path.resolve():
        paths_to_update.append(ref_config_path)

    # Import mission validator from sibling script
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import lidar_inspection_mission as lim

    plan = data.get("corridor_plan") or {}
    updated_summary: Dict[str, Any] = {
        "target_id": target_id,
        "rank": rank,
        "new_pose_ref": new_pose,
        "quality_score": chosen["quality_score"],
        "defect_ratio": chosen["defect_ratio"],
        "crack_ratio": chosen["crack_ratio"],
        "peeling_ratio": chosen["peeling_ratio"],
        "pitch_deg": chosen["pitch_deg"],
        "updated_files": [],
    }

    ts = time.strftime("%Y%m%d_%H%M%S")
    for p in paths_to_update:
        cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
        # Backup first
        bak = p.with_suffix(p.suffix + f".bak_{ts}")
        shutil.copy2(str(p), str(bak))

        # Extend corridor tail if needed (safe: doesn't shift T1/T2 indices!)
        if plan.get("extends_corridor_tail") and plan.get("extra_corridor_waypoints"):
            cfg["corridor_waypoints"].extend(plan["extra_corridor_waypoints"])

        # Update geofence if needed
        if plan.get("geofence_needs_expand") and plan.get("recommended_geofence"):
            cfg["safety"]["geofence"] = dict(plan["recommended_geofence"])

        # Update target entry (YAML keys may be int or str)
        tkey = target_id if target_id in cfg["targets"] else str(target_id)
        if tkey not in cfg["targets"]:
            raise KeyError(f"Target {target_id} not found in {p}")
        old_pose = list(cfg["targets"][tkey]["pose"])
        cfg["targets"][tkey]["pose"] = [round(float(v), 4 if i == 3 else 3) for i, v in enumerate(new_pose)]
        if plan.get("recommended_corridor_index") is not None:
            cfg["targets"][tkey]["corridor_index"] = int(plan["recommended_corridor_index"])

        # Validate full 1,2,3 mission plan BEFORE writing!
        selected = lim.resolve_targets(cfg, cli_targets=sorted(int(k) for k in cfg["targets"].keys()))
        steps = lim.build_mission_plan(cfg, selected)
        errs = lim.validate_mission_plan(cfg, steps, require_calibrated=True)
        if errs:
            raise RuntimeError(f"Refusing to save invalid config {p}: {errs}")

        out_text = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(out_text)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        tmp.replace(p)
        updated_summary["old_pose_ref"] = old_pose
        updated_summary["updated_files"].append(str(p))

    try:
        os.sync()
    except AttributeError:
        pass
    write_json_fsync(calib_dir / "applied_update.json", updated_summary)
    return updated_summary


class HandheldTargetCalibrator:
    """Live ROS1 + TensorRT handheld target pose optimizer."""

    def __init__(
        self,
        out_dir: pathlib.Path,
        target_id: int,
        align_info: Dict[str, Any],
        ref_cfg: Dict[str, Any],
        prior_npz: Optional[pathlib.Path],
        seg_dir: pathlib.Path,
        eval_hz: float = 3.5,
        defect_type: str = "any",
        min_defect_ratio: float = 0.002,
        keep_top_k: int = 12,
    ) -> None:
        self.out_dir = out_dir
        self.cand_dir = out_dir / "candidates"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.cand_dir.mkdir(parents=True, exist_ok=True)
        self.target_id = int(target_id)
        self.ref_cfg = ref_cfg
        self.prior_npz = prior_npz
        self.seg_dir = seg_dir
        self.eval_hz = max(0.5, float(eval_hz))
        self.defect_type = defect_type
        self.min_defect_ratio = float(min_defect_ratio)
        self.keep_top_k = int(keep_top_k)

        bf = align_info.get("best_fit") or align_info
        self.dx = float(bf["dx"])
        self.dy = float(bf["dy"])
        self.dyaw = float(bf["dyaw"])
        self.z_ground = 0.0

        self.lock = threading.RLock()
        self.stop_evt = threading.Event()

        self.latest_pose: Optional[Dict[str, Any]] = None
        self.pose_history: collections.deque = collections.deque(maxlen=100)
        self.has_primary_pose = False
        self.lidar_healthy = False
        self.lidar_wall = 0.0

        self.latest_jpg: Optional[bytes] = None
        self.latest_img_wall = 0.0
        self.latest_img_seq = 0
        self.last_eval_seq = -1

        self.trajectory_ref: List[List[float]] = []
        self._last_traj_pt: Optional[Tuple[float, float, float]] = None

        self.evaluated_frames = 0
        self.valid_defect_frames = 0
        self.top_candidates: List[Dict[str, Any]] = []

        self.runner = None
        self.meta = None
        self.segment_fn = None

    def load_model(self) -> None:
        sys.path.insert(0, str(self.seg_dir))
        from infer import TensorRTRunner, resolve_model, segment

        class _Args:
            engine = None
            metadata = None
            model_config = str(self.seg_dir / "active_model.json")

        engine, metadata = resolve_model(_Args())
        self.meta = json.loads(metadata.read_text())
        self.runner = TensorRTRunner(engine)
        for _ in range(2):
            self.runner(np.zeros(self.meta["input_shape"], np.float32))
        self.segment_fn = segment
        print("[calib] TensorRT TPSegFormer loaded & warmed up.", flush=True)

    def _on_pose(self, x: float, y: float, z: float, roll: float, pitch: float, yaw: float, topic: str) -> None:
        now = time.monotonic()
        with self.lock:
            self.pose_history.append((now, x, y, z, yaw))
            # Estimate linear speed & yaw rate over ~0.35s window
            speed = 0.0
            yaw_rate = 0.0
            for t0, x0, y0, z0, yaw0 in reversed(self.pose_history):
                dt = now - t0
                if dt >= 0.25:
                    speed = math.sqrt((x - x0) ** 2 + (y - y0) ** 2 + (z - z0) ** 2) / dt
                    yaw_rate = abs(wrap_angle(yaw - yaw0)) / dt
                    break

            self.latest_pose = {
                "wall": now,
                "unix": time.time(),
                "pose_cur": [x, y, z, yaw],
                "roll_deg": round(math.degrees(roll), 2),
                "pitch_deg": round(math.degrees(pitch), 2),
                "speed_mps": round(speed, 3),
                "yaw_rate_rps": round(yaw_rate, 3),
                "topic": topic,
            }

            pose_ref = transform_pose_new_to_ref([x, y, z, yaw], self.dx, self.dy, self.dyaw, self.z_ground)
            if self._last_traj_pt is None or math.sqrt(
                (pose_ref[0] - self._last_traj_pt[0]) ** 2
                + (pose_ref[1] - self._last_traj_pt[1]) ** 2
                + (pose_ref[2] - self._last_traj_pt[2]) ** 2
            ) >= 0.10:
                pt = [pose_ref[0], pose_ref[1], pose_ref[2], pose_ref[3], round(time.time(), 2)]
                self.trajectory_ref.append(pt)
                self._last_traj_pt = (pose_ref[0], pose_ref[1], pose_ref[2])
                with (self.out_dir / "trajectory_ref.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps(pt) + "\n")

    def _insert_candidate(self, cand: Dict[str, Any], raw_img: np.ndarray, overlay_img: np.ndarray) -> None:
        """Maintain deduplicated Top-K distinct high-scoring poses & save their images on disk."""
        q = cand["quality_score"]
        if q <= 0.0:
            return
        if len(self.top_candidates) >= self.keep_top_k and q <= self.top_candidates[-1]["quality_score"]:
            return

        # Deduplicate against very similar nearby pose (within 10 cm XY/Z and 7 deg yaw)
        p_new = cand["pose_ref"]
        replace_idx = None
        for idx, ex in enumerate(self.top_candidates):
            p_ex = ex["pose_ref"]
            d3 = math.sqrt((p_new[0] - p_ex[0]) ** 2 + (p_new[1] - p_ex[1]) ** 2 + (p_new[2] - p_ex[2]) ** 2)
            dy = abs(math.degrees(wrap_angle(p_new[3] - p_ex[3])))
            if d3 < 0.10 and dy < 7.0:
                if q > ex["quality_score"]:
                    replace_idx = idx
                    break
                else:
                    return

        tag = f"cand_{self.evaluated_frames:05d}_s{int(round(q * 10)):04d}"
        seg_name = f"{tag}_seg.jpg"
        raw_name = f"{tag}_raw.jpg"

        ov = overlay_img.copy()
        banner = (
            f"T{self.target_id} Score {q:.1f} | Crack {cand['crack_ratio']*100:.2f}% "
            f"| Peel {cand['peeling_ratio']*100:.2f}% | Pitch {cand['pitch_deg']:+.1f}deg"
        )
        cv2.rectangle(ov, (0, 0), (ov.shape[1], 34), (12, 22, 16), -1)
        cv2.putText(ov, banner, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (130, 255, 200), 2)

        cv2.imwrite(str(self.cand_dir / seg_name), ov, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        cv2.imwrite(str(self.cand_dir / raw_name), raw_img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        cand["seg_file"] = seg_name
        cand["raw_file"] = raw_name

        removed: List[Dict[str, Any]] = []
        if replace_idx is not None:
            removed.append(self.top_candidates.pop(replace_idx))
        self.top_candidates.append(cand)
        self.top_candidates.sort(key=lambda c: c["quality_score"], reverse=True)
        while len(self.top_candidates) > self.keep_top_k:
            removed.append(self.top_candidates.pop())

        # Clean up evicted JPEGs to keep disk tidy
        for rem in removed:
            for fn in (rem.get("seg_file"), rem.get("raw_file")):
                if fn:
                    try:
                        (self.cand_dir / fn).unlink()
                    except OSError:
                        pass

    def _write_live_status(self, state: str) -> None:
        best = self.top_candidates[0] if self.top_candidates else None
        cur_ref = None
        if self.latest_pose is not None:
            cur_ref = transform_pose_new_to_ref(
                self.latest_pose["pose_cur"], self.dx, self.dy, self.dyaw, self.z_ground
            )
        status = {
            "state": state,
            "target_id": self.target_id,
            "updated_at": round(time.time(), 2),
            "z_ground": round(self.z_ground, 4),
            "lidar_healthy": self.lidar_healthy,
            "current_pose_ref": cur_ref,
            "evaluated_frames": self.evaluated_frames,
            "valid_defect_frames": self.valid_defect_frames,
            "saved_candidates": len(self.top_candidates),
            "best": {
                "quality_score": best["quality_score"],
                "pose_ref": best["pose_ref"],
                "crack_ratio": best["crack_ratio"],
                "peeling_ratio": best["peeling_ratio"],
                "pitch_deg": best["pitch_deg"],
                "roll_deg": best["roll_deg"],
                "seg_file": best.get("seg_file"),
            }
            if best
            else None,
        }
        write_json_fsync(self.out_dir / "live_status.json", status)

    def finalize(self) -> Dict[str, Any]:
        top5 = self.top_candidates[:5]
        result: Dict[str, Any] = {
            "ok": len(top5) > 0,
            "target_id": self.target_id,
            "calib_dir": str(self.out_dir),
            "start_alignment": {"dx": self.dx, "dy": self.dy, "dyaw": self.dyaw, "dyaw_deg": round(math.degrees(self.dyaw), 2)},
            "z_ground": round(self.z_ground, 4),
            "evaluated_frames": self.evaluated_frames,
            "valid_defect_frames": self.valid_defect_frames,
            "trajectory_points": len(self.trajectory_ref),
            "top_candidates": top5,
            "best": top5[0] if top5 else None,
        }

        if top5:
            best = top5[0]
            # Copy #1 to easy top-level filenames
            shutil.copy2(str(self.cand_dir / best["seg_file"]), str(self.out_dir / f"best_target{self.target_id}_seg.jpg"))
            shutil.copy2(str(self.cand_dir / best["raw_file"]), str(self.out_dir / f"best_target{self.target_id}_raw.jpg"))
            plan = compute_corridor_and_geofence_plan(best["pose_ref"], self.ref_cfg, self.trajectory_ref, self.target_id)
            result["corridor_plan"] = plan
            sheet = render_contact_sheet(
                self.out_dir, top5, self.prior_npz, self.ref_cfg, self.trajectory_ref, self.target_id
            )
            if sheet:
                result["contact_sheet"] = str(sheet)
        else:
            result["error"] = "No valid defect frame captured (check camera aim, lighting, or LiDAR health)."

        write_json_fsync(self.out_dir / "calibration_result.json", result)
        self._write_live_status("FINISHED")
        try:
            os.sync()
        except AttributeError:
            pass
        return result

    def run(self) -> int:
        import rospy
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import CompressedImage
        from std_msgs.msg import Bool

        rospy.init_node("handheld_target_calibrator", anonymous=False, disable_signals=True)

        def _handle_sig(_signum, _frame):
            self.stop_evt.set()

        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)

        self._write_live_status("LOADING_MODEL")
        self.load_model()

        def _cb_img(msg):
            with self.lock:
                self.latest_jpg = bytes(msg.data)
                self.latest_img_wall = time.monotonic()
                self.latest_img_seq += 1

        def _cb_primary(msg):
            self.has_primary_pose = True
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            r, pi, y = quat_to_rpy(float(q.x), float(q.y), float(q.z), float(q.w))
            self._on_pose(float(p.x), float(p.y), float(p.z), r, pi, y, "/mavros/local_position/odom")

        def _cb_fallback(msg):
            if not self.has_primary_pose:
                p = msg.pose.pose.position
                q = msg.pose.pose.orientation
                r, pi, y = quat_to_rpy(float(q.x), float(q.y), float(q.z), float(q.w))
                self._on_pose(float(p.x), float(p.y), float(p.z), r, pi, y, "/riskmap_lio/odometry")

        def _cb_healthy(msg):
            with self.lock:
                self.lidar_healthy = bool(msg.data)
                self.lidar_wall = time.monotonic()

        rospy.Subscriber("/camera/color/image_raw/compressed", CompressedImage, _cb_img, queue_size=2)
        rospy.Subscriber("/mavros/local_position/odom", Odometry, _cb_primary, queue_size=10)
        rospy.Subscriber("/riskmap_lio/odometry", Odometry, _cb_fallback, queue_size=10)
        rospy.Subscriber("/riskmap_lidar/healthy", Bool, _cb_healthy, queue_size=10)

        # Sample stationary z_ground for 1.5s before announcing READY
        self._write_live_status("CALIBRATING_GROUND_Z")
        z_samples: List[float] = []
        t0 = time.monotonic()
        while not self.stop_evt.is_set() and time.monotonic() - t0 < 2.0:
            with self.lock:
                if self.latest_pose is not None:
                    z_samples.append(self.latest_pose["pose_cur"][2])
            if len(z_samples) >= 12 and time.monotonic() - t0 >= 1.2:
                break
            time.sleep(0.08)
        if z_samples:
            self.z_ground = float(np.median(z_samples))
        print(f"[calib] Stationary z_ground={self.z_ground:.3f}m ({len(z_samples)} samples). READY!", flush=True)
        self._write_live_status("READY")

        period = 1.0 / self.eval_hz
        last_status_t = time.monotonic()
        samples_file = (self.out_dir / "samples.jsonl").open("a", encoding="utf-8")

        try:
            while not self.stop_evt.is_set() and not rospy.is_shutdown():
                loop_t = time.monotonic()
                with self.lock:
                    jpg = self.latest_jpg
                    img_seq = self.latest_img_seq
                    img_wall = self.latest_img_wall
                    pose_snap = copy.deepcopy(self.latest_pose)
                    healthy = self.lidar_healthy and (loop_t - self.lidar_wall <= 1.0)

                if jpg is not None and img_seq != self.last_eval_seq and pose_snap is not None:
                    dt_sync = abs(img_wall - pose_snap["wall"])
                    if dt_sync <= 0.15:
                        self.last_eval_seq = img_seq
                        img = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                        if img is not None:
                            mask, overlay, infer_ms = self.segment_fn(self.runner, img, self.meta)
                            sharp = float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
                            pose_ref = transform_pose_new_to_ref(
                                pose_snap["pose_cur"], self.dx, self.dy, self.dyaw, self.z_ground
                            )
                            conflict, conflict_tid = is_near_other_target(pose_ref, self.ref_cfg, self.target_id)
                            ev = evaluate_segmentation_frame(
                                mask=mask,
                                sharpness=sharp,
                                speed_mps=pose_snap["speed_mps"],
                                yaw_rate_rps=pose_snap["yaw_rate_rps"],
                                roll_deg=pose_snap["roll_deg"],
                                pitch_deg=pose_snap["pitch_deg"],
                                lidar_healthy=healthy,
                                other_target_conflict=conflict,
                                defect_type=self.defect_type,
                                min_defect_ratio=self.min_defect_ratio,
                            )
                            self.evaluated_frames += 1

                            # Estimate level-hover z if user pitched nose up/down (ENU: pitch < 0 = nose up)
                            pitch_rad = math.radians(pose_snap["pitch_deg"])
                            z_comp = round(pose_ref[2] - max(-0.18, min(0.18, 0.85 * math.sin(pitch_rad))), 3)

                            rec = {
                                "frame": self.evaluated_frames,
                                "unix": round(time.time(), 3),
                                "pose_cur": [round(v, 4) for v in pose_snap["pose_cur"]],
                                "pose_ref": pose_ref,
                                "z_level_suggested": z_comp,
                                "roll_deg": pose_snap["roll_deg"],
                                "pitch_deg": pose_snap["pitch_deg"],
                                "speed_mps": pose_snap["speed_mps"],
                                "yaw_rate_rps": pose_snap["yaw_rate_rps"],
                                "lidar_healthy": healthy,
                                "conflict_target_id": conflict_tid,
                                "infer_ms": round(float(infer_ms), 1),
                                **ev,
                            }
                            samples_file.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            samples_file.flush()
                            if rec["quality_score"] > 0.0:
                                self.valid_defect_frames += 1
                                self._insert_candidate(rec, img, overlay)

                if time.monotonic() - last_status_t >= 1.0:
                    self._write_live_status("RECORDING")
                    last_status_t = time.monotonic()

                sleep_rem = period - (time.monotonic() - loop_t)
                if sleep_rem > 0.01:
                    self.stop_evt.wait(sleep_rem)
        finally:
            samples_file.flush()
            samples_file.close()

        res = self.finalize()
        print(json.dumps({"ok": res["ok"], "best": res.get("best"), "corridor_plan": res.get("corridor_plan")}, indent=2, ensure_ascii=False), flush=True)
        return 0 if res["ok"] else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record", help="Run live handheld segmentation & pose optimization")
    p_rec.add_argument("--out-dir", required=True)
    p_rec.add_argument("--target-id", type=int, default=3)
    p_rec.add_argument("--align-json", required=True)
    p_rec.add_argument("--ref-config", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/inspection_targets_ref_20261209.yaml")
    p_rec.add_argument("--prior", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/prior_maps/prior_map_20261209.npz")
    p_rec.add_argument("--seg-dir", default="/home/nvidia/28com_uav_riskmap/tpsegformer")
    p_rec.add_argument("--eval-hz", type=float, default=3.5)
    p_rec.add_argument("--defect-type", choices=["any", "peeling", "crack"], default="any")
    p_rec.add_argument("--min-defect-ratio", type=float, default=0.002)

    p_app = sub.add_parser("apply", help="Apply a recorded calibration result to inspection_targets.yaml")
    p_app.add_argument("--calib-dir", default="/home/nvidia/28com_uav_riskmap/logs/target_calib/latest")
    p_app.add_argument("--config", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/inspection_targets.yaml")
    p_app.add_argument("--ref-config", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/inspection_targets_ref_20261209.yaml")
    p_app.add_argument("--rank", type=int, default=1, help="Candidate rank to apply (1=best, 2..5=alternatives)")
    p_app.add_argument("--pitch-comp-z", action="store_true", help="Use pitch-compensated hover Z instead of raw Z")

    args = ap.parse_args()
    if args.cmd == "record":
        align_info = json.loads(pathlib.Path(args.align_json).read_text(encoding="utf-8"))
        ref_cfg = yaml.safe_load(pathlib.Path(args.ref_config).read_text(encoding="utf-8"))
        cal = HandheldTargetCalibrator(
            out_dir=pathlib.Path(args.out_dir),
            target_id=args.target_id,
            align_info=align_info,
            ref_cfg=ref_cfg,
            prior_npz=pathlib.Path(args.prior) if args.prior else None,
            seg_dir=pathlib.Path(args.seg_dir),
            eval_hz=args.eval_hz,
            defect_type=args.defect_type,
            min_defect_ratio=args.min_defect_ratio,
        )
        return cal.run()

    if args.cmd == "apply":
        summary = apply_calibration_to_config(
            calib_dir=pathlib.Path(args.calib_dir).resolve(),
            config_path=pathlib.Path(args.config),
            ref_config_path=pathlib.Path(args.ref_config) if args.ref_config else None,
            rank=args.rank,
            use_pitch_compensated_z=args.pitch_comp_z,
        )
        print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
