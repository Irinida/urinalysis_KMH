"""Classical CV Periodic Square-Pad Auto-Labeler for Roche Combur 10 Strips.

Discovers the strip axis from strong square coloured reagent pads (yellow/orange/
green/teal/amber) which stand out cleanly against BOTH white paper towel and dark
granite lab benches, then locks onto the periodic pad spacing (11 squares: 10 test
pads + 1 top white tip pad) using edge/gradient autocorrelation along the strip axis.

Generates:
  - YOLO .txt label files ONLY for high-confidence candidates
  - Visual verification contact sheets in data/exports/dataset_qa/autolabel_sheets/
    so EVERY candidate can be inspected and bad fits rejected before training YOLOv8.
"""

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
YOLO_ROOT = PROJECT_ROOT / "data" / "annotation" / "yolo_combur10"
IMAGES_DIR = YOLO_ROOT / "images" / "raw"
LABELS_DIR = YOLO_ROOT / "labels" / "raw"
SHEETS_DIR = PROJECT_ROOT / "data" / "exports" / "dataset_qa" / "autolabel_sheets"

EXPECTED_TOTAL_PADS = 11


def _find_colored_pad_candidates(bgr: np.ndarray) -> List[Tuple[float, float, float, float, float]]:
    """Return list of (cx, cy, w, h, area) for square-ish saturated reagent pad blobs."""
    h_img, w_img = bgr.shape[:2]
    min_side = min(h_img, w_img)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    s_ch = hsv[:, :, 1]
    v_ch = hsv[:, :, 2]

    # Mask moderately saturated pixels (yellow, green, teal, orange, amber, brown)
    mask = ((s_ch >= 42) & (v_ch >= 35)).astype(np.uint8) * 255
    k = max(3, int(round(min_side * 0.005)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_pad = min_side * 0.025
    max_pad = min_side * 0.14

    cands = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < (min_pad * min_pad * 0.45):
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw < min_pad or bh < min_pad or bw > max_pad or bh > max_pad:
            continue
        aspect = max(bw, bh) / max(1.0, min(bw, bh))
        if aspect > 1.75:
            continue
        extent = area / max(1.0, float(bw * bh))
        if extent < 0.45:
            continue
        # Reject huge background objects near bottom biohazard bin by checking saturation uniformity
        roi_h = hsv[y:y+bh, x:x+bw, 0]
        if float(np.std(roi_h)) > 35.0:
            continue
        cands.append((x + bw / 2.0, y + bh / 2.0, float(bw), float(bh), float(area)))
    return cands


def _fit_collinear_strip_group(
    cands: List[Tuple[float, float, float, float, float]],
    img_w: int,
    img_h: int,
) -> Optional[Tuple[List[Tuple[float, float, float, float, float]], np.ndarray, np.ndarray]]:
    """Find the largest collinear subset of square-ish coloured pads with consistent size."""
    if len(cands) < 2:
        return None

    pts = np.array([(c[0], c[1]) for c in cands], dtype=np.float64)
    sizes = np.array([0.5 * (c[2] + c[3]) for c in cands], dtype=np.float64)
    med_size_tol = 0.42

    best_inliers: List[int] = []
    best_origin = None
    best_dir = None
    best_score = -1.0

    # Exhaustive pair RANSAC (fast: typically 3–15 candidates)
    n = len(cands)
    for i in range(n):
        for j in range(i + 1, n):
            vec = pts[j] - pts[i]
            dist = float(np.linalg.norm(vec))
            if dist < 15.0:
                continue
            d = vec / dist
            # Must be roughly compatible pad sizes
            avg_s = 0.5 * (sizes[i] + sizes[j])
            if abs(sizes[i] - sizes[j]) / max(1.0, avg_s) > med_size_tol:
                continue

            # Perpendicular distance to line
            rel = pts - pts[i]
            perp = np.abs(rel[:, 0] * (-d[1]) + rel[:, 1] * d[0])
            size_ok = np.abs(sizes - avg_s) / max(1.0, avg_s) <= 0.45
            inliers = [k for k in range(n) if perp[k] <= max(10.0, avg_s * 0.48) and size_ok[k]]

            if len(inliers) < 2:
                continue

            # Prefer strips spanning closer to the center of image (avoid edge clutter/bins)
            inlier_pts = pts[inliers]
            center_dist = float(np.linalg.norm(inlier_pts.mean(axis=0) - np.array([img_w / 2.0, img_h / 2.0])))
            center_bonus = max(0.3, 1.0 - center_dist / max(img_w, img_h))
            proj = rel[inliers] @ d
            span = float(proj.max() - proj.min())
            score = len(inliers) * 10.0 + center_bonus * 2.0 - 0.001 * abs(span - min(img_w, img_h))
            if score > best_score:
                best_score = score
                best_inliers = inliers
                best_origin = inlier_pts.mean(axis=0)
                # PCA refit direction
                centered = inlier_pts - best_origin
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                best_dir = vt[0]

    if best_origin is None or best_dir is None or len(best_inliers) < 3:
        return None

    inlier_cands = [cands[k] for k in best_inliers]
    return inlier_cands, best_origin, best_dir


def _snap_periodic_pad_grid(
    bgr: np.ndarray,
    inlier_cands: List[Tuple[float, float, float, float, float]],
    origin: np.ndarray,
    direction: np.ndarray,
) -> Optional[Dict]:
    """Infer exact pitch & 11 pad centers along the fitted strip axis using both
    inlier coloured pad projections and perpendicular ridge gradient energy."""
    h_img, w_img = bgr.shape[:2]
    d = direction / np.linalg.norm(direction)
    # Orient d from bottom-to-top (for portrait) or right-to-left (handle -> tip normalized later)
    if abs(d[1]) >= abs(d[0]) and d[1] > 0:
        d = -d
    elif abs(d[0]) > abs(d[1]) and d[0] > 0:
        d = -d

    perp_vec = np.array([-d[1], d[0]], dtype=np.float64)
    med_pad_w = float(np.median([0.5 * (c[2] + c[3]) for c in inlier_cands]))
    proj_vals = np.array([np.dot(np.array([c[0], c[1]]) - origin, d) for c in inlier_cands])

    # Build 1D strip profile along axis from -max_len to +max_len
    max_half = int(max(h_img, w_img) * 0.65)
    t_coords = np.arange(-max_half, max_half + 1, dtype=np.float64)
    sample_half_w = max(6, int(round(med_pad_w * 0.42)))
    offsets = np.linspace(-sample_half_w, sample_half_w, 15)

    xs = origin[0] + t_coords[:, None] * d[0] + offsets[None, :] * perp_vec[0]
    ys = origin[1] + t_coords[:, None] * d[1] + offsets[None, :] * perp_vec[1]
    in_bounds = (xs >= 0) & (xs < w_img - 1) & (ys >= 0) & (ys < h_img - 1)
    xs_c = np.clip(xs, 0, w_img - 1).astype(np.float32)
    ys_c = np.clip(ys, 0, h_img - 1).astype(np.float32)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    strip_gray = cv2.remap(gray, xs_c, ys_c, cv2.INTER_LINEAR)
    profile_luma = strip_gray.mean(axis=1)
    # 1D gradient along strip axis captures bright plastic divider ridges between pads!
    grad_1d = np.abs(np.gradient(profile_luma))
    grad_1d = np.convolve(grad_1d, np.ones(3) / 3.0, mode="same")

    # Mask valid t range
    valid_t = in_bounds.all(axis=1)

    # Estimate pitch from pairwise differences of coloured pad centers & expected ratio to pad size
    # On Roche Combur 10, pitch is typically ~1.30x - 1.75x of pad side!
    pitch_min = med_pad_w * 1.18
    pitch_max = med_pad_w * 1.90
    pitch_candidates = np.linspace(pitch_min, pitch_max, 90)

    # Also build edge energy profile across candidate pitch/start maximizing:
    #  1) alignment of coloured pad centers to integer slots k*pitch + t0
    #  2) low variance/flatness inside pad centers + high gradient at slot boundaries (+/- 0.35..0.55 pitch)
    # First normalize grad inside strip neighborhood
    min_pt, max_pt = float(proj_vals.min()), float(proj_vals.max())

    # Search best (pitch, start_t) placing all coloured inliers within [0..10] slots
    best_grid = None
    best_score = -1e18

    for pitch in pitch_candidates:
        # Check span compatibility (10 gaps max)
        if (max_pt - min_pt) > pitch * 10.35:
            continue

        # Phase aligned to median residual of coloured inliers
        phases = np.mod(proj_vals, pitch)
        # Try shifting each inlier as potential slot 0..10
        anchor_t = proj_vals[0]
        for anchor_slot in range(EXPECTED_TOTAL_PADS):
            start_t = anchor_t - anchor_slot * pitch
            end_t = start_t + (EXPECTED_TOTAL_PADS - 1) * pitch
            # Quick bounds check
            if start_t < -max_half + med_pad_w or end_t > max_half - med_pad_w:
                continue

            # Check inlier alignment error
            slot_indices = np.round((proj_vals - start_t) / pitch)
            if np.any(slot_indices < 0) or np.any(slot_indices >= EXPECTED_TOTAL_PADS):
                continue
            errs = np.abs(proj_vals - (start_t + slot_indices * pitch))
            if float(errs.max()) > pitch * 0.28:
                continue

            slot_ts = start_t + np.arange(EXPECTED_TOTAL_PADS) * pitch
            idx_centers = np.round(slot_ts - t_coords[0]).astype(int)
            if np.any(idx_centers < 0) or np.any(idx_centers >= len(t_coords)):
                continue
            if not np.all(valid_t[idx_centers]):
                continue

            # Border divider gradient score (10 gaps halfway between consecutive pad centers)
            mid_ts = start_t + (np.arange(EXPECTED_TOTAL_PADS - 1) + 0.5) * pitch
            idx_mids = np.clip(np.round(mid_ts - t_coords[0]).astype(int), 0, len(t_coords) - 1)
            # Sample local peak in small window around divider midpoint & subtract center gradient
            divider_energy = float(np.mean([
                grad_1d[max(0, m - 2):min(len(grad_1d), m + 3)].max() for m in idx_mids
            ]))
            center_energy = float(np.mean([
                grad_1d[max(0, c - 2):min(len(grad_1d), c + 3)].mean() for c in idx_centers
            ]))

            # Look for plain white plastic handle extending PAST one end (confirm orientation handle -> tip)
            handle_dist = np.arange(int(round(0.9 * pitch)), int(round(2.4 * pitch)), max(2, int(round(pitch * 0.25))))
            idx_before = np.clip(np.round(start_t - handle_dist - t_coords[0]).astype(int), 0, len(t_coords) - 1)
            idx_after = np.clip(np.round(end_t + handle_dist - t_coords[0]).astype(int), 0, len(t_coords) - 1)
            sat_strip = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[:, :, 1].astype(np.float32)
            strip_sat = cv2.remap(sat_strip, xs_c, ys_c, cv2.INTER_LINEAR).mean(axis=1)

            # Handle region is brighter than dark bg AND low saturation AND low gradient (smooth plastic)
            smooth_before = float(np.mean(profile_luma[idx_before]) - 1.2 * np.mean(grad_1d[idx_before]) - 0.8 * np.mean(strip_sat[idx_before]))
            smooth_after = float(np.mean(profile_luma[idx_after]) - 1.2 * np.mean(grad_1d[idx_after]) - 0.8 * np.mean(strip_sat[idx_after]))
            handle_contrast = abs(smooth_before - smooth_after)

            # Check pad centers have higher saturation/color variety than divider gaps
            pad_sat = float(np.mean(strip_sat[idx_centers]))
            mid_sat = float(np.mean(strip_sat[idx_mids]))
            sat_contrast = pad_sat - mid_sat

            # Pad alignment penalty
            err_penalty = float(np.mean(errs)) / pitch

            score = (divider_energy - 0.9 * center_energy) * 1.4 + sat_contrast * 0.35 + handle_contrast * 0.08 - err_penalty * 20.0
            if score > best_score:
                best_score = score
                # Determine handle end (whichever side is smoother/brighter white plastic)
                flip_order = smooth_after > smooth_before
                ordered_ts = slot_ts[::-1] if flip_order else slot_ts
                best_grid = {
                    "pitch": float(pitch),
                    "pad_side": float(med_pad_w),
                    "slot_ts": ordered_ts,
                    "score": float(score),
                    "mean_err_px": float(np.mean(errs)),
                    "divider_energy": float(divider_energy),
                    "center_energy": float(center_energy),
                    "sat_contrast": float(sat_contrast),
                    "handle_flipped": bool(flip_order),
                }

    if best_grid is None:
        return None

    # Build 11 axis-aligned YOLO bounding boxes in pixel coords
    pad_w = best_grid["pitch"] * 0.66
    pad_h = best_grid["pitch"] * 0.60
    is_horiz = abs(d[0]) > abs(d[1])
    bw = pad_h if is_horiz else pad_w
    bh = pad_w if is_horiz else pad_h

    boxes = []
    for cls_id, t_val in enumerate(best_grid["slot_ts"]):
        cx = float(origin[0] + t_val * d[0])
        cy = float(origin[1] + t_val * d[1])
        x1 = max(0.0, cx - bw / 2.0)
        y1 = max(0.0, cy - bh / 2.0)
        x2 = min(float(w_img), cx + bw / 2.0)
        y2 = min(float(h_img), cy + bh / 2.0)
        boxes.append({
            "cls": cls_id,
            "cx": (x1 + x2) / 2.0,
            "cy": (y1 + y2) / 2.0,
            "w": x2 - x1,
            "h": y2 - y1,
            "bbox": [x1, y1, x2, y2],
        })

    return {
        "boxes": boxes,
        "inlier_count": len(inlier_cands),
        "score": round(best_grid["score"], 3),
        "mean_err_px": round(best_grid["mean_err_px"], 2),
        "pitch": round(best_grid["pitch"], 2),
        "divider_energy": round(best_grid["divider_energy"], 2),
        "sat_contrast": round(best_grid["sat_contrast"], 2),
        "handle_flipped": best_grid["handle_flipped"],
    }


def auto_label_image(img_path: Path) -> Optional[Dict]:
    bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        return None
    h_img, w_img = bgr.shape[:2]
    cands = _find_colored_pad_candidates(bgr)
    group = _fit_collinear_strip_group(cands, w_img, h_img)
    if group is None:
        return None
    inliers, origin, direction = group
    grid = _snap_periodic_pad_grid(bgr, inliers, origin, direction)
    if grid is None:
        return None
    grid["img_w"] = w_img
    grid["img_h"] = h_img
    return grid


def render_contact_sheet(entries: List[Tuple[Path, Optional[Dict]]], out_path: Path, cols: int = 5, cell_w: int = 260, cell_h: int = 400) -> None:
    rows = max(1, math.ceil(len(entries) / cols))
    sheet = np.full((rows * cell_h, cols * cell_w, 3), 24, dtype=np.uint8)
    for idx, (img_path, res) in enumerate(entries):
        r, c = divmod(idx, cols)
        bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
        if bgr is None:
            continue
        if res is not None:
            for b in res["boxes"]:
                x1, y1, x2, y2 = [int(round(v)) for v in b["bbox"]]
                col = (247, 85, 168) if b["cls"] == 0 else (238, 211, 34) if b["cls"] == 10 else (166, 184, 20)
                cv2.rectangle(bgr, (x1, y1), (x2, y2), col, 4)
        h, w = bgr.shape[:2]
        scale = min((cell_w - 8) / w, (cell_h - 32) / h)
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
        ox = c * cell_w + (cell_w - nw) // 2
        oy = r * cell_h + 24 + (cell_h - 28 - nh) // 2
        sheet[oy:oy+nh, ox:ox+nw] = resized
        status = f"OK err={res['mean_err_px']:.1f} n={res['inlier_count']}" if res else "FAIL"
        txt_col = (140, 240, 200) if res else (90, 120, 255)
        cv2.putText(sheet, f"{img_path.stem.replace('NT-KAMA-','')} {status}", (c * cell_w + 6, r * cell_h + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.42, txt_col, 1, cv2.LINE_AA)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), sheet)


def main():
    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    # Remove old contact sheets
    for old in SHEETS_DIR.glob("*.png"):
        old.unlink()

    images = sorted(p for p in IMAGES_DIR.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    results: List[Tuple[Path, Optional[Dict]]] = []
    ok_count = 0
    for img_path in images:
        res = auto_label_image(img_path)
        results.append((img_path, res))
        if res is not None:
            ok_count += 1
            w, h = res["img_w"], res["img_h"]
            lines = [
                f"{b['cls']} {b['cx']/w:.6f} {b['cy']/h:.6f} {b['w']/w:.6f} {b['h']/h:.6f}"
                for b in res["boxes"]
            ]
            (LABELS_DIR / f"{img_path.stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Save contact sheets (20 per sheet)
    sheet_size = 20
    sheet_paths = []
    for s_idx in range(0, len(results), sheet_size):
        chunk = results[s_idx:s_idx + sheet_size]
        sp = SHEETS_DIR / f"sheet_{s_idx // sheet_size + 1:02d}.png"
        render_contact_sheet(chunk, sp)
        sheet_paths.append(str(sp))

    summary = {
        "total_images": len(images),
        "auto_labeled_ok": ok_count,
        "failed": len(images) - ok_count,
        "failed_files": [p.name for p, r in results if r is None],
        "sheets": sheet_paths,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
