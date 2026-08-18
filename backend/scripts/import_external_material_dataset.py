"""导入外部材质数据集（公开 6 类垃圾图集）5 类并入材质训练集。

- 源：`Y:\\孙训练模型\\mycode2\\Garbage classification`（cardboard/glass/metal/paper/plastic/trash）
- 仅导入 5 类（**trash 含厨余垃圾 food_waste，非单一材质，排除**）
- 目标：`datasets/material_train/{train,val}/{material}/{扁平化文件名}.jpg`（与 export_material_dataset 合并）
- 划分：每类 80/20（seed）；**文件名扁平化**（子目录+原名）防 label0/label1 同名文件冲突
- 幂等：目标已存在跳过复制；ASCII 输出规避 Windows GBK

用法（conda 推理层环境）：
    python backend/scripts/import_external_material_dataset.py
"""

from __future__ import annotations

import argparse
import random
import shutil
from pathlib import Path

# 外部数据集中与材质体系对齐的 5 类（对应 material_service.MATERIAL_CLASSES）
MATERIAL_CLASSES = ("cardboard", "glass", "metal", "paper", "plastic")
DEFAULT_SOURCE = Path(r"Y:\孙训练模型\mycode2\Garbage classification")
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "datasets" / "material_train"
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp")


def flatten_name(relative: Path) -> str:
    """相对类目录的路径扁平化为唯一文件名：label0/img_1.jpg → label0__img_1.jpg。"""
    return "__".join([*relative.parts[:-1], relative.name]) if relative.parts else relative.name


def main() -> None:
    parser = argparse.ArgumentParser(description="导入外部材质数据集 5 类到 material_train")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="外部数据集根目录")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="目标数据集根目录")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    total = 0
    for cls in MATERIAL_CLASSES:
        cls_dir = args.source / cls
        if not cls_dir.is_dir():
            print(f"[warn] class dir not found: {cls_dir}")
            continue
        files = sorted(
            p for p in cls_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
        )
        if not files:
            print(f"[warn] no images in {cls}")
            continue
        rng = random.Random(args.seed)
        rng.shuffle(files)
        val_count = max(1, round(len(files) * 0.2))
        for split, items in (("train", files[val_count:]), ("val", files[:val_count])):
            for src in items:
                rel = src.relative_to(cls_dir)
                dst = args.out / split / cls / flatten_name(rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not dst.exists():
                    shutil.copy2(src, dst)
        total += len(files)
        print(f"[import] {cls}: {len(files)} (train={len(files) - val_count} val={val_count})")
    print(f"[import] total {total} images imported to {args.out}")
    print("[import] done.")


if __name__ == "__main__":
    main()
