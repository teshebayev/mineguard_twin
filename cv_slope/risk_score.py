"""
Slope/Road risk scoring — the weighted formula from ТЗ §7.5 and levels from §7.6.

All component scores are normalized to 0..1 by the analyzer (detect_slope.py);
the weighted sum is reported as 0..100. traffic_exposure comes from the digital
twin (how many trucks currently use the route mapped to this section), so the
twin feeds the CV scoring just as CV events feed the twin.
"""
from typing import Dict, Tuple

# ТЗ §7.5
WEIGHTS = {
    "crack_score":            0.25,
    "rockfall_score":         0.20,
    "road_damage_score":      0.15,
    "dangerous_edge_score":   0.15,
    "wet_zone_score":         0.10,
    "change_detection_score": 0.10,
    "traffic_exposure_score": 0.05,
}


def compute_risk(components: Dict[str, float]) -> Tuple[int, str, Dict[str, float]]:
    """
    components: dict of the 7 component scores, each 0..1 (missing -> 0).
    Returns (risk_score 0..100, risk_level, clamped components).
    """
    clamped = {k: max(0.0, min(1.0, float(components.get(k, 0.0)))) for k in WEIGHTS}
    score = sum(WEIGHTS[k] * clamped[k] for k in WEIGHTS) * 100.0
    return int(round(score)), risk_level_for(score), clamped


def risk_level_for(score: float) -> str:
    """ТЗ §7.6: 0–30 low, 31–60 medium, 61–80 high, 81–100 critical."""
    if score > 80:
        return "critical"
    if score > 60:
        return "high"
    if score > 30:
        return "medium"
    return "low"
