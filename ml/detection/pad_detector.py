"""Module C — YOLOv8 Reagent Pad Detection Interface.

Strictly loads real trained weights from data/models/best.pt.
If model weights are missing, NEVER fabricates detections — explicitly returns:
  detection_status = "model_not_configured"
  detected_pad_count = 0
  detections = []
"""

import logging
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

EXPECTED_PAD_COUNT = 10
COMPENSATION_PAD_COUNT = 1
EXPECTED_TOTAL_PAD_COUNT = EXPECTED_PAD_COUNT + COMPENSATION_PAD_COUNT  # 11 (10 reagent + COMP)


def _deduplicate_overlapping_boxes(
    detections: List[Dict],
    iou_threshold: float = 0.45,
    min_area_overlap_threshold: float = 0.60,
) -> List[Dict]:
    """Class-agnostic greedy NMS to suppress duplicate boxes around the same pad."""
    if len(detections) <= 1:
        return list(detections)

    ordered = sorted(detections, key=lambda d: float(d.get("confidence", 0.0)), reverse=True)
    kept: List[Dict] = []
    for det in ordered:
        b = det["bbox"]
        area_b = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
        is_duplicate = False
        for kdet in kept:
            kb = kdet["bbox"]
            ix1 = max(b[0], kb[0])
            iy1 = max(b[1], kb[1])
            ix2 = min(b[2], kb[2])
            iy2 = min(b[3], kb[3])
            iw = max(0.0, ix2 - ix1)
            ih = max(0.0, iy2 - iy1)
            inter = iw * ih
            if inter <= 0.0:
                continue
            area_k = max(1.0, (kb[2] - kb[0]) * (kb[3] - kb[1]))
            iou = inter / (area_b + area_k - inter)
            min_frac = inter / min(area_b, area_k)
            if iou >= iou_threshold or min_frac >= min_area_overlap_threshold:
                is_duplicate = True
                break
        if not is_duplicate:
            kept.append(det)
    return kept


def _pad_whiteness_score(image_bgr: np.ndarray, bbox: List[float], scale_factor: float = 1.0) -> Optional[float]:
    """Compute interior whiteness proxy (L* - 1.2 * S*) to distinguish white COMP tip from darker SG pad."""
    h, w = image_bgr.shape[:2]
    x1 = max(0, int(round(bbox[0] * scale_factor)))
    y1 = max(0, int(round(bbox[1] * scale_factor)))
    x2 = min(w, int(round(bbox[2] * scale_factor)))
    y2 = min(h, int(round(bbox[3] * scale_factor)))
    crop = image_bgr[y1:y2, x1:x2]
    if crop.size == 0 or crop.shape[0] < 4 or crop.shape[1] < 4:
        return None
    my = max(1, int(crop.shape[0] * 0.20))
    mx = max(1, int(crop.shape[1] * 0.20))
    interior = crop[my : crop.shape[0] - my, mx : crop.shape[1] - mx]
    if interior.size == 0:
        interior = crop
    f32 = interior.astype(np.float32) / 255.0
    lab = cv2.cvtColor(f32, cv2.COLOR_BGR2LAB)
    hsv = cv2.cvtColor(f32, cv2.COLOR_BGR2HSV)
    med_l = float(np.median(lab[:, :, 0]))
    med_s = float(np.median(hsv[:, :, 1]) * 100.0)
    return med_l - 1.2 * med_s


def _sort_detections_along_strip(
    detections: List[Dict],
    image_bgr: Optional[np.ndarray] = None,
    scale_factor: float = 1.0,
    min_orientation_margin: float = 10.0,
) -> List[Dict]:
    """Order detected pads consistently handle-to-tip (1..N).

    When image_bgr is provided and the strip has >= 10 pads, uses the two end pads
    to orient the Combur 10 Test M handle end (SG, darker/more saturated) at index 1
    and the tip end (COMP, bright neutral white) at index N.
    """
    if len(detections) <= 1:
        for idx, det in enumerate(detections, start=1):
            det["pad_index"] = idx
            det["pad_role"] = "reagent"
        return detections

    centers_x = [(d["bbox"][0] + d["bbox"][2]) / 2.0 for d in detections]
    centers_y = [(d["bbox"][1] + d["bbox"][3]) / 2.0 for d in detections]
    span_x = max(centers_x) - min(centers_x)
    span_y = max(centers_y) - min(centers_y)

    if span_y >= span_x:
        ordered = sorted(detections, key=lambda d: (d["bbox"][1] + d["bbox"][3]) / 2.0)
    else:
        ordered = sorted(detections, key=lambda d: (d["bbox"][0] + d["bbox"][2]) / 2.0)

    if image_bgr is not None and len(ordered) >= EXPECTED_PAD_COUNT:
        score_first = _pad_whiteness_score(image_bgr, ordered[0]["bbox"], scale_factor=scale_factor)
        score_last = _pad_whiteness_score(image_bgr, ordered[-1]["bbox"], scale_factor=scale_factor)
        if score_first is not None and score_last is not None:
            # If the first end pad is clearly whiter than the last end pad, it is the COMP tip -> reverse
            if (score_first - score_last) >= min_orientation_margin:
                ordered.reverse()

    has_comp = len(ordered) == EXPECTED_TOTAL_PAD_COUNT
    for idx, det in enumerate(ordered, start=1):
        det["pad_index"] = idx
        det["pad_role"] = "compensation" if (has_comp and idx == EXPECTED_TOTAL_PAD_COUNT) else "reagent"
    return ordered


def draw_detections_on_copy(image: np.ndarray, detections: List[Dict]) -> np.ndarray:
    """Return a separate annotated copy of the image with bounding boxes and labels."""
    annotated = image.copy()
    for det in detections:
        x1, y1, x2, y2 = [int(round(v)) for v in det["bbox"]]
        pad_idx = det.get("pad_index", 0)
        label = det.get("class_label", "pad")
        conf = det.get("confidence", 0.0)
        text = f"P{pad_idx:02d} {label} ({conf:.2f})"

        cv2.rectangle(annotated, (x1, y1), (x2, y2), (136, 148, 13), 2)
        text_y = max(18, y1 - 6)
        cv2.putText(
            annotated,
            text,
            (x1, text_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (66, 41, 15),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            annotated,
            text,
            (x1, text_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
    return annotated


class YoloPadDetector:
    """Safe lazy-loading wrapper around Ultralytics YOLOv8 for Combur 10 pad detection.

    Accepts either 10 reagent pads or 11 physical pads (10 reagent + 1 white COMP tip pad)
    on Roche Combur 10 Test M strips.
    """

    def __init__(
        self,
        model_path: str | Path,
        conf_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        allow_compensation_pad: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        self.conf_threshold = conf_threshold
        self.iou_threshold = iou_threshold
        self.allow_compensation_pad = allow_compensation_pad
        self._model = None

    @property
    def is_model_present(self) -> bool:
        return self.model_path.exists() and self.model_path.is_file()

    def _empty_result(
        self,
        sample_id: str,
        image_id: str,
        status: str,
        message: str,
    ) -> Dict:
        return {
            "sample_id": sample_id,
            "image_id": image_id,
            "detected_pad_count": 0,
            "expected_pad_count": EXPECTED_PAD_COUNT,
            "detections": [],
            "detection_status": status,
            "model_path": self.model_path.as_posix(),
            "message": message,
        }

    def load_model(self) -> Optional[str]:
        """Attempt to load the trained YOLOv8 weights; return error message on failure."""
        if not self.is_model_present:
            return f"YOLOv8 model weights not found at '{self.model_path.as_posix()}'."

        if self._model is not None:
            return None

        try:
            from ultralytics import YOLO

            self._model = YOLO(str(self.model_path))
            return None
        except Exception as exc:
            logger.exception("Failed to load YOLOv8 weights from %s", self.model_path)
            return f"Failed to load YOLOv8 weights: {exc}"

    def detect(
        self,
        image_bgr: np.ndarray,
        sample_id: str,
        image_id: str,
        scale_factor: float = 1.0,
    ) -> Dict:
        """Run pad detection on a working copy and map coordinates back to original scale."""
        if not self.is_model_present:
            return self._empty_result(
                sample_id=sample_id,
                image_id=image_id,
                status="model_not_configured",
                message=(
                    "Trained YOLOv8 weights are not available at data/models/best.pt. "
                    "No detections have been fabricated."
                ),
            )

        load_error = self.load_model()
        if load_error is not None or self._model is None:
            return self._empty_result(
                sample_id=sample_id,
                image_id=image_id,
                status="model_load_error",
                message=load_error or "Unknown model loading error.",
            )

        try:
            results = self._model.predict(
                source=image_bgr,
                conf=self.conf_threshold,
                iou=self.iou_threshold,
                verbose=False,
            )
        except Exception as exc:
            logger.exception("YOLOv8 inference error for image %s", image_id)
            return self._empty_result(
                sample_id=sample_id,
                image_id=image_id,
                status="inference_error",
                message=f"YOLOv8 inference failed: {exc}",
            )

        raw_detections: List[Dict] = []
        inv_scale = 1.0 / scale_factor if scale_factor and scale_factor > 0 else 1.0

        if results:
            first = results[0]
            names = getattr(first, "names", {}) or {}
            boxes = getattr(first, "boxes", None)
            if boxes is not None:
                for box in boxes:
                    xyxy = box.xyxy[0].tolist()
                    conf = float(box.conf[0].item())
                    cls_id = int(box.cls[0].item())
                    label = str(names.get(cls_id, f"class_{cls_id}"))
                    raw_detections.append(
                        {
                            "bbox": [round(float(v * inv_scale), 2) for v in xyxy],
                            "class_id": cls_id,
                            "class_label": label,
                            "confidence": round(conf, 4),
                        }
                    )

        deduped = _deduplicate_overlapping_boxes(raw_detections, iou_threshold=self.iou_threshold)
        ordered = _sort_detections_along_strip(
            deduped,
            image_bgr=image_bgr,
            scale_factor=scale_factor,
        )
        count = len(ordered)
        valid_counts = (
            {EXPECTED_PAD_COUNT, EXPECTED_TOTAL_PAD_COUNT}
            if self.allow_compensation_pad
            else {EXPECTED_PAD_COUNT}
        )

        if count == 0:
            det_status = "no_pads_detected"
            msg = "Model ran successfully, but no reagent pads were detected above the confidence threshold."
        elif count in valid_counts:
            det_status = "detected_complete"
            if count == EXPECTED_TOTAL_PAD_COUNT:
                msg = "Detected all 11 Combur 10 Test M pads (10 reagent pads + 1 COMP tip pad), ordered handle-to-tip."
            else:
                msg = "Detected all 10 reagent pads, ordered handle-to-tip."
        elif count < EXPECTED_PAD_COUNT:
            det_status = "incomplete_detection"
            msg = f"Detected {count} of {EXPECTED_PAD_COUNT} expected reagent pads; manual review recommended."
        else:
            det_status = "unexpected_pad_count"
            expected_desc = f"{EXPECTED_PAD_COUNT}–{EXPECTED_TOTAL_PAD_COUNT}" if self.allow_compensation_pad else str(EXPECTED_PAD_COUNT)
            msg = f"Detected {count} pads (expected {expected_desc}); manual review recommended."

        return {
            "sample_id": sample_id,
            "image_id": image_id,
            "detected_pad_count": count,
            "expected_pad_count": EXPECTED_TOTAL_PAD_COUNT if self.allow_compensation_pad else EXPECTED_PAD_COUNT,
            "detections": ordered,
            "detection_status": det_status,
            "model_path": self.model_path.as_posix(),
            "message": msg,
        }
