"""可选 OpenCV DNN 人脸检测服务（B-14）。

人脸检测是独立可选能力，**不参与四类垃圾检测主链路**：
- DNN 模型文件缺失时不报错，``detect_faces()`` 返回空结果并附可操作提示；
- 模型文件存在时使用 OpenCV DNN（SSD 人脸检测）返回人脸框。

模型放置：
    models/face_detection/deploy.prototxt
    models/face_detection/res10_300x300_ssd_iter_140000.caffemodel
或通过环境变量 ``FACE_DET_PROTO_PATH`` / ``FACE_DET_CAFFE_PATH`` 指定。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

try:
    from config import FACE_DET_CAFFE_PATH, FACE_DET_PROTO_PATH
except ModuleNotFoundError:
    from ..config import FACE_DET_CAFFE_PATH, FACE_DET_PROTO_PATH

MISSING_MODEL_MESSAGE = (
    "人脸检测模型缺失，已跳过人脸检测（不影响垃圾分类）。"
    "请放置 models/face_detection/deploy.prototxt 与 "
    "res10_300x300_ssd_iter_140000.caffemodel，"
    "或设置 FACE_DET_PROTO_PATH / FACE_DET_CAFFE_PATH。"
)


@dataclass(frozen=True)
class FaceDetectionResult:
    faces: tuple[tuple[int, int, int, int], ...]  # (x, y, width, height)
    model_loaded: bool
    message: str


def _detector_available() -> bool:
    return Path(FACE_DET_PROTO_PATH).is_file() and Path(FACE_DET_CAFFE_PATH).is_file()


def load_face_detector() -> Any | None:
    """加载 DNN 人脸检测器；模型缺失返回 None（不抛异常）。"""
    if not _detector_available():
        return None
    return cv2.dnn.readNetFromCaffe(str(FACE_DET_PROTO_PATH), str(FACE_DET_CAFFE_PATH))


def detect_faces(
    image: Image.Image | np.ndarray,
    confidence_threshold: float = 0.7,
) -> FaceDetectionResult:
    """检测人脸框；模型缺失时返回空结果与提示，不影响主链路。"""
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0 and 1")

    detector = load_face_detector()
    if detector is None:
        return FaceDetectionResult(faces=(), model_loaded=False, message=MISSING_MODEL_MESSAGE)

    array = np.asarray(image)
    if array.ndim != 3 or array.shape[2] != 3:
        array = np.asarray(image.convert("RGB")) if isinstance(image, Image.Image) else array
    height, width = array.shape[:2]
    blob = cv2.dnn.blobFromImage(
        array, 1.0, (300, 300), (104.0, 177.0, 123.0), swapRB=True
    )
    detector.setInput(blob)
    detections = detector.forward()

    faces: list[tuple[int, int, int, int]] = []
    for index in range(detections.shape[2]):
        confidence = float(detections[0, 0, index, 2])
        if confidence < confidence_threshold:
            continue
        box = detections[0, 0, index, 3:7] * np.array([width, height, width, height])
        x1, y1, x2, y2 = box.astype(int)
        faces.append((int(x1), int(y1), int(x2 - x1), int(y2 - y1)))
    return FaceDetectionResult(
        faces=tuple(faces), model_loaded=True, message=f"检测到 {len(faces)} 张人脸"
    )
