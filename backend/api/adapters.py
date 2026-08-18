"""图像与识别结果适配（阶段 4 识别路由 C-01~C-03 用）。

- bytes/base64 → PIL（识别输入）
- PIL → PNG data URI（DetectResponse.annotated_image_base64）
- status 派生（alert > low_confidence > normal，契约 C 段）
- 上传校验（类型 / 大小）
"""

from __future__ import annotations

import base64
import io
import re
from typing import Any, Iterable

from PIL import Image

from config import IMAGE_FORMATS

from .response import AppError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB

# 有害类命中判定：class_name 含 "hazard"（契约 C 段）
HAZARD_KEYWORD = "hazard"

_DATA_URI_RE = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,")


def pil_to_data_uri(image: Image.Image) -> str:
    """PIL 图 → PNG data URI。"""
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def image_bytes_to_pil(data: bytes) -> Image.Image:
    """JPEG/PNG 原始字节 → PIL RGB。"""
    return Image.open(io.BytesIO(data)).convert("RGB")


def base64_to_pil(image_base64: str) -> Image.Image:
    """data URI 或裸 base64 → PIL RGB；解码失败 400。"""
    value = _DATA_URI_RE.sub("", image_base64.strip())
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception:  # noqa: BLE001 - 统一 400
        raise AppError(400, "image_base64 解码失败")
    try:
        return Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:  # noqa: BLE001 - 统一 400
        raise AppError(400, "图片格式无法解析")


def validate_upload_bytes(filename: str, size: int) -> None:
    """校验扩展名与大小；超限/不支持 413（契约 §2.6）。"""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in IMAGE_FORMATS:
        raise AppError(413, "不支持的图片格式，仅支持 jpg/jpeg/png/bmp")
    if size > MAX_UPLOAD_BYTES:
        raise AppError(413, "单张图片不能超过 10MB")


def max_confidence(detections: Iterable[Any]) -> float | None:
    """最高检测置信度（记录 confidence 字段）。"""
    confs = [float(d.confidence) for d in detections if d.confidence is not None]
    return max(confs) if confs else None


def derive_status(
    detections: Iterable[Any],
    alert_harmful: bool,
    low_confidence_threshold: float,
) -> str:
    """status 派生：alert > low_confidence > normal（契约 C 段）。"""
    if alert_harmful and any(
        HAZARD_KEYWORD in (d.class_name or "").lower() for d in detections
    ):
        return "alert"
    confidence = max_confidence(detections)
    if confidence is not None and confidence < low_confidence_threshold:
        return "low_confidence"
    return "normal"


def top_class(detections: Iterable[Any]) -> str | None:
    """出现最多的类别名（会话 top_class 字段）。"""
    counts: dict[str, int] = {}
    for detection in detections:
        name = detection.class_name
        counts[name] = counts.get(name, 0) + 1
    if not counts:
        return None
    return max(counts, key=lambda name: counts[name])
