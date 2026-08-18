"""验证材质分类推理：加载 models/material_cls/best.pt，对一张图块跑 classify_material。

用法（conda 推理层环境，规避 GBK 用 ASCII 输出）：
    python backend/scripts/verify_material_inference.py
    python backend/scripts/verify_material_inference.py --crop <filename.jpg>
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image

try:
    from config import MATERIAL_MODEL_PATH
except ModuleNotFoundError:
    from ..config import MATERIAL_MODEL_PATH

try:
    from services.material_service import classify_material, material_model_available
except ModuleNotFoundError:
    from ..services.material_service import classify_material, material_model_available

DEFAULT_CROP_DIR = Path(__file__).resolve().parents[1] / "datasets" / "_inventory" / "full" / "recyclable_waste"


def main() -> None:
    parser = argparse.ArgumentParser(description="验证材质分类推理")
    parser.add_argument("--crop", default=None, help="指定图块文件名（默认取目录第一张）")
    parser.add_argument("--dir", type=Path, default=DEFAULT_CROP_DIR, help="图块池目录")
    args = parser.parse_args()

    if not material_model_available():
        raise SystemExit(f"[error] material model not available: {MATERIAL_MODEL_PATH}")
    if not args.dir.is_dir():
        raise SystemExit(f"[error] crop dir not found: {args.dir}")

    crop_name = args.crop or sorted(args.dir.glob("*.jpg"))[0].name
    path = args.dir / crop_name
    if not path.is_file():
        raise SystemExit(f"[error] crop not found: {path}")

    with Image.open(path) as img:
        result = classify_material(img.convert("RGB"))
    if result is None:
        print(f"[verify] {crop_name} -> (degraded: no material)")
    else:
        print(f"[verify] {crop_name} -> material={result.material} conf={result.confidence:.3f}")
    print("[verify] done.")


if __name__ == "__main__":
    main()
