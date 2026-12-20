"""Conflict-aware Dempster-Shafer multi-sensor synergy engine.

Theoretical foundation:
  1. Sensor-specific asymmetric Basic Probability Assignment (BPA) over
     Theta = {Anomaly (A), Normal (N)} with explicit epistemic ignorance m(Theta)
     (Shafer 1976; Appriou 1998): a quiet sensor provides partial negative
     evidence (beta_neg) rather than asserting certainty against failure modes
     outside its physical observability.
  2. Pairwise Jousselme evidence distance & physical cross-modal coupling matrix
     for Deng credibility weighting (Murphy, Decision Support Systems 2000;
     Deng et al., Decision Support Systems 2004).
  3. Orthogonal Dempster combination yielding:
       - dst_belief: fused risk belief Bel(A) in [0, 1]
       - dst_plausibility: Pl(A) = 1 - m(N) in [0, 1]
       - dst_uncertainty: epistemic ignorance m(Theta) in [0, 1]
       - dst_conflict: pairwise conflict coefficient K in [0, 1]
       - synergy_gain: Bel(A) - max_k(r_k) (positive under multi-modal corroboration)
       - synergy_state: 'visual_confirmed' | 'corroborated' | 'single_modal' | 'baseline'
"""
from __future__ import annotations

import math
from typing import Dict, List, Mapping, Optional, Tuple

# Base reliability alpha_0 per physical modality
MODALITY_RELIABILITY: Dict[str, float] = {
    "vibration": 0.82,
    "distance": 0.88,
    "inclination": 0.88,
    "water": 0.85,
    "environment": 0.68,
    "vision": 0.92,
    "fault": 0.86,
}

# Partial negative refutation factor beta_neg: a normal reading on modality A
# partially supports Normal while retaining ignorance about orthogonal failure modes.
MODALITY_BETA_NEG: Dict[str, float] = {
    "vibration": 0.45,
    "distance": 0.48,
    "inclination": 0.48,
    "water": 0.35,
    "environment": 0.30,
    "vision": 0.65,
    "fault": 0.25,
}

# Symmetric physical coupling weights C_ab grounded in tunnel rock/lining mechanics
PHYSICAL_COUPLING: Dict[Tuple[str, str], float] = {
    ("vibration", "distance"): 0.90,
    ("vibration", "inclination"): 0.85,
    ("distance", "inclination"): 0.92,
    ("water", "distance"): 0.82,
    ("water", "inclination"): 0.82,
    ("water", "vibration"): 0.72,
    ("vision", "vibration"): 0.95,
    ("vision", "distance"): 0.95,
    ("vision", "inclination"): 0.95,
    ("vision", "water"): 0.78,
    ("vision", "environment"): 0.55,
    ("environment", "water"): 0.74,
    ("environment", "vibration"): 0.38,
    ("environment", "distance"): 0.40,
    ("environment", "inclination"): 0.40,
}


def coupling_weight(mod_a: str, mod_b: str) -> float:
    if mod_a == mod_b:
        return 0.85
    return PHYSICAL_COUPLING.get((mod_a, mod_b), PHYSICAL_COUPLING.get((mod_b, mod_a), 0.50))


def build_bpa(
    modality: str,
    risk: float,
    *,
    quality: float = 1.0,
    spatial_weight: float = 1.0,
) -> Tuple[float, float, float]:
    """Build (m_A, m_N, m_Theta) BPA tuple for one modality observation."""
    r = max(0.0, min(1.0, float(risk)))
    q = max(0.0, min(1.0, float(quality)))
    sw = max(0.0, min(1.0, float(spatial_weight)))
    alpha = MODALITY_RELIABILITY.get(modality, 0.78) * q * sw
    alpha = max(0.0, min(0.96, alpha))
    beta_neg = MODALITY_BETA_NEG.get(modality, 0.45)
    m_a = alpha * r
    m_n = alpha * beta_neg * (1.0 - r)
    m_theta = max(0.0, 1.0 - m_a - m_n)
    return (m_a, m_n, m_theta)


def jousselme_distance(bpa1: Tuple[float, float, float], bpa2: Tuple[float, float, float]) -> float:
    r"""Exact Jousselme distance on 2^{A,N} \\ {empty} with Jaccard matrix D."""
    da = bpa1[0] - bpa2[0]
    dn = bpa1[1] - bpa2[1]
    dt = bpa1[2] - bpa2[2]
    # d^T D d where D = [[1, 0, 0.5], [0, 1, 0.5], [0.5, 0.5, 1]]
    quad = da * da + dn * dn + dt * dt + da * dt + dn * dt
    return math.sqrt(max(0.0, 0.5 * quad))


def dempster_pair(
    bpa1: Tuple[float, float, float],
    bpa2: Tuple[float, float, float],
) -> Tuple[Tuple[float, float, float], float]:
    """Orthogonal Dempster combination of two BPAs; returns (fused_bpa, conflict_K)."""
    a1, n1, t1 = bpa1
    a2, n2, t2 = bpa2
    conflict = a1 * n2 + n1 * a2
    denom = max(1e-6, 1.0 - conflict)
    m_a = (a1 * a2 + a1 * t2 + t1 * a2) / denom
    m_n = (n1 * n2 + n1 * t2 + t1 * n2) / denom
    m_t = (t1 * t2) / denom
    total = m_a + m_n + m_t
    if total > 0:
        m_a /= total
        m_n /= total
        m_t /= total
    return (m_a, m_n, m_t), conflict


def _combine(
    modality_scores: Mapping[str, float],
    *,
    spatial_weights: Optional[Mapping[str, float]] = None,
    qualities: Optional[Mapping[str, float]] = None,
    alert_threshold: float = 0.35,
) -> Dict[str, object]:
    """Fuse heterogeneous sensor modalities with Deng distance discounting + Dempster rule.

    Returns a rich diagnostic dict suitable for both telemetry logs and 3D frontend display.
    """
    items: List[Tuple[str, float, Tuple[float, float, float]]] = []
    for mod, raw in modality_scores.items():
        if mod == "fault" or raw is None or not math.isfinite(float(raw)):
            continue
        r = max(0.0, min(1.0, float(raw)))
        sw = 1.0 if not spatial_weights else float(spatial_weights.get(mod, 1.0))
        q = 1.0 if not qualities else float(qualities.get(mod, 1.0))
        if not math.isfinite(sw*q) or sw <= 0 or q <= 0:
            continue
        bpa = build_bpa(mod, r, quality=q, spatial_weight=sw)
        items.append((mod, r * min(sw, 1.0) * min(q, 1.0), bpa))

    if not items:
        return {
            "dst_belief": 0.0,
            "dst_plausibility": 1.0,
            "dst_uncertainty": 1.0,
            "dst_conflict": 0.0,
            "max_baseline": 0.0,
            "synergy_gain": 0.0,
            "synergy_state": "baseline",
            "active_modalities": [],
            "modality_weights": {},
            "modality_bpas": {},
        }

    max_baseline = max(r for _, r, _ in items)
    active_mods = [mod for mod, r, _ in items if r >= alert_threshold]

    if len(items) == 1:
        mod, r, bpa = items[0]
        state = "single_modal" if r >= alert_threshold else "baseline"
        return {
            "dst_belief": round(bpa[0], 4),
            "dst_plausibility": round(1.0 - bpa[1], 4),
            "dst_uncertainty": round(bpa[2], 4),
            "dst_conflict": 0.0,
            "max_baseline": round(max_baseline, 4),
            "synergy_gain": round(bpa[0] - max_baseline, 4),
            "synergy_state": state,
            "active_modalities": active_mods,
            "modality_weights": {mod: 1.0},
            "modality_bpas": {mod: [round(x, 4) for x in bpa]},
        }

    # 1. Pairwise Jousselme distance & physical-coupled support (Deng 2004)
    n = len(items)
    supports = [0.0] * n
    pairwise_conflicts: List[float] = []
    active_conflict = 0.0
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            dist = jousselme_distance(items[i][2], items[j][2])
            c_ij = coupling_weight(items[i][0], items[j][0])
            supports[i] += c_ij * (1.0 - dist)
            if j > i:
                _, k_ij = dempster_pair(items[i][2], items[j][2])
                pairwise_conflicts.append(k_ij)
                if items[i][0] in active_mods and items[j][0] in active_mods:
                    active_conflict = max(active_conflict, k_ij)

    eps = 0.05
    total_sup = sum(s + eps for s in supports)
    cred_weights = [(s + eps) / total_sup for s in supports]
    max_conflict = max(pairwise_conflicts) if pairwise_conflicts else 0.0

    # 2. Discount each BPA gently by relative credibility vs max credibility (Shafer discounting)
    #    then combine orthogonally via Dempster's rule (handles both corroboration and single-modal alarms cleanly).
    max_cred = max(cred_weights) if cred_weights else 1.0
    discounted: List[Tuple[float, float, float]] = []
    for (_, _, bpa), w in zip(items, cred_weights):
        # Credibility ratio in [0.65, 1.0] preserves genuine single-modal structural hazards
        # while down-weighting isolated outliers during high conflict.
        factor = 0.65 + 0.35 * (w / max(1e-6, max_cred))
        ma = bpa[0] * factor
        mn = bpa[1] * factor
        mt = max(0.0, 1.0 - ma - mn)
        discounted.append((ma, mn, mt))

    fused = discounted[0]
    for nxt in discounted[1:]:
        fused, _ = dempster_pair(fused, nxt)

    bel_a = max(0.0, min(1.0, fused[0]))
    pl_a = max(bel_a, min(1.0, 1.0 - fused[1]))
    unc = max(0.0, min(1.0, fused[2]))
    synergy_gain = bel_a - max_baseline

    # Classify synergy regime clearly for operator & 3D frontend
    if len(active_mods) >= 2 and active_conflict >= 0.25:
        state = "discordant"
    elif len(active_mods) >= 2 and synergy_gain <= 0:
        state = "parallel"
    elif "vision" in active_mods and len(active_mods) >= 2:
        state = "visual_confirmed"
    elif len(active_mods) >= 2:
        state = "corroborated"
    elif len(active_mods) == 1:
        state = "single_modal"
    else:
        state = "baseline"

    return {
        "dst_belief": round(bel_a, 4),
        "dst_plausibility": round(pl_a, 4),
        "dst_uncertainty": round(unc, 4),
        "dst_conflict": round(max_conflict, 4),
        "active_conflict": round(active_conflict, 4),
        "max_baseline": round(max_baseline, 4),
        "synergy_gain": round(synergy_gain, 4),
        "synergy_state": state,
        "active_modalities": active_mods,
        "modality_weights": {items[i][0]: round(cred_weights[i], 4) for i in range(n)},
        "modality_bpas": {items[i][0]: [round(x, 4) for x in items[i][2]] for i in range(n)},
    }


def fuse_modalities(
    modality_scores: Mapping[str, float], *,
    spatial_weights: Optional[Mapping[str, float]] = None,
    qualities: Optional[Mapping[str, float]] = None,
    alert_threshold: float = 0.35,
) -> Dict[str, object]:
    """Exact coalition attribution of Bel(A). A fault remains a separate operational alarm."""
    options = dict(spatial_weights=spatial_weights, qualities=qualities, alert_threshold=alert_threshold)
    result = _combine(modality_scores, **options)
    names = list(result["modality_bpas"])
    n = len(names)
    if n > 6:
        raise ValueError("At most six physical modalities are supported")
    values = [0.0] * (1 << n)
    for mask in range(1, (1 << n) - 1):
        subset = {m: modality_scores[m] for i, m in enumerate(names) if mask & (1 << i)}
        values[mask] = _combine(subset, **options)["dst_belief"]
    values[-1] = result["dst_belief"]
    result["shapley"] = {
        m: round(sum((values[mask | (1 << i)] - value) / (n * math.comb(n-1, mask.bit_count()))
                     for mask, value in enumerate(values) if not mask & (1 << i)), 6)
        for i, m in enumerate(names)
    }
    return result
