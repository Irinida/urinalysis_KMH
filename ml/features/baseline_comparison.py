"""Module B — Baseline-Referenced Pad Colour Comparison.

Computes physical colour differences between matched pads of the same sample
and same strip (baseline vs reacted):
- Delta L* = L_reacted - L_baseline
- Delta a* = a_reacted - a_baseline
- Delta b* = b_reacted - b_baseline
- CIE76 Euclidean distance (delta_e_76)
- CIEDE2000 perceptual colour distance (delta_e_2000)
- Signed circular Delta H°, Delta S, Delta V

Does NOT compare mismatched strips, mismatched pads, or generate clinical interpretations.
"""

import math
from typing import Dict, Optional


def _circular_delta_degrees(reacted_h: float, baseline_h: float) -> float:
    """Shortest signed angular difference (reacted - baseline) in [-180, 180]."""
    diff = (reacted_h - baseline_h) % 360.0
    if diff > 180.0:
        diff -= 360.0
    return round(float(diff), 3)


def compute_delta_e_76(delta_l: float, delta_a: float, delta_b: float) -> float:
    """CIE76 Euclidean distance in CIE L*a*b* colour space."""
    return math.sqrt(delta_l * delta_l + delta_a * delta_a + delta_b * delta_b)


def compute_delta_e_2000(
    l1: float,
    a1: float,
    b1: float,
    l2: float,
    a2: float,
    b2: float,
    k_l: float = 1.0,
    k_c: float = 1.0,
    k_h: float = 1.0,
) -> float:
    """Standard CIEDE2000 perceptual colour difference (Sharma, Wu, Dalal 2005)."""
    c1 = math.sqrt(a1 * a1 + b1 * b1)
    c2 = math.sqrt(a2 * a2 + b2 * b2)
    c_bar = 0.5 * (c1 + c2)

    c_bar_7 = c_bar ** 7
    pow25_7 = 25.0 ** 7
    g = 0.5 * (1.0 - math.sqrt(c_bar_7 / (c_bar_7 + pow25_7)))

    a1_p = (1.0 + g) * a1
    a2_p = (1.0 + g) * a2
    c1_p = math.sqrt(a1_p * a1_p + b1 * b1)
    c2_p = math.sqrt(a2_p * a2_p + b2 * b2)

    def _hue_angle_deg(b_val: float, a_p: float) -> float:
        if abs(b_val) < 1e-12 and abs(a_p) < 1e-12:
            return 0.0
        angle = math.degrees(math.atan2(b_val, a_p))
        return angle + 360.0 if angle < 0.0 else angle

    h1_p = _hue_angle_deg(b1, a1_p)
    h2_p = _hue_angle_deg(b2, a2_p)

    delta_l_p = l2 - l1
    delta_c_p = c2_p - c1_p

    if c1_p * c2_p == 0.0:
        delta_h_p = 0.0
    else:
        dh = h2_p - h1_p
        if abs(dh) <= 180.0:
            delta_h_p = dh
        elif dh > 180.0:
            delta_h_p = dh - 360.0
        else:
            delta_h_p = dh + 360.0

    delta_H_p = 2.0 * math.sqrt(c1_p * c2_p) * math.sin(math.radians(delta_h_p / 2.0))

    l_bar_p = 0.5 * (l1 + l2)
    c_bar_p = 0.5 * (c1_p + c2_p)

    if c1_p * c2_p == 0.0:
        h_bar_p = h1_p + h2_p
    else:
        h_sum = h1_p + h2_p
        if abs(h1_p - h2_p) <= 180.0:
            h_bar_p = 0.5 * h_sum
        elif h_sum < 360.0:
            h_bar_p = 0.5 * (h_sum + 360.0)
        else:
            h_bar_p = 0.5 * (h_sum - 360.0)

    t = (
        1.0
        - 0.17 * math.cos(math.radians(h_bar_p - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * h_bar_p))
        + 0.32 * math.cos(math.radians(3.0 * h_bar_p + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * h_bar_p - 63.0))
    )

    delta_theta = 30.0 * math.exp(-(((h_bar_p - 275.0) / 25.0) ** 2))
    c_bar_p_7 = c_bar_p ** 7
    r_c = 2.0 * math.sqrt(c_bar_p_7 / (c_bar_p_7 + pow25_7))
    l_minus_50_sq = (l_bar_p - 50.0) ** 2
    s_l = 1.0 + (0.015 * l_minus_50_sq) / math.sqrt(20.0 + l_minus_50_sq)
    s_c = 1.0 + 0.045 * c_bar_p
    s_h = 1.0 + 0.015 * c_bar_p * t
    r_t = -math.sin(math.radians(2.0 * delta_theta)) * r_c

    term_l = delta_l_p / (k_l * s_l)
    term_c = delta_c_p / (k_c * s_c)
    term_h = delta_H_p / (k_h * s_h)

    return math.sqrt(max(0.0, term_l * term_l + term_c * term_c + term_h * term_h + r_t * term_c * term_h))


def compare_pad_features(
    *,
    baseline_strip_id: str,
    reacted_strip_id: str,
    baseline_pad_index: int,
    reacted_pad_index: int,
    baseline_lab: Dict[str, float],
    baseline_hsv: Dict[str, float],
    reacted_lab: Dict[str, float],
    reacted_hsv: Dict[str, float],
    baseline_label: Optional[str] = None,
    reacted_label: Optional[str] = None,
) -> Dict:
    """Compute baseline-referenced colour differences with strict strip and pad-match guards."""
    if baseline_strip_id != reacted_strip_id:
        raise ValueError(
            f"Cannot compare pads from different strips: '{baseline_strip_id}' vs '{reacted_strip_id}'."
        )
    if baseline_pad_index != reacted_pad_index:
        raise ValueError(
            f"Cannot compare mismatched pad indices: baseline pad {baseline_pad_index} vs reacted pad {reacted_pad_index}."
        )
    if (
        baseline_label
        and reacted_label
        and baseline_label.strip().lower() != reacted_label.strip().lower()
    ):
        raise ValueError(
            f"Cannot compare mismatched pad labels at index {reacted_pad_index}: "
            f"'{baseline_label}' vs '{reacted_label}'."
        )

    bl, ba, bb = float(baseline_lab["median_l"]), float(baseline_lab["median_a"]), float(baseline_lab["median_b"])
    rl, ra, rb = float(reacted_lab["median_l"]), float(reacted_lab["median_a"]), float(reacted_lab["median_b"])

    delta_l = rl - bl
    delta_a = ra - ba
    delta_b = rb - bb
    de76 = compute_delta_e_76(delta_l, delta_a, delta_b)
    de2000 = compute_delta_e_2000(bl, ba, bb, rl, ra, rb)

    bh, bs, bv = float(baseline_hsv["median_h"]), float(baseline_hsv["median_s"]), float(baseline_hsv["median_v"])
    rh, rs, rv = float(reacted_hsv["median_h"]), float(reacted_hsv["median_s"]), float(reacted_hsv["median_v"])

    return {
        "delta_l": round(delta_l, 3),
        "delta_a": round(delta_a, 3),
        "delta_b": round(delta_b, 3),
        "delta_e_76": round(de76, 3),
        "delta_e_2000": round(de2000, 3),
        "delta_h": _circular_delta_degrees(rh, bh),
        "delta_s": round(rs - bs, 3),
        "delta_v": round(rv - bv, 3),
        "distance_method": "CIE76 & CIEDE2000 (median CIE L*a*b*)",
    }
