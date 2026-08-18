"""训练材质分类模型（yolov8n-cls → models/material_cls/best.pt）。

- 数据：`export_material_dataset.py` 导出的 `datasets/material_train/`（data.yaml）
- 输出：`runs/classify/material_cls/weights/best.pt` → 拷贝到 `backend/models/material_cls/best.pt`
  （model_cache 按 (mtime_ns, size) 指纹自动热加载新权重，无需重启）
- 基模型：`yolov8n-cls.pt`（ultralytics 自动下载，非仓库里的 `yolov8n.pt` 检测模型）

用法（conda 推理层环境）：
    python backend/scripts/train_material_cls.py --epochs 50 --batch 32 --device auto
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from ultralytics import YOLO

try:
    from services.model_cache import get_device
except ModuleNotFoundError:
    from ..services.model_cache import get_device

# ultralytics 分类数据集 = 根目录（含 train/、val/，每类一个子目录），无需 data.yaml
DEFAULT_DATA = Path(__file__).resolve().parents[1] / "datasets" / "material_train"
DEFAULT_OUT_MODEL = Path(__file__).resolve().parents[1] / "models" / "material_cls" / "best.pt"
BASE_MODEL = "yolov8n-cls.pt"  # 分类基模型（cls 任务，非检测模型）


def main() -> None:
    parser = argparse.ArgumentParser(description="训练材质分类模型（yolov8n-cls）")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="数据集根目录（含 train/、val/）")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--imgsz", type=int, default=224)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_MODEL, help="输出权重路径")
    args = parser.parse_args()

    if not args.data.is_dir() or not (args.data / "train").is_dir() or not (args.data / "val").is_dir():
        raise SystemExit(
            f"[error] dataset dir invalid: {args.data} (need train/ and val/ subdirs, run export first)"
        )

    # ultralytics 不认 'auto'，用 get_device() 解析为 'cuda:0' / 'cpu'
    resolved_device = get_device(args.device)
    model = YOLO(BASE_MODEL)
    model.train(
        data=str(args.data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=resolved_device,
        workers=0,  # Windows spawn 限制（与 training_service 口径一致）
        name="material_cls",
    )

    best = Path("runs") / "classify" / "material_cls" / "weights" / "best.pt"
    if not best.is_file():
        raise SystemExit(f"[error] training output not found: {best}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, args.out)
    print(f"[train] model saved: {args.out}")
    print("[train] done.")


if __name__ == "__main__":
    main()
