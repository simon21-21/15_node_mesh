#!/usr/bin/env python3
"""Global 2D LiDAR start-pose relocalization against a prior map (coarse FFT match + fine ICP).

Workflow:
  1. Loads reference prior 2D wall map (prior_map_20261209.npz) and immutable reference
     target config (inspection_targets_ref.yaml).
  2. Captures ~1.5s of live stationary LiDAR wall points at the drone's current takeoff spot
     (from /riskmap_lidar/cloud_map, /riskmap_lio/cloud_registered, or /livox/lidar).
  3. Runs full 360-deg (or bounded) correlative scan matching via OpenCV distance-transform
     matchTemplate at 5 cm resolution (~0.3s), then refines top peaks with trimmed 2D ICP.
  4. Enforces strict quantitative safety gates (inlier ratio, median error, uniqueness,
     live obstacle clearance along new start -> corridor approach).
  5. Outputs top-down alignment verification image (alignment_verify.png) and, if PASS
     and --write-config is given, writes the transformed inspection_targets.yaml!
"""
import argparse
import json
import math
import pathlib
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import yaml


def wrap_angle(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def voxelize_2d(pts_xy: np.ndarray, res: float = 0.05) -> np.ndarray:
    if len(pts_xy) == 0:
        return np.zeros((0, 2), dtype=np.float32)
    keys = np.floor(pts_xy / res).astype(np.int32)
    uniq = np.unique(keys, axis=0)
    return (uniq.astype(np.float32) + 0.5) * res


def build_distance_grid(prior_xy: np.ndarray, res: float = 0.05, pad_m: float = 4.0) -> Tuple[np.ndarray, float, float]:
    xmin = float(prior_xy[:, 0].min()) - pad_m
    ymin = float(prior_xy[:, 1].min()) - pad_m
    xmax = float(prior_xy[:, 0].max()) + pad_m
    ymax = float(prior_xy[:, 1].max()) + pad_m
    w = int(math.ceil((xmax - xmin) / res)) + 1
    h = int(math.ceil((ymax - ymin) / res)) + 1
    occ = np.zeros((h, w), dtype=np.uint8)
    ix = np.clip(np.floor((prior_xy[:, 0] - xmin) / res).astype(np.int32), 0, w - 1)
    iy = np.clip(np.floor((prior_xy[:, 1] - ymin) / res).astype(np.int32), 0, h - 1)
    occ[iy, ix] = 255
    # Distance to nearest prior wall cell (meters), capped at 1.0 m for robustness
    dist = cv2.distanceTransform(255 - occ, cv2.DIST_L2, 5).astype(np.float32) * res
    dist = np.minimum(dist, 1.0)
    # Score map: higher is better (1.0 on exact wall, 0.0 at >= 1.0m)
    score_map = (1.0 - dist).astype(np.float32)
    return score_map, xmin, ymin


def coarse_match_se2(
    prior_xy: np.ndarray,
    live_xy: np.ndarray,
    res: float = 0.05,
    yaw_min_deg: float = -180.0,
    yaw_max_deg: float = 180.0,
    yaw_step_deg: float = 2.0,
    search_bounds_xy: Optional[Tuple[float, float, float, float]] = None,
) -> List[Dict[str, float]]:
    """Evaluate all (dx, dy, dyaw) hypotheses globally via OpenCV matchTemplate."""
    score_map, xmin, ymin = build_distance_grid(prior_xy, res=res, pad_m=5.0)
    mh, mw = score_map.shape

    # Subsample live points gently if huge, keep crisp 5 cm voxels
    live_v = voxelize_2d(live_xy, res=res)
    if len(live_v) < 30:
        raise RuntimeError(f"Too few live wall points ({len(live_v)}) for scan matching")

    angles_deg = np.arange(yaw_min_deg, yaw_max_deg, yaw_step_deg, dtype=np.float32)
    raw_peaks: List[Tuple[float, float, float, float]] = []

    for ang_deg in angles_deg:
        rad = math.radians(float(ang_deg))
        c, s = math.cos(rad), math.sin(rad)
        rx = c * live_v[:, 0] - s * live_v[:, 1]
        ry = s * live_v[:, 0] + c * live_v[:, 1]

        rxmin, rymin = float(rx.min()), float(ry.min())
        rxmax, rymax = float(rx.max()), float(ry.max())
        tw = int(math.ceil((rxmax - rxmin) / res)) + 1
        th = int(math.ceil((rymax - rymin) / res)) + 1
        if tw >= mw or th >= mh:
            continue

        tpl = np.zeros((th, tw), dtype=np.float32)
        tx_i = np.clip(np.floor((rx - rxmin) / res).astype(np.int32), 0, tw - 1)
        ty_i = np.clip(np.floor((ry - rymin) / res).astype(np.int32), 0, th - 1)
        tpl[ty_i, tx_i] = 1.0
        n_cells = float(np.count_nonzero(tpl))
        if n_cells < 20:
            continue

        corr = cv2.matchTemplate(score_map, tpl, cv2.TM_CCORR) / n_cells
        # Optional search ROI for (dx, dy)
        if search_bounds_xy is not None:
            bx0, bx1, by0, by1 = search_bounds_xy
            # corr[iy, ix] corresponds to dx = xmin + ix*res - rxmin, dy = ymin + iy*res - rymin
            ix0 = max(0, int(math.floor((bx0 + rxmin - xmin) / res)))
            ix1 = min(corr.shape[1] - 1, int(math.ceil((bx1 + rxmin - xmin) / res)))
            iy0 = max(0, int(math.floor((by0 + rymin - ymin) / res)))
            iy1 = min(corr.shape[0] - 1, int(math.ceil((by1 + rymin - ymin) / res)))
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            sub = corr[iy0 : iy1 + 1, ix0 : ix1 + 1]
            _, max_val, _, max_loc = cv2.minMaxLoc(sub)
            best_ix = ix0 + max_loc[0]
            best_iy = iy0 + max_loc[1]
        else:
            _, max_val, _, max_loc = cv2.minMaxLoc(corr)
            best_ix, best_iy = max_loc[0], max_loc[1]

        dx = xmin + best_ix * res - rxmin
        dy = ymin + best_iy * res - rymin
        raw_peaks.append((float(max_val), float(dx), float(dy), float(rad)))

    raw_peaks.sort(key=lambda x: x[0], reverse=True)
    # Non-maximum suppression across peaks to retain top distinct hypotheses (for uniqueness check!)
    distinct: List[Dict[str, float]] = []
    for sc, dx, dy, rad in raw_peaks:
        if all(
            math.hypot(dx - p["dx"], dy - p["dy"]) > 0.60 or abs(wrap_angle(rad - p["dyaw"])) > math.radians(15.0)
            for p in distinct
        ):
            distinct.append({"coarse_score": round(sc, 4), "dx": dx, "dy": dy, "dyaw": rad})
        if len(distinct) >= 5:
            break
    return distinct


def refine_icp_2d(
    prior_xy: np.ndarray,
    live_xy: np.ndarray,
    init_dx: float,
    init_dy: float,
    init_dyaw: float,
    iters: int = 25,
    trim_dist: float = 0.25,
) -> Dict[str, Any]:
    """Fine trimmed 2D point-to-point ICP (Kabsch closed-form SVD update)."""
    from scipy.spatial import cKDTree

    tree = cKDTree(prior_xy)
    dx, dy, dyaw = init_dx, init_dy, init_dyaw
    live_v = voxelize_2d(live_xy, res=0.05)

    for it in range(iters):
        c, s = math.cos(dyaw), math.sin(dyaw)
        R = np.array([[c, -s], [s, c]], dtype=np.float64)
        src = live_v.astype(np.float64) @ R.T + np.array([dx, dy], dtype=np.float64)
        dists, idxs = tree.query(src, workers=1)
        # Tighten trim radius in later iterations
        cur_trim = trim_dist if it < 10 else min(trim_dist, 0.16)
        mask = dists <= cur_trim
        if int(np.count_nonzero(mask)) < 25:
            break
        A = live_v[mask].astype(np.float64)
        B = prior_xy[idxs[mask]].astype(np.float64)
        mu_a = A.mean(axis=0)
        mu_b = B.mean(axis=0)
        H = (A - mu_a).T @ (B - mu_b)
        U, _, Vt = np.linalg.svd(H)
        R_new = Vt.T @ U.T
        if np.linalg.det(R_new) < 0:
            Vt[-1, :] *= -1
            R_new = Vt.T @ U.T
        t_new = mu_b - R_new @ mu_a
        new_dx, new_dy = float(t_new[0]), float(t_new[1])
        new_dyaw = math.atan2(float(R_new[1, 0]), float(R_new[0, 0]))
        step_xy = math.hypot(new_dx - dx, new_dy - dy)
        step_yaw = abs(wrap_angle(new_dyaw - dyaw))
        dx, dy, dyaw = new_dx, new_dy, new_dyaw
        if step_xy < 1e-4 and step_yaw < 1e-4:
            break

    # Final quality metrics
    c, s = math.cos(dyaw), math.sin(dyaw)
    R = np.array([[c, -s], [s, c]], dtype=np.float64)
    aligned = live_v.astype(np.float64) @ R.T + np.array([dx, dy], dtype=np.float64)
    dists, _ = tree.query(aligned, workers=1)
    inliers_15 = dists <= 0.15
    inliers_20 = dists <= 0.20
    inlier_ratio_15 = float(np.mean(inliers_15))
    inlier_ratio_20 = float(np.mean(inliers_20))
    inl_dists = dists[inliers_15]
    med_err = float(np.median(inl_dists)) if len(inl_dists) else 9.99
    p80_err = float(np.percentile(inl_dists, 80)) if len(inl_dists) else 9.99
    rmse = float(np.sqrt(np.mean(inl_dists ** 2))) if len(inl_dists) else 9.99

    return {
        "dx": round(dx, 4),
        "dy": round(dy, 4),
        "dyaw": round(wrap_angle(dyaw), 5),
        "dyaw_deg": round(math.degrees(wrap_angle(dyaw)), 2),
        "live_pts": int(len(live_v)),
        "inlier_ratio_15cm": round(inlier_ratio_15, 4),
        "inlier_ratio_20cm": round(inlier_ratio_20, 4),
        "median_err_m": round(med_err, 4),
        "p80_err_m": round(p80_err, 4),
        "rmse_m": round(rmse, 4),
    }


def transform_pose_ref_to_new(pose_ref: List[float], dx: float, dy: float, dyaw: float) -> List[float]:
    """Given p_ref = R(dyaw)*p_new + [dx, dy], compute p_new = R(-dyaw)*(p_ref - [dx, dy])."""
    c, s = math.cos(-dyaw), math.sin(-dyaw)
    rx = float(pose_ref[0]) - dx
    ry = float(pose_ref[1]) - dy
    nx = c * rx - s * ry
    ny = s * rx + c * ry
    nz = float(pose_ref[2])
    nyaw = wrap_angle(float(pose_ref[3]) - dyaw)
    return [round(nx, 3), round(ny, 3), round(nz, 3), round(nyaw, 4)]


def transform_config_to_new_start(
    ref_cfg: Dict[str, Any],
    dx: float,
    dy: float,
    dyaw: float,
    live_xy: np.ndarray,
    fit_info: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Transform corridor_waypoints, targets, and geofence from reference frame to new start frame."""
    import copy
    from scipy.spatial import cKDTree

    cfg = copy.deepcopy(ref_cfg)
    home_z = float(cfg["home_pose"][2])
    cfg["home_pose"] = [0.0, 0.0, home_z, 0.0]

    # Transform all reference corridor waypoints
    ref_wps = [transform_pose_ref_to_new(wp, dx, dy, dyaw) for wp in ref_cfg["corridor_waypoints"]]

    # Check if new start (0,0) is offset from transformed ref_wps[0]; if so, add smooth approach waypoints!
    entry = ref_wps[0]
    d_entry = math.hypot(entry[0], entry[1])
    approach_wps: List[List[float]] = [[0.0, 0.0, home_z, 0.0]]
    if d_entry > 0.45:
        n_seg = max(1, int(math.ceil(d_entry / 0.90)))
        heading = math.atan2(entry[1], entry[0])
        for k in range(1, n_seg):
            frac = k / n_seg
            approach_wps.append([round(entry[0] * frac, 3), round(entry[1] * frac, 3), home_z, round(heading, 4)])
        # Index shift for all target corridor_index values!
        idx_shift = len(approach_wps)
        new_wps = approach_wps + ref_wps
    else:
        idx_shift = 0
        new_wps = [[0.0, 0.0, home_z, 0.0]] + ref_wps[1:]

    # Check live obstacle clearance along approach_wps + first 2 ref_wps
    live_tree = cKDTree(voxelize_2d(live_xy, res=0.05))
    min_approach_clr = 9.99
    for wp in new_wps[: idx_shift + 2]:
        d_obs, _ = live_tree.query([wp[0], wp[1]])
        min_approach_clr = min(min_approach_clr, float(d_obs))

    cfg["corridor_waypoints"] = new_wps

    # Transform targets
    for tid, tcfg in cfg["targets"].items():
        tcfg["pose"] = transform_pose_ref_to_new(tcfg["pose"], dx, dy, dyaw)
        tcfg["corridor_index"] = int(tcfg["corridor_index"]) + idx_shift

    # Transform geofence corners + pad to include [0, 0] and all waypoints/targets safely
    rf = ref_cfg["safety"]["geofence"]
    corners = [
        transform_pose_ref_to_new([cx, cy, 1.0, 0.0], dx, dy, dyaw)
        for cx in (rf["x_min"], rf["x_max"])
        for cy in (rf["y_min"], rf["y_max"])
    ]
    all_x = [c[0] for c in corners] + [w[0] for w in new_wps] + [t["pose"][0] for t in cfg["targets"].values()] + [0.0]
    all_y = [c[1] for c in corners] + [w[1] for w in new_wps] + [t["pose"][1] for t in cfg["targets"].values()] + [0.0]
    cfg["safety"]["geofence"] = {
        "x_min": round(min(all_x) - 0.8, 2),
        "x_max": round(max(all_x) + 0.8, 2),
        "y_min": round(min(all_y) - 0.8, 2),
        "y_max": round(max(all_y) + 0.8, 2),
        "z_min": rf["z_min"],
        "z_max": rf["z_max"],
    }

    cfg["auto_relocalization"] = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "new_start_in_ref": {"dx": dx, "dy": dy, "dyaw_deg": fit_info["dyaw_deg"]},
        "inlier_ratio_15cm": fit_info["inlier_ratio_15cm"],
        "median_err_m": fit_info["median_err_m"],
        "approach_min_clearance_m": round(min_approach_clr, 3),
        "idx_shift": idx_shift,
    }
    return cfg, {"idx_shift": idx_shift, "d_to_old_start_m": round(d_entry, 3), "approach_min_clearance_m": round(min_approach_clr, 3)}


def render_verification_png(
    prior_xy: np.ndarray,
    live_xy: np.ndarray,
    fit: Dict[str, Any],
    ref_cfg: Dict[str, Any],
    passed: bool,
    out_png: pathlib.Path,
) -> None:
    dx, dy, dyaw = fit["dx"], fit["dy"], fit["dyaw"]
    c, s = math.cos(dyaw), math.sin(dyaw)
    R = np.array([[c, -s], [s, c]], dtype=np.float32)
    live_aligned = live_xy.astype(np.float32) @ R.T + np.array([dx, dy], dtype=np.float32)

    all_pts = np.vstack([prior_xy, live_aligned])
    xmin, ymin = float(all_pts[:, 0].min()) - 1.5, float(all_pts[:, 1].min()) - 1.5
    xmax, ymax = float(all_pts[:, 0].max()) + 1.5, float(all_pts[:, 1].max()) + 1.5
    scale = 45.0  # pixels per meter
    W = max(640, min(1600, int((xmax - xmin) * scale)))
    H = max(480, min(1100, int((ymax - ymin) * scale)))
    scale = min((W - 40) / max(1e-3, xmax - xmin), (H - 80) / max(1e-3, ymax - ymin))

    img = np.full((H, W, 3), (14, 19, 17), dtype=np.uint8)

    def to_px(x: float, y: float) -> Tuple[int, int]:
        px = int(20 + (x - xmin) * scale)
        py = int(H - 20 - (y - ymin) * scale)
        return px, py

    # Prior map walls (light gray)
    for x, y in prior_xy:
        px, py = to_px(float(x), float(y))
        if 0 <= px < W and 0 <= py < H:
            img[py, px] = (145, 155, 150)

    # Live aligned scan (bright emerald green)
    for x, y in live_aligned:
        px, py = to_px(float(x), float(y))
        if 1 <= px < W - 1 and 1 <= py < H - 1:
            cv2.circle(img, (px, py), 1, (80, 245, 160), -1)

    # Reference corridor + 3 targets (in ref frame)
    wps = ref_cfg["corridor_waypoints"]
    for i in range(1, len(wps)):
        cv2.line(img, to_px(wps[i - 1][0], wps[i - 1][1]), to_px(wps[i][0], wps[i][1]), (220, 150, 70), 2)
    # Approach line from NEW start to old start
    cv2.line(img, to_px(dx, dy), to_px(wps[0][0], wps[0][1]), (255, 220, 60), 2)

    for tid, tcfg in ref_cfg["targets"].items():
        tx, ty = tcfg["pose"][0], tcfg["pose"][1]
        p = to_px(tx, ty)
        cv2.circle(img, p, 6, (70, 90, 255), -1)
        cv2.putText(img, f"T{tid}", (p[0] + 8, p[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 170, 255), 2)

    # Old start (yellow) & New detected start (cyan + heading arrow)
    p_old = to_px(0.0, 0.0)
    cv2.circle(img, p_old, 6, (60, 220, 255), -1)
    cv2.putText(img, "OLD_0", (p_old[0] + 8, p_old[1] + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (60, 220, 255), 1)

    p_new = to_px(dx, dy)
    p_tip = to_px(dx + 0.9 * math.cos(dyaw), dy + 0.9 * math.sin(dyaw))
    cv2.circle(img, p_new, 7, (255, 255, 80), -1)
    cv2.arrowedLine(img, p_new, p_tip, (255, 255, 80), 2, tipLength=0.35)
    cv2.putText(img, "NEW_START", (p_new[0] + 10, p_new[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 100), 2)

    # Banner
    status = "PASS" if passed else "FAIL"
    color = (100, 255, 160) if passed else (80, 90, 255)
    cv2.rectangle(img, (0, 0), (W, 44), (10, 14, 12), -1)
    text = (
        f"[{status}] NewStart in Ref: dx={dx:+.2f}m dy={dy:+.2f}m dyaw={fit['dyaw_deg']:+.1f}deg | "
        f"inlier15={fit['inlier_ratio_15cm']*100:.1f}% med={fit['median_err_m']*100:.1f}cm"
    )
    cv2.putText(img, text, (12, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.56, color, 2)
    cv2.imwrite(str(out_png), img)


def capture_live_wall_points(
    timeout_s: float = 8.0,
    accum_s: float = 1.5,
    z_min: float = 0.25,
    z_max: float = 1.85,
    require_map_frame: bool = False,
) -> Tuple[np.ndarray, str]:
    """Capture stationary LiDAR wall points from ROS (cloud_map -> cloud_registered -> /livox/lidar)."""
    import rospy
    from sensor_msgs import point_cloud2
    from sensor_msgs.msg import PointCloud2

    rospy.init_node("localize_start_against_prior", anonymous=True)
    pts_list: List[np.ndarray] = []
    source_topic = {"name": ""}
    first_t = {"t": None}

    def _cb_pc2(msg, tname):
        if source_topic["name"] and source_topic["name"] != tname:
            return
        arr = np.asarray(list(point_cloud2.read_points(msg, field_names=("x", "y", "z"), skip_nans=True)), dtype=np.float32)
        if arr.size == 0:
            return
        source_topic["name"] = tname
        if first_t["t"] is None:
            first_t["t"] = time.monotonic()
        pts_list.append(arr)

    subs = [
        rospy.Subscriber("/riskmap_lidar/cloud_map", PointCloud2, lambda m: _cb_pc2(m, "/riskmap_lidar/cloud_map"), queue_size=2),
    ]
    if not require_map_frame:
        subs.append(
            rospy.Subscriber("/riskmap_lio/cloud_registered", PointCloud2, lambda m: _cb_pc2(m, "/riskmap_lio/cloud_registered"), queue_size=2)
        )
        try:
            from livox_ros_driver2.msg import CustomMsg

            def _cb_livox(msg):
                if source_topic["name"] and source_topic["name"] != "/livox/lidar":
                    return
                arr = np.array([[p.x, p.y, p.z] for p in msg.points], dtype=np.float32)
                if arr.size == 0:
                    return
                source_topic["name"] = "/livox/lidar"
                if first_t["t"] is None:
                    first_t["t"] = time.monotonic()
                pts_list.append(arr)

            subs.append(rospy.Subscriber("/livox/lidar", CustomMsg, _cb_livox, queue_size=5))
        except Exception:
            pass

    deadline = time.monotonic() + timeout_s
    while not rospy.is_shutdown() and time.monotonic() < deadline:
        if first_t["t"] is not None and (time.monotonic() - first_t["t"]) >= accum_s:
            break
        time.sleep(0.1)

    for sub in subs:
        sub.unregister()

    if not pts_list:
        raise RuntimeError("No LiDAR point cloud received on /riskmap_lidar/cloud_map, /riskmap_lio/cloud_registered, or /livox/lidar")

    all_pts = np.vstack(pts_list)
    r = np.hypot(all_pts[:, 0], all_pts[:, 1])
    mask = (all_pts[:, 2] >= z_min) & (all_pts[:, 2] <= z_max) & (r >= 0.45) & (r <= 14.0)
    wall_xy = all_pts[mask, :2]
    return voxelize_2d(wall_xy, res=0.05), source_topic["name"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prior", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/prior_maps/prior_map_20261209.npz")
    ap.add_argument("--ref-config", default="/home/nvidia/28com_uav_riskmap/src/riskmap_uav_experiment/config/inspection_targets_ref_20261209.yaml")
    ap.add_argument("--write-config", default="", help="Output YAML path (only written if quality gates PASS)")
    ap.add_argument("--out-png", default="/tmp/start_alignment_verify.png")
    ap.add_argument("--out-json", default="/tmp/start_alignment_result.json")
    ap.add_argument("--min-inlier", type=float, default=0.70)
    ap.add_argument("--max-med-err", type=float, default=0.07)
    ap.add_argument("--min-clearance", type=float, default=0.35)
    ap.add_argument("--require-map-frame", action="store_true", help="Only accept /riskmap_lidar/cloud_map (exact PX4 map frame)")
    ap.add_argument("--live-npz", default="", help="Optional offline .npz live scan for testing without ROS")
    args = ap.parse_args()

    prior_data = np.load(args.prior)
    prior_xy = prior_data["wall_2d"].astype(np.float32)
    z_range = prior_data["z_range"] if "z_range" in prior_data else np.array([0.25, 1.85])
    ref_cfg = yaml.safe_load(pathlib.Path(args.ref_config).read_text(encoding="utf-8"))

    t_start = time.monotonic()
    if args.live_npz:
        live_xy = np.load(args.live_npz)["live_2d"].astype(np.float32)
        src_topic = args.live_npz
    else:
        live_xy, src_topic = capture_live_wall_points(
            timeout_s=10.0, accum_s=1.8, z_min=float(z_range[0]), z_max=float(z_range[1]),
            require_map_frame=args.require_map_frame,
        )

    print(f"[localize] Captured {len(live_xy)} live 2D wall pts from {src_topic} ({time.monotonic()-t_start:.2f}s)", flush=True)

    # Full 360-deg global search within reasonable open-area/door bounds around old start!
    peaks = coarse_match_se2(
        prior_xy,
        live_xy,
        res=0.05,
        yaw_min_deg=-180.0,
        yaw_max_deg=180.0,
        yaw_step_deg=2.0,
        search_bounds_xy=(-6.0, 5.0, -5.0, 5.0),
    )
    if not peaks:
        print("[localize] ERROR: No coarse match candidates found!", file=sys.stderr)
        return 1

    # Refine top 3 distinct peaks with ICP & pick best by inlier_ratio - 2*median_err
    refined = []
    for pk in peaks[:3]:
        r = refine_icp_2d(prior_xy, live_xy, pk["dx"], pk["dy"], pk["dyaw"])
        r["coarse_score"] = pk["coarse_score"]
        refined.append(r)
    refined.sort(key=lambda r: (r["inlier_ratio_15cm"] - 2.0 * r["median_err_m"]), reverse=True)
    best = refined[0]
    runner_up = refined[1] if len(refined) > 1 else None
    margin = round(best["inlier_ratio_15cm"] - runner_up["inlier_ratio_15cm"], 4) if runner_up else 1.0

    new_cfg, tf_meta = transform_config_to_new_start(ref_cfg, best["dx"], best["dy"], best["dyaw"], live_xy, best)

    fail_reasons = []
    if best["inlier_ratio_15cm"] < args.min_inlier:
        fail_reasons.append(f"inlier_ratio_15cm={best['inlier_ratio_15cm']} < {args.min_inlier}")
    if best["median_err_m"] > args.max_med_err:
        fail_reasons.append(f"median_err_m={best['median_err_m']} > {args.max_med_err}")
    if margin < 0.05 and runner_up is not None and best["inlier_ratio_15cm"] < 0.85:
        fail_reasons.append(f"ambiguous_peak_margin={margin}")
    if tf_meta["approach_min_clearance_m"] < args.min_clearance:
        fail_reasons.append(f"approach_min_clearance_m={tf_meta['approach_min_clearance_m']} < {args.min_clearance}")

    passed = len(fail_reasons) == 0
    render_verification_png(prior_xy, live_xy, best, ref_cfg, passed, pathlib.Path(args.out_png))

    summary = {
        "passed": passed,
        "fail_reasons": fail_reasons,
        "source_topic": src_topic,
        "elapsed_s": round(time.monotonic() - t_start, 2),
        "best_fit": best,
        "runner_up": runner_up,
        "uniqueness_margin": margin,
        "transform_meta": tf_meta,
        "new_targets": {tid: t["pose"] for tid, t in new_cfg["targets"].items()},
        "new_geofence": new_cfg["safety"]["geofence"],
        "verify_png": args.out_png,
    }
    pathlib.Path(args.out_json).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)

    if passed and args.write_config:
        new_cfg["calibrated"] = True
        pathlib.Path(args.write_config).write_text(
            yaml.safe_dump(new_cfg, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )
        print(f"[localize] PASS -> wrote updated calibrated config to {args.write_config}", flush=True)
    elif args.write_config:
        print(f"[localize] FAIL -> REFUSED to overwrite {args.write_config}: {fail_reasons}", file=sys.stderr, flush=True)

    return 0 if passed else 2


if __name__ == "__main__":
    sys.exit(main())
