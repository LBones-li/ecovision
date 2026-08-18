"""评估材质分类模型：models/material_cls/best.pt 在 material_train val 集上按类 acc + 混淆矩阵。

- 数据：`datasets/material_train/`（根目录，val 按类子目录，ultralytics 分类约定）
- 输出：`runs/classify/eval_material_cls/` 下 metrics.json + 混淆矩阵图（ultralytics val 自动保存）
- 每类 acc = 混淆矩阵对角线 / 行和（行 = 该类真实样本数）

用法（conda 推理层环境，规避 GBK 用 ASCII 输出）：
    python scripts/eval_material_cls.py
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ultralytics import YOLO

try:
    from config import MATERIAL_MODEL_PATH
except ModuleNotFoundError:
    from ..config import MATERIAL_MODEL_PATH

try:
    from services.model_cache import get_device
except ModuleNotFoundError:
    from ..services.model_cache import get_device

DATA_DIR = Path(__file__).resolve().parents[1] / "datasets" / "material_train"
IMGSZ = 224


def main() -> None:
    if not MATERIAL_MODEL_PATH.is_file():
        raise SystemExit(f"[error] material model not found: {MATERIAL_MODEL_PATH}")
    if not (DATA_DIR / "val").is_dir():
        raise SystemExit(f"[error] dataset dir invalid: {DATA_DIR} (need train/ and val/ subdirs)")

    model = YOLO(str(MATERIAL_MODEL_PATH))
    device = get_device("auto")
    metrics = model.val(
        data=str(DATA_DIR),
        imgsz=IMGSZ,
        batch=64,
        workers=0,
        device=device,
        name="eval_material_cls",
    )

    names = model.names if isinstance(model.names, dict) else {i: n for i, n in enumerate(model.names)}

    # 每类 acc：混淆矩阵（rows=真实标签, cols=预测）对角线 / 行和
    per_class: dict[str, dict[str, float]] = {}
    cm = getattr(metrics, "confusion_matrix", None)
    matrix = getattr(cm, "matrix", None)
    if matrix is not None:
        for i in range(len(names)):
            row_sum = float(matrix[i].sum())
            acc = float(matrix[i, i]) / row_sum if row_sum > 0 else 0.0
            per_class[str(names[i])] = {"accuracy": round(acc, 4), "samples": int(row_sum)}
    else:
        print("[warn] confusion matrix not available, only global top1/top5 printed")

    snapshot = {
        "model_path": str(MATERIAL_MODEL_PATH),
        "data_dir": str(DATA_DIR),
        "device": device,
        "imgsz": IMGSZ,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "top1_acc": float(metrics.top1),
        "top5_acc": float(metrics.top5),
        "per_class": per_class,
        "confusion_matrix": matrix.tolist() if matrix is not None else None,
        "names": [names[i] for i in range(len(names))],
    }

    save_dir = Path(metrics.save_dir)
    out = save_dir / "metrics.json"
    out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[eval] device={device}, top1_acc={snapshot['top1_acc']:.4f}, top5_acc={snapshot['top5_acc']:.4f}")
    print("[eval] per-class accuracy (row-normalized):")
    for name in snapshot["names"]:
        row = per_class.get(name, {})
        acc = row.get("accuracy")
        acc_str = f"{acc:.4f}" if acc is not None else "  N/A "
        print(f"  {name:12s} acc={acc_str}  samples={row.get('samples', 0)}")
    print(f"[eval] metrics saved: {out}")
    print(f"[eval] confusion matrix image dir: {save_dir}")


if __name__ == "__main__":
    main()
