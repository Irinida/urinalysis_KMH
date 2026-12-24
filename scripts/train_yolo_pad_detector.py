"""Train a real single-class YOLOv8n reagent-pad detector from visually verified labels.

Uses strictly the visually verified subset of auto-labelled images (418+ real pad
bounding boxes across paper towel, dark granite, gloved hand, portrait & landscape).
Splits strictly at the sample_id group level so duplicate captures (4794399_1/_2)
never leak across train/val.

Copies best trained weights to data/models/best.pt.
"""

import json
import os
import random
import shutil
from pathlib import Path

os.environ["MLFLOW_TRACKING_URI"] = ""
from ultralytics import YOLO, settings as yolo_settings

yolo_settings.update({"mlflow": False, "wandb": False, "comet": False, "tensorboard": False})

PROJECT_ROOT = Path(__file__).resolve().parents[1]
YOLO_RAW_IMG = PROJECT_ROOT / "data" / "annotation" / "yolo_combur10" / "images" / "raw"
YOLO_RAW_LBL = PROJECT_ROOT / "data" / "annotation" / "yolo_combur10" / "labels" / "raw"
DS_DIR = PROJECT_ROOT / "data" / "annotation" / "yolo_pad_v1"
MODEL_OUT = PROJECT_ROOT / "data" / "models" / "best.pt"

# Visually verified pristine images from autolabel_sheets/sheet_01..05.png
VERIFIED_BARCODES = [
    # Sheet 1
    "NT-KAMA-4792628",
    "NT-KAMA-4794338",
    "NT-KAMA-4794399_1",
    "NT-KAMA-4794399_2",
    "NT-KAMA-4794412",
    "NT-KAMA-4794445",
    "NT-KAMA-4794514",
    # Sheet 2
    "NT-KAMA-4794549",
    "NT-KAMA-4796344",
    "NT-KAMA-4796410",
    "NT-KAMA-4796493",
    "NT-KAMA-4796547",
    "NT-KAMA-4796673",
    "NT-KAMA-4796698",
    "NT-KAMA-4796733",
    "NT-KAMA-4796819",
    "NT-KAMA-4799584",
    "NT-KAMA-4799595",
    "NT-KAMA-4799614",
    "NT-KAMA-4799623",
    "NT-KAMA-4799709",
    # Sheet 3
    "NT-KAMA-4799944",
    "NT-KAMA-4799994",
    "NT-KAMA-4800063",
    "NT-KAMA-4800084",
    "NT-KAMA-4800146",
    "NT-KAMA-4800151",
    # Sheet 4
    "NT-KAMA-4801519",
    "NT-KAMA-4801530",
    "NT-KAMA-4801539",
    "NT-KAMA-4801589",
    "NT-KAMA-4801626",
    "NT-KAMA-4801715",
    "NT-KAMA-4801746",
    "NT-KAMA-4801795",
    "NT-KAMA-4801867",
    "NT-KAMA-4801880",
    # Sheet 5
    "NT-KAMA-4803713",
]


def _group_id(stem: str) -> str:
    return stem.split("_")[0]


def prepare_dataset() -> Path:
    if DS_DIR.exists():
        shutil.rmtree(DS_DIR)
    for split in ("train", "val"):
        (DS_DIR / "images" / split).mkdir(parents=True, exist_ok=True)
        (DS_DIR / "labels" / split).mkdir(parents=True, exist_ok=True)

    valid_stems = [
        s for s in VERIFIED_BARCODES
        if (YOLO_RAW_IMG / f"{s}.jpg").exists() and (YOLO_RAW_LBL / f"{s}.txt").exists()
    ]
    groups = sorted({_group_id(s) for s in valid_stems})
    rng = random.Random(42)
    rng.shuffle(groups)
    val_count = max(6, int(round(len(groups) * 0.22)))
    val_groups = set(groups[:val_count])

    counts = {"train": 0, "val": 0, "boxes": 0}
    for stem in valid_stems:
        split = "val" if _group_id(stem) in val_groups else "train"
        shutil.copy2(YOLO_RAW_IMG / f"{stem}.jpg", DS_DIR / "images" / split / f"{stem}.jpg")
        # Convert to single-class "reagent_pad" (class 0) for maximum geometric generalization
        raw_lines = (YOLO_RAW_LBL / f"{stem}.txt").read_text(encoding="utf-8").splitlines()
        converted = []
        for line in raw_lines:
            parts = line.strip().split()
            if len(parts) == 5:
                converted.append(f"0 {' '.join(parts[1:])}")
                counts["boxes"] += 1
        (DS_DIR / "labels" / split / f"{stem}.txt").write_text("\n".join(converted) + "\n", encoding="utf-8")
        counts[split] += 1

    yaml_path = DS_DIR / "data.yaml"
    yaml_path.write_text(
        f"path: {DS_DIR.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "names:\n"
        "  0: reagent_pad\n",
        encoding="utf-8",
    )
    print(f"Prepared single-class YOLO pad dataset: {counts} (val_groups={len(val_groups)})")
    return yaml_path


def main():
    yaml_path = prepare_dataset()
    model = YOLO("yolov8n.pt")
    runs_dir = PROJECT_ROOT / "data" / "exports" / "yolo_runs"
    results = model.train(
        data=str(yaml_path),
        epochs=45,
        imgsz=512,
        batch=8,
        device="cpu",
        workers=0,
        project=str(runs_dir),
        name="pad_detector_v1",
        exist_ok=True,
        degrees=18.0,
        fliplr=0.5,
        flipud=0.5,
        scale=0.35,
        hsv_h=0.015,
        hsv_s=0.4,
        hsv_v=0.3,
        seed=42,
        verbose=False,
    )
    best_pt = runs_dir / "pad_detector_v1" / "weights" / "best.pt"
    if not best_pt.exists():
        raise FileNotFoundError(f"Expected trained weights missing at {best_pt}")

    MODEL_OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best_pt, MODEL_OUT)

    metrics = {}
    if hasattr(results, "results_dict"):
        metrics = {k: round(float(v), 4) for k, v in results.results_dict.items()}
    print(json.dumps({"best_pt": str(MODEL_OUT), "metrics": metrics}, indent=2))


if __name__ == "__main__":
    main()
