"""Application paths and runtime defaults."""

from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent


def _resolve_path(value: str | os.PathLike[str] | None, default: Path) -> Path:
    path = Path(value) if value else default
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve(strict=False)


def _resolve_database_path(
    value: str | os.PathLike[str] | None,
    default: Path,
) -> str | Path:
    if isinstance(value, str) and value == ":memory:":
        return value
    return _resolve_path(value, default)


def _read_float(name: str, default: float) -> float:
    value = float(os.getenv(name, default))
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1, got {value}")
    return value


def _read_positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, default))
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero, got {value}")
    return value


YOLO_MODEL_PATH = _resolve_path(
    os.getenv("YOLO_MODEL_PATH"),
    PROJECT_ROOT / "models" / "yolov8" / "best.pt",
)
# 材质识别（识别增强：可回收框叠加材质；模型缺失/异常时优雅降级，MATERIAL_ENABLED=false 可整体关停）
MATERIAL_MODEL_PATH = _resolve_path(
    os.getenv("MATERIAL_MODEL_PATH"),
    PROJECT_ROOT / "models" / "material_cls" / "best.pt",
)
MATERIAL_IMG_SIZE = _read_positive_int("MATERIAL_IMG_SIZE", 224)
MATERIAL_ENABLED = os.getenv("MATERIAL_ENABLED", "true").strip().lower() not in {"0", "false", "no"}
MATERIAL_CONF_THRESHOLD = _read_float("MATERIAL_CONF_THRESHOLD", 0.0)
MATERIAL_CARRY_RADIUS = _read_positive_int("MATERIAL_CARRY_RADIUS", 128)
DATABASE_PATH = _resolve_database_path(
    os.getenv("DATABASE_PATH"),
    PROJECT_ROOT / "data" / "app.db",
)
DATA_YAML_PATH = _resolve_path(
    os.getenv("DATA_YAML_PATH"),
    PROJECT_ROOT / "datasets" / "垃圾四类检测YOLO" / "垃圾四类检测YOLO" / "垃圾四类检测YOLO" / "data.yaml",
)
# 可选人脸检测 DNN 模型（B-14）；路径允许不存在，缺失时优雅降级
FACE_DET_PROTO_PATH = _resolve_path(
    os.getenv("FACE_DET_PROTO_PATH"),
    PROJECT_ROOT / "models" / "face_detection" / "deploy.prototxt",
)
FACE_DET_CAFFE_PATH = _resolve_path(
    os.getenv("FACE_DET_CAFFE_PATH"),
    PROJECT_ROOT / "models" / "face_detection" / "res10_300x300_ssd_iter_140000.caffemodel",
)

CONF_THRESHOLD = _read_float("YOLO_CONF_THRESHOLD", 0.6)
IOU_THRESHOLD = _read_float("YOLO_IOU_THRESHOLD", 0.7)
IMAGE_SIZE = _read_positive_int("YOLO_IMAGE_SIZE", 640)
DEVICE = os.getenv("WASTE_DEVICE", "auto").strip().lower() or "auto"
MODEL_VERSION = os.getenv("YOLO_MODEL_VERSION", "yolov8n-waste-baseline").strip()
if not MODEL_VERSION:
    raise ValueError("YOLO_MODEL_VERSION must not be empty")

# 推理契约与页面运行参数
BACKEND = "ultralytics-yolo"

# 上传与摄像头
IMAGE_FORMATS = ("jpg", "jpeg", "png", "bmp")
CAMERA_INDEXES = (0, 1, 2)
REALTIME_PERSIST_INTERVAL_SECONDS = 1.0
CAMERA_SESSION_SECONDS = 60.0
TREND_LIMIT = 60
FRAGMENT_REFRESH_SECONDS = 0.1

# 日志与导出
LOG_EXPORT_LIMIT = 100
