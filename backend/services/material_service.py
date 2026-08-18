"""材质分类服务（识别增强：可回收检测框叠加材质信息）。

- `classify_material(crop)`：单个可回收框 crop 的 8 类材质分类。
  模型缺失 / 加载失败 / 推理异常 / 输出不在枚举 → 一律返回 None（安全降级，检测主链路不受影响）。
- `update_material_cache` / `merge_carried_materials`：实时识别节流帧的材质延续显示原语
  （按 640 空间框中心点距离匹配，避免非节流帧材质闪烁）。

模型：`models/material_cls/best.pt`（yolov8n-cls 训练，ultralytics 分类模型）。
生命周期：标注数据积累达标后由 `scripts/train_material_cls.py` 训练产出；未训练时本服务恒返回 None。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Iterable

from PIL import Image

try:
    from config import (
        MATERIAL_CARRY_RADIUS,
        MATERIAL_CONF_THRESHOLD,
        MATERIAL_ENABLED,
        MATERIAL_IMG_SIZE,
        MATERIAL_MODEL_PATH,
    )
except ModuleNotFoundError:
    from ..config import (
        MATERIAL_CARRY_RADIUS,
        MATERIAL_CONF_THRESHOLD,
        MATERIAL_ENABLED,
        MATERIAL_IMG_SIZE,
        MATERIAL_MODEL_PATH,
    )

try:
    from services.model_cache import get_device, load_yolo_model
except ModuleNotFoundError:
    from .model_cache import get_device, load_yolo_model

# 8 类材质枚举（与数据库设计口径一致）
MATERIAL_CLASSES = ("metal", "paper", "plastic", "cardboard", "glass", "textile", "wood", "other")

# 弱类排除（2026-08-17 决策：wood/textile/other 精度不足，推理侧先不识别 → 不显示、不落库）
WEAK_MATERIALS = frozenset({"wood", "textile", "other"})

# 只有该 YOLO 大类的检测框做材质分类
RECYCLABLE_CLASS = "recyclable waste"

# 材质模型独立推理锁（锁序固定：检测 _PREDICT_LOCK → 材质 _MATERIAL_LOCK，无死锁）
_MATERIAL_LOCK = threading.Lock()

# 实时延续缓存项：可回收框中心点(640 空间) + 材质 + 置信度
MaterialCacheItem = tuple[tuple[float, float], str, float]


@dataclass(frozen=True)
class MaterialResult:
    material: str
    confidence: float


def material_model_available() -> bool:
    """材质模型文件存在且未被 MATERIAL_ENABLED 关闭。"""
    return bool(MATERIAL_ENABLED) and MATERIAL_MODEL_PATH.is_file()


def classify_material(crop: Image.Image) -> MaterialResult | None:
    """单个可回收框 crop → 材质（8 枚举之一）；任何异常均降级返回 None，不抛错。"""
    if not material_model_available():
        return None
    try:
        device = get_device(None)
        model = load_yolo_model(MATERIAL_MODEL_PATH, device)
        with _MATERIAL_LOCK:
            results = model.predict(
                source=crop,
                imgsz=MATERIAL_IMG_SIZE,
                device=device,
                verbose=False,
                conf=MATERIAL_CONF_THRESHOLD,
            )
        result = results[0] if isinstance(results, (list, tuple)) else results
        probs = getattr(result, "probs", None)  # cls 结果无 .boxes，用 .probs
        if probs is None:
            return None
        names = getattr(result, "names", None)
        if names is None:
            names = getattr(model, "names", None)
        material = _class_name(names, int(probs.top1))
        if material not in MATERIAL_CLASSES:
            return None
        confidence = float(probs.top1conf)
        if MATERIAL_CONF_THRESHOLD > 0.0 and confidence < MATERIAL_CONF_THRESHOLD:
            return None
        if material in WEAK_MATERIALS:
            return None
        return MaterialResult(material=material, confidence=confidence)
    except Exception:
        return None


def _class_name(names: Any, class_id: int) -> str:
    """从 ultralytics names（dict 或 sequence）反查类别名。"""
    if names is None:
        return f"class_{class_id}"
    if isinstance(names, dict):
        return str(names.get(class_id, names.get(str(class_id), f"class_{class_id}")))
    if 0 <= class_id < len(names):
        return str(names[class_id])
    return f"class_{class_id}"


def update_material_cache(cache: list[MaterialCacheItem], detections: Iterable[Any]) -> None:
    """节流帧刷新延续缓存：只收集可回收框（中心点 + 材质 + 置信度）。"""
    cache.clear()
    for detection in detections:
        if getattr(detection, "class_name", None) != RECYCLABLE_CLASS:
            continue
        material = getattr(detection, "material", None)
        if not material:
            continue
        box = getattr(detection, "box", None)
        if not box or len(box) != 4:
            continue
        x1, y1, x2, y2 = (float(value) for value in box)
        center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        confidence = getattr(detection, "material_confidence", None) or 0.0
        cache.append((center, material, float(confidence)))


def merge_carried_materials(
    detection_dicts: list[dict[str, Any]],
    cache: list[MaterialCacheItem],
    radius: float | None = None,
) -> list[dict[str, Any]]:
    """非节流帧合并延续材质：按 640 空间框中心点欧氏距离匹配缓存，命中即回填。

    匹配失败 / 空缓存 / 非可回收框均保持原样（下个节流帧自动恢复），不抛错。
    """
    if not cache:
        return detection_dicts
    match_radius = float(radius if radius is not None else MATERIAL_CARRY_RADIUS)
    radius_sq = match_radius * match_radius
    for item in detection_dicts:
        if item.get("class_name") != RECYCLABLE_CLASS:
            continue
        if item.get("material"):
            continue
        box = item.get("box")
        if not box or len(box) != 4:
            continue
        x1, y1, x2, y2 = (float(value) for value in box)
        center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        best: tuple[float, MaterialCacheItem] | None = None
        for cache_item in cache:
            distance_sq = (
                (cache_item[0][0] - center[0]) ** 2 + (cache_item[0][1] - center[1]) ** 2
            )
            if best is None or distance_sq < best[0]:
                best = (distance_sq, cache_item)
        if best is not None and best[0] <= radius_sq:
            item["material"] = best[1][1]
            item["material_confidence"] = best[1][2]
    return detection_dicts
