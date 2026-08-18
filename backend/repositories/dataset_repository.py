"""Dataset disk-scanner repository (阶段 2 · RA-09).

不建表：封装 `backend/datasets/` 磁盘扫描（data.yaml + 目录结构），
供数据概览静态卡 / 训练 data_yaml 路径解析使用。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    from config import DATA_YAML_PATH, PROJECT_ROOT
except ModuleNotFoundError:
    from ..config import DATA_YAML_PATH, PROJECT_ROOT


class DatasetRepository:
    """YOLO 数据集磁盘扫描（只读，无数据库表）。"""

    def __init__(self, data_yaml: Path | str | None = None):
        self.data_yaml_path = Path(data_yaml) if data_yaml else Path(DATA_YAML_PATH)

    # ---------- data.yaml 解析 ----------

    def read_data_yaml(self) -> dict[str, Any]:
        """解析 data.yaml（YAML 或简化行格式），返回 names/path/训练验证路径。"""
        path = self.data_yaml_path
        if not path.is_file():
            return {"names": [], "path": "", "missing": True}
        raw = path.read_text(encoding="utf-8", errors="replace")
        result: dict[str, Any] = {"path": str(path), "missing": False}
        names: dict[str, str] = {}
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" in line:
                key, _, value = line.partition(":")
                key, value = key.strip(), value.strip().strip('"').strip("'")
                if key in ("path", "train", "val", "test"):
                    result[key] = value
                elif key == "names":
                    # 支持内联字典 {0: 'a', 1: 'b'} 或多行展开
                    if value.startswith("{"):
                        for part in value.strip("{}").split(","):
                            if ":" in part:
                                idx, _, name = part.partition(":")
                                names[idx.strip()] = name.strip().strip('"').strip("'")
        if not names:
            # 兜底：多行 names 形式（0: class）
            parsing = False
            for line in raw.splitlines():
                stripped = line.strip()
                if stripped == "names:":
                    parsing = True
                    continue
                if parsing and stripped and ":" in stripped:
                    idx, _, name = stripped.partition(":")
                    if idx.strip().isdigit():
                        names[idx.strip()] = name.strip().strip('"').strip("'")
                    else:
                        parsing = False
                elif parsing and stripped and not stripped[0].isdigit():
                    parsing = False
        result["names"] = [names[str(i)] for i in sorted(names, key=int)] if names else []
        return result

    # ---------- 目录扫描 ----------

    def scan_images(self) -> dict[str, int]:
        """扫描数据集各 split（train/val）图片数量。"""
        base = self.data_yaml_path.parent
        counts: dict[str, int] = {}
        for split in ("train", "val"):
            split_dir = base / "images" / split
            if not split_dir.is_dir():
                # data.yaml 里显式 train/val 路径优先
                yaml_data = self.read_data_yaml()
                alt = yaml_data.get(split)
                if alt:
                    split_dir = Path(str(alt)) if Path(str(alt)).is_absolute() else base / str(alt)
            if split_dir.is_dir():
                counts[split] = sum(1 for _ in split_dir.glob("*"))
        return counts

    def class_counts(self) -> dict[str, int]:
        """各类别图片数（labels 目录 class_id 统计，近似）。"""
        base = self.data_yaml_path.parent
        labels_dir = base / "labels" / "train"
        counts: dict[str, int] = {}
        if labels_dir.is_dir():
            for txt in labels_dir.glob("*.txt"):
                try:
                    first = txt.read_text(encoding="utf-8", errors="replace").split()
                    if first:
                        class_id = first[0]
                        counts[class_id] = counts.get(class_id, 0) + 1
                except OSError:
                    continue
        return counts

    def summary(self) -> dict[str, Any]:
        """数据概览静态卡聚合：names / train 数量 / val 数量 / 类别分布。"""
        yaml_data = self.read_data_yaml()
        counts = self.scan_images()
        return {
            "data_yaml": str(self.data_yaml_path),
            "names": yaml_data.get("names", []),
            "train_count": counts.get("train", 0),
            "val_count": counts.get("val", 0),
            "missing": yaml_data.get("missing", False),
        }
