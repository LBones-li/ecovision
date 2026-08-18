"""Cached model loading and runtime device selection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    import streamlit as st
except ModuleNotFoundError:
    def _cache_resource(*args, **kwargs):
        if args and callable(args[0]) and len(args) == 1:
            return args[0]
        return lambda func: func

    class _FallbackStreamlit:
        cache_resource = staticmethod(_cache_resource)

    st = _FallbackStreamlit()

try:
    from config import (
        DEVICE,
        PROJECT_ROOT,
        YOLO_MODEL_PATH,
    )
except ModuleNotFoundError:
    from ..config import (
        DEVICE,
        PROJECT_ROOT,
        YOLO_MODEL_PATH,
    )


def _resolve_resource_path(path: str | Path) -> Path:
    resource_path = Path(path)
    if not resource_path.is_absolute():
        resource_path = PROJECT_ROOT / resource_path
    return resource_path.resolve(strict=False)


def get_device(requested_device: str | None = None) -> str:
    """Return a validated Ultralytics device string."""
    import torch

    configured = (requested_device or DEVICE).strip().lower()
    if configured in {"", "auto"}:
        return "cuda:0" if torch.cuda.is_available() else "cpu"

    if configured == "cpu":
        return "cpu"

    if configured == "cuda":
        configured = "cuda:0"

    if configured.startswith("cuda:"):
        if not torch.cuda.is_available():
            raise RuntimeError(
                f"CUDA device {configured} was requested but CUDA is unavailable; "
                "set WASTE_DEVICE=cpu to use the CPU."
            )
        try:
            index = int(configured.split(":", 1)[1])
        except ValueError as exc:
            raise ValueError(f"Invalid CUDA device: {configured}") from exc
        if index < 0 or index >= torch.cuda.device_count():
            raise ValueError(
                f"CUDA device {configured} is not available; "
                f"detected {torch.cuda.device_count()} CUDA device(s)."
            )
        return configured

    raise ValueError(
        f"Unsupported device '{configured}'. Use auto, cpu, cuda, or cuda:<index>."
    )


def _weight_fingerprint(path: Path) -> tuple[int, int]:
    """轻量权重指纹 `(mtime_ns, size)`，用于缓存失效判定。

    原地替换权重会改变修改时间或大小，指纹随之变化，从而触发缓存重载。
    相比哈希，本方案不读取大文件内容，适合加载热路径。
    """
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


@st.cache_resource(show_spinner=False)
def _load_yolo_cached(
    model_path: str,
    device: str,
    fingerprint: tuple[int, int],
) -> Any:
    from ultralytics import YOLO

    path = Path(model_path)
    try:
        return YOLO(str(path))
    except Exception as exc:
        raise RuntimeError(
            f"Failed to load YOLO weights from {path}. "
            "Check the model file and the ultralytics installation."
        ) from exc


def load_yolo_model(
    model_path: str | Path = YOLO_MODEL_PATH,
    device: str | None = None,
) -> Any:
    """Load and cache the YOLO model for the selected device.

    缓存键包含权重指纹（路径、设备、`mtime_ns+size`），
    因此原地替换 `best.pt` 后缓存会失效并重新加载。
    """
    path = _resolve_resource_path(model_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"YOLO weights not found: {path}. "
            "Place best.pt in newui/models/yolov8 or set YOLO_MODEL_PATH."
        )
    resolved_device = get_device(device)
    fingerprint = _weight_fingerprint(path)
    return _load_yolo_cached(str(path), resolved_device, fingerprint)
