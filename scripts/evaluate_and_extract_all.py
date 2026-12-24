"""Run trained YOLOv8 (data/models/best.pt) + LAB/HSV colour extraction across all ingested images.

Also renders a contact sheet of detections on all 94 real images (highlighting the
previously hard images) so pad-detection quality can be visually audited.
"""

import json
import math
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.database.connection import SessionLocal, init_db
from app.models.entities import ImageRecord
from app.services.feature_service import extract_features_for_image
from app.services.vision_service import run_vision_analysis

OUT_DIR = PROJECT_ROOT / "data" / "exports" / "dataset_qa" / "yolo_all_sheets"


def main():
    init_db()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()

    db = SessionLocal()
    pad_counts = Counter()
    det_statuses = Counter()
    feat_statuses = Counter()
    sheet_items = []
    try:
        imgs = db.scalars(
            select(ImageRecord)
            .where(ImageRecord.image_id.like("IMG-KAMA-%"))
            .order_by(ImageRecord.image_id.asc())
        ).all()
        print(f"Running real YOLOv8 + LAB/HSV extraction on {len(imgs)} ingested images...")

        for img in imgs:
            vis = run_vision_analysis(db, img.image_id)
            feat = extract_features_for_image(db, img.image_id)
            pad_counts[vis.detection.detected_pad_count] += 1
            det_statuses[vis.detection.detection_status] += 1
            feat_statuses[feat.extraction_status] += 1

            ann_path = PROJECT_ROOT / "data" / "exports" / "vision" / img.image_id / "annotated.png"
            sheet_items.append((img.image_id, vis.detection.detected_pad_count, ann_path if ann_path.exists() else PROJECT_ROOT / img.image_path))
    finally:
        db.close()

    # Render compact 24-per-sheet verification grid
    cols, cell_w, cell_h = 6, 220, 340
    chunk_size = 24
    sheets = []
    for s_idx in range(0, len(sheet_items), chunk_size):
        chunk = sheet_items[s_idx:s_idx + chunk_size]
        rows = max(1, math.ceil(len(chunk) / cols))
        canvas = np.full((rows * cell_h, cols * cell_w, 3), 24, dtype=np.uint8)
        for i, (img_id, cnt, p) in enumerate(chunk):
            r, c = divmod(i, cols)
            bgr = cv2.imread(str(p), cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            h, w = bgr.shape[:2]
            sc = min((cell_w - 6) / w, (cell_h - 26) / h)
            nw, nh = max(1, int(w * sc)), max(1, int(h * sc))
            res = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
            ox = c * cell_w + (cell_w - nw) // 2
            oy = r * cell_h + 22 + (cell_h - 24 - nh) // 2
            canvas[oy:oy+nh, ox:ox+nw] = res
            col = (140, 240, 200) if cnt == 11 else (100, 210, 255) if cnt == 10 else (90, 120, 255)
            cv2.putText(canvas, f"{img_id.replace('IMG-KAMA-','')} n={cnt}", (c * cell_w + 5, r * cell_h + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, 1, cv2.LINE_AA)
        sp = OUT_DIR / f"yolo_sheet_{s_idx // chunk_size + 1:02d}.png"
        cv2.imwrite(str(sp), canvas)
        sheets.append(str(sp))

    print(json.dumps({
        "total_images": len(sheet_items),
        "pad_count_distribution": dict(sorted(pad_counts.items())),
        "detection_status_counts": dict(det_statuses),
        "feature_extraction_counts": dict(feat_statuses),
        "sheets": sheets,
    }, indent=2))


if __name__ == "__main__":
    main()
