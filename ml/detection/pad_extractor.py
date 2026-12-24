"""Module D — Detected Reagent Pad Cropping & Export.

Writes each cropped pad into a separate output directory under data/exports/vision/.
Never modifies original uploaded strip images.
"""

from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np


def extract_detected_pads(
    original_bgr: np.ndarray,
    detections: List[Dict],
    output_dir: str | Path,
    relative_to: Optional[Path] = None,
) -> List[Dict]:
    """Crop each detected pad bounding box and store it as an individual PNG file."""
    if not detections:
        return []

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    img_h, img_w = original_bgr.shape[:2]

    extracted: List[Dict] = []
    for det in detections:
        pad_index = int(det.get("pad_index", len(extracted) + 1))
        x1, y1, x2, y2 = [int(round(v)) for v in det["bbox"]]

        x1 = max(0, min(img_w - 1, x1))
        y1 = max(0, min(img_h - 1, y1))
        x2 = max(x1 + 1, min(img_w, x2))
        y2 = max(y1 + 1, min(img_h, y2))

        crop = original_bgr[y1:y2, x1:x2]
        filename = f"pad_{pad_index:02d}.png"
        crop_file = out_path / filename
        cv2.imwrite(str(crop_file), crop)

        if relative_to is not None:
            try:
                display_path = crop_file.resolve().relative_to(relative_to.resolve()).as_posix()
            except ValueError:
                display_path = crop_file.as_posix()
        else:
            display_path = crop_file.as_posix()

        extracted.append(
            {
                "pad_index": pad_index,
                "bbox": [x1, y1, x2, y2],
                "class_label": det.get("class_label", "pad"),
                "confidence": det.get("confidence", 0.0),
                "crop_path": display_path,
                "crop_width": int(crop.shape[1]),
                "crop_height": int(crop.shape[0]),
            }
        )

    return extracted
