"""YOLO inference service and stable application-level result types."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Mapping, Sequence

import numpy as np
from PIL import Image, ImageDraw

try:
    from config import (
        BACKEND,
        CONF_THRESHOLD,
        IMAGE_SIZE,
        IOU_THRESHOLD,
        MODEL_VERSION,
        YOLO_MODEL_PATH,
    )
except ModuleNotFoundError:
    from ..config import (
        BACKEND,
        CONF_THRESHOLD,
        IMAGE_SIZE,
        IOU_THRESHOLD,
        MODEL_VERSION,
        YOLO_MODEL_PATH,
    )

try:
    from services.model_cache import get_device, load_yolo_model
except ModuleNotFoundError:
    from .model_cache import get_device, load_yolo_model

try:
    from services import material_service
except ModuleNotFoundError:
    from . import material_service


@dataclass(frozen=True)
class Detection:
    class_id: int
    class_name: str
    confidence: float
    box: tuple[float, float, float, float]
    area: float
    material: str | None = None
    material_confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["box"] = list(self.box)
        return data


@dataclass(frozen=True)
class RecognitionResult:
    detections: tuple[Detection, ...]
    counts: dict[str, int]
    annotated_image: Image.Image | None
    inference_time_ms: float
    device: str
    model_version: str
    backend: str
    created_at: str
    source_type: str
    source_name: str | None


# 缓存模型实例由多会话共享；推理锁保证并发 predict 串行化，避免共享实例被并行撕裂。
# 当前项目为单 YOLO 模型，全局锁足够；若引入多模型并行，应按模型实例拆分锁。
_PREDICT_LOCK = threading.Lock()


def _to_pil_rgb(image: Image.Image | np.ndarray) -> Image.Image:
    if isinstance(image, Image.Image):
        return image.convert("RGB")
    if not isinstance(image, np.ndarray):
        raise TypeError("image must be a PIL.Image.Image or an RGB NumPy array")
    if not np.issubdtype(image.dtype, np.number) or np.issubdtype(
        image.dtype, np.complexfloating
    ):
        raise ValueError("NumPy image must use a finite numeric dtype")

    if image.ndim == 2:
        if image.shape[0] <= 0 or image.shape[1] <= 0:
            raise ValueError("NumPy image dimensions must be greater than zero")
        array = image
    elif image.ndim == 3 and image.shape[2] in {3, 4}:
        if image.shape[0] <= 0 or image.shape[1] <= 0:
            raise ValueError("NumPy image dimensions must be greater than zero")
        array = image[:, :, :3]
    else:
        raise ValueError(
            "NumPy image must have shape (height, width), "
            "(height, width, 3), or (height, width, 4)"
        )

    if not np.isfinite(array).all():
        raise ValueError("NumPy image values must be finite")

    if array.dtype != np.uint8:
        if np.issubdtype(array.dtype, np.unsignedinteger):
            maximum = np.iinfo(array.dtype).max
            array = (array.astype(np.float64) * 255.0 / maximum).round()
        elif np.issubdtype(array.dtype, np.floating):
            if array.size and array.min() >= 0.0 and array.max() <= 1.0:
                array = array * 255.0
        else:
            raise ValueError("NumPy image must use uint8, unsigned integer, or float dtype")
        array = np.clip(array, 0, 255).astype(np.uint8)
    if array.ndim == 2:
        return Image.fromarray(array, mode="L").convert("RGB")
    return Image.fromarray(array, mode="RGB")


def _to_numpy(values: Any) -> np.ndarray:
    if values is None:
        return np.empty((0,))
    if hasattr(values, "detach"):
        values = values.detach().cpu().numpy()
    return np.asarray(values)


def _class_name(names: Mapping[Any, Any] | Sequence[Any] | None, class_id: int) -> str:
    if names is None:
        return f"class_{class_id}"
    if isinstance(names, Mapping):
        return str(names.get(class_id, names.get(str(class_id), f"class_{class_id}")))
    if 0 <= class_id < len(names):
        return str(names[class_id])
    return f"class_{class_id}"


def parse_detections(result: Any, names: Mapping[Any, Any] | Sequence[Any] | None) -> list[Detection]:
    """Convert one Ultralytics result into application-owned detection values."""
    boxes = getattr(result, "boxes", None)
    if boxes is None:
        return []

    xyxy = _to_numpy(getattr(boxes, "xyxy", None))
    confidences = _to_numpy(getattr(boxes, "conf", None)).reshape(-1)
    class_ids = _to_numpy(getattr(boxes, "cls", None)).reshape(-1)
    if xyxy.size == 0:
        return []
    xyxy = xyxy.reshape(-1, 4)

    detections: list[Detection] = []
    for index, coordinates in enumerate(xyxy):
        x1, y1, x2, y2 = (float(value) for value in coordinates)
        class_id = int(class_ids[index])
        confidence = float(confidences[index])
        width = max(0.0, x2 - x1)
        height = max(0.0, y2 - y1)
        detections.append(
            Detection(
                class_id=class_id,
                class_name=_class_name(names, class_id),
                confidence=confidence,
                box=(x1, y1, x2, y2),
                area=width * height,
            )
        )
    return detections


def _crop_from_box(image: Image.Image, box: tuple[float, float, float, float]) -> Image.Image | None:
    """640 空间检测框 → 原图坐标裁剪（对齐前端画框口径），clamp + 5% padding。

    返回 None 表示裁剪过小（短边 < 2px），跳过材质推理。
    """
    width, height = image.size
    x1, y1, x2, y2 = (float(value) for value in box)
    ox1 = x1 / IMAGE_SIZE * width
    oy1 = y1 / IMAGE_SIZE * height
    ox2 = x2 / IMAGE_SIZE * width
    oy2 = y2 / IMAGE_SIZE * height
    pad_x = (ox2 - ox1) * 0.05
    pad_y = (oy2 - oy1) * 0.05
    left = max(0.0, ox1 - pad_x)
    top = max(0.0, oy1 - pad_y)
    right = min(float(width), ox2 + pad_x)
    bottom = min(float(height), oy2 + pad_y)
    if right - left < 2 or bottom - top < 2:
        return None
    return image.crop((int(left), int(top), int(right), int(bottom)))


def _attach_materials(pil_image: Image.Image, detections: list[Detection]) -> None:
    """对可回收框 crop 做材质分类并写回（就地 replace，模型缺失/异常自动跳过）。"""
    for index, detection in enumerate(detections):
        if detection.class_name != material_service.RECYCLABLE_CLASS:
            continue
        crop = _crop_from_box(pil_image, detection.box)
        if crop is None:
            continue
        material_result = material_service.classify_material(crop)
        if material_result is None:
            continue
        detections[index] = replace(
            detection,
            material=material_result.material,
            material_confidence=material_result.confidence,
        )


def _annotated_image(result: Any, original_image: Image.Image, detections: Sequence[Detection]) -> Image.Image:
    try:
        plotted = result.plot()
    except Exception:
        return original_image.copy()
    if not isinstance(plotted, np.ndarray):
        return original_image.copy()
    if plotted.ndim != 3:
        return original_image.copy()
    if plotted.shape[2] == 4:
        image = Image.fromarray(plotted[:, :, [2, 1, 0, 3]].astype(np.uint8), mode="RGBA").convert("RGB")
    elif plotted.shape[2] == 3:
        image = Image.fromarray(plotted[:, :, ::-1].astype(np.uint8), mode="RGB")
    else:
        return original_image.copy()
    _draw_material_labels(image, detections)
    return image


def _draw_material_labels(image: Image.Image, detections: Sequence[Detection]) -> None:
    """在可回收框上方叠加材质文字（英文枚举，规避 PIL 默认字体无 CJK；交互 canvas 走 i18n）。"""
    draw = ImageDraw.Draw(image)
    width, height = image.size
    for detection in detections:
        if detection.class_name != material_service.RECYCLABLE_CLASS or not detection.material:
            continue
        x1, y1, x2, y2 = (float(value) for value in detection.box)
        bx = x1 / IMAGE_SIZE * width
        by = y1 / IMAGE_SIZE * height
        label = f"{detection.material} {detection.material_confidence:.2f}"
        text_width = draw.textlength(label, font=None)
        draw.rectangle([bx, by - 14, bx + text_width + 6, by], fill="#E8542F")
        draw.text((bx + 3, by - 13), label, fill="white")


def recognize_image(
    image: Image.Image | np.ndarray,
    conf_threshold: float = CONF_THRESHOLD,
    iou_threshold: float = IOU_THRESHOLD,
    source_type: str = "unknown",
    source_name: str | None = None,
    model_path: str | Path = YOLO_MODEL_PATH,
    device: str | None = None,
    run_material: bool = True,
) -> RecognitionResult:
    """Run YOLO inference and return only application-owned result data.

    run_material=True 时对可回收框做材质分类（实时链路按节流显式传 False 避免每帧空转）。
    材质推理在 _PREDICT_LOCK 内执行，锁序 _PREDICT_LOCK → material._MATERIAL_LOCK。
    """
    if not 0.0 <= conf_threshold <= 1.0:
        raise ValueError("conf_threshold must be between 0 and 1")
    if not 0.0 <= iou_threshold <= 1.0:
        raise ValueError("iou_threshold must be between 0 and 1")

    pil_image = _to_pil_rgb(image)
    resolved_device = get_device(device)
    model = load_yolo_model(model_path, resolved_device)

    with _PREDICT_LOCK:
        started = perf_counter()
        results = model.predict(
            source=pil_image,
            conf=conf_threshold,
            iou=iou_threshold,
            imgsz=IMAGE_SIZE,
            device=resolved_device,
            verbose=False,
        )
        elapsed_ms = (perf_counter() - started) * 1000.0
        result = results[0] if isinstance(results, (list, tuple)) else results
        names = getattr(result, "names", None)
        if names is None:
            names = getattr(model, "names", None)
        detections = parse_detections(result, names)
        if run_material:
            _attach_materials(pil_image, detections)
    counts: dict[str, int] = {}
    for detection in detections:
        counts[detection.class_name] = counts.get(detection.class_name, 0) + 1

    return RecognitionResult(
        detections=tuple(detections),
        counts=counts,
        annotated_image=_annotated_image(result, pil_image, detections),
        inference_time_ms=elapsed_ms,
        device=resolved_device,
        model_version=MODEL_VERSION,
        backend=BACKEND,
        created_at=datetime.now(timezone.utc).isoformat(),
        source_type=source_type,
        source_name=source_name,
    )
