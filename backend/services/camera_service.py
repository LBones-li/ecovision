"""摄像头设备管理：平台自适应初始化、帧读取与 FPS 计算。

本服务只负责设备层逻辑，不依赖 Streamlit，也不承载推理或持久化；
页面负责 UI 编排、推理调用、写库与资源释放语义。
"""

from __future__ import annotations

import os
from typing import Any

import cv2
import numpy as np


def open_camera(index: int = 0) -> cv2.VideoCapture:
    """平台自适应初始化摄像头。

    Windows 使用 DirectShow 后端（`CAP_DSHOW`），其余平台使用默认后端（如 Linux 的 V4L2）。
    """
    if os.name == "nt":
        return cv2.VideoCapture(index, cv2.CAP_DSHOW)
    return cv2.VideoCapture(index)


def ensure_camera_open(session_cap: Any, index: int) -> cv2.VideoCapture:
    """复用或新建摄像头句柄，并校验 `isOpened()`。

    摄像头不可用或未打开时抛 `RuntimeError`，提示用户检查设备连接。
    """
    cap = session_cap if session_cap is not None else open_camera(index)
    if not cap.isOpened():
        raise RuntimeError("摄像头不可用，请检查设备连接。")
    return cap


def read_frame_rgb(cap: cv2.VideoCapture) -> np.ndarray:
    """读取一帧并转换为 RGB ndarray。

    读帧失败时抛 `RuntimeError`；成功时返回镜像后的 RGB 图像。
    """
    ret, frame = cap.read()
    if not ret:
        raise RuntimeError("摄像头读取帧失败。")
    frame = cv2.flip(frame, 1)
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def compute_smoothed_fps(
    now: float,
    last_frame_at: float | None,
    previous_smoothed: float,
) -> tuple[float, float]:
    """按 EMA 平滑计算 FPS，返回 `(smoothed_fps, new_last_frame_at)`。

    保持实时页面既有语义：首帧无上一帧时间戳时以当前时刻为基准。
    """
    frame_at = last_frame_at if last_frame_at is not None else now
    frame_interval = max(now - frame_at, 1e-9)
    instant_fps = 1.0 / frame_interval
    smoothed = (
        instant_fps
        if previous_smoothed == 0.0
        else previous_smoothed * 0.8 + instant_fps * 0.2
    )
    return smoothed, now


def is_camera_session_expired(
    started_at: float | None,
    now: float,
    max_seconds: float,
) -> bool:
    """判断摄像头会话是否已超过时长上限。"""
    start = started_at if started_at is not None else now
    return now - start >= max_seconds
