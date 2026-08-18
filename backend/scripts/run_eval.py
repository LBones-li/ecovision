"""Run a full YOLO val evaluation and export metrics.json for the evaluate page.

Usage:
    python scripts/run_eval.py

The snapshot is written into the newest Ultralytics val output directory
(runs/detect/val*/metrics.json), which the evaluate page reads back.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    from config import DATA_YAML_PATH, IMAGE_SIZE, MODEL_VERSION, YOLO_MODEL_PATH
    from services.model_cache import get_device
    from ultralytics import YOLO

    model = YOLO(str(YOLO_MODEL_PATH))
    device = get_device("auto")
    metrics = model.val(
        data=str(DATA_YAML_PATH),
        device=device,
        imgsz=IMAGE_SIZE,
        batch=16,
        workers=0,
        verbose=False,
    )

    names = model.names if isinstance(model.names, dict) else {
        i: n for i, n in enumerate(model.names)
    }
    per_class: dict[str, dict[str, float]] = {}
    for i in range(len(names)):
        per_class[names[i]] = {
            "ap50": float(metrics.box.ap50[i]),
            "ap": float(metrics.box.ap[i]),
            "p": float(metrics.box.p[i]),
            "r": float(metrics.box.r[i]),
        }

    snapshot = {
        "model_version": MODEL_VERSION,
        "model_path": str(YOLO_MODEL_PATH),
        "data_yaml": str(DATA_YAML_PATH),
        "device": device,
        "imgsz": IMAGE_SIZE,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mAP50": float(metrics.box.map50),
        "mAP50_95": float(metrics.box.map),
        "precision": float(metrics.box.mp),
        "recall": float(metrics.box.mr),
        "per_class": per_class,
        "names": [names[i] for i in range(len(names))],
    }

    save_dir = Path(metrics.save_dir)
    out = save_dir / "metrics.json"
    out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"评估完成: device={device}, mAP50={snapshot['mAP50']:.4f}, "
        f"mAP50-95={snapshot['mAP50_95']:.4f}"
    )
    print(f"指标已保存: {out}")


if __name__ == "__main__":
    main()
