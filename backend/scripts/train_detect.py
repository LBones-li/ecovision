"""训练垃圾四类检测模型（yolov8n → models/yolov8/best.pt）。

- 数据：`datasets/垃圾四类检测YOLO/垃圾四类检测YOLO/垃圾四类检测YOLO/data.yaml`
  （data.yaml 为相对路径，数据集放在任意位置均可训练）
- 输出：`runs/detect/<name>/weights/best.pt` → 拷贝到 `backend/models/yolov8/best.pt`
  （model_cache 按 (mtime_ns, size) 指纹自动热加载新权重，无需重启）
- 基模型：`models/yolov8n.pt`（COCO 预训练，仓库已上传）

用法（conda 推理层环境）：
    python backend/scripts/train_detect.py --epochs 300 --batch 16 --imgsz 640 --device auto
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

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = (
    PROJECT_ROOT
    / "datasets"
    / "垃圾四类检测YOLO"
    / "垃圾四类检测YOLO"
    / "垃圾四类检测YOLO"
    / "data.yaml"
)
DEFAULT_BASE = PROJECT_ROOT / "models" / "yolov8n.pt"
DEFAULT_OUT_MODEL = PROJECT_ROOT / "models" / "yolov8" / "best.pt"


def main() -> None:
    parser = argparse.ArgumentParser(description="训练垃圾四类检测模型（yolov8n）")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="数据集 data.yaml 路径")
    parser.add_argument("--base", type=Path, default=DEFAULT_BASE, help="基模型权重（COCO 预训练）")
    parser.add_argument("--epochs", type=int, default=300)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_MODEL, help="输出权重路径")
    parser.add_argument("--name", default="waste_detect", help="runs/detect/<name> 训练目录名")
    args = parser.parse_args()

    if not args.data.is_file():
        raise SystemExit(
            f"[error] data.yaml not found: {args.data}"
            "（请先按 开发文档/环境搭建.md 放置数据集）"
        )
    if not args.base.is_file():
        raise SystemExit(f"[error] base model not found: {args.base}")

    # ultralytics 不认 'auto'，用 get_device() 解析为 'cuda:0' / 'cpu'
    resolved_device = get_device(args.device)
    model = YOLO(str(args.base))
    model.train(
        data=str(args.data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=resolved_device,
        workers=0,  # Windows spawn 限制（与 training_service 口径一致）
        name=args.name,
    )

    best = Path("runs") / "detect" / args.name / "weights" / "best.pt"
    if not best.is_file():
        raise SystemExit(f"[error] training output not found: {best}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, args.out)
    print(f"[train] model saved: {args.out}")
    print("[train] done.")


if __name__ == "__main__":
    main()
