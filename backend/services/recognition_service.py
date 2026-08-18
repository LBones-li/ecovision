"""Conversion of inference results into persistence-safe records."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    try:
        from services.yolo_service import RecognitionResult
    except ModuleNotFoundError:
        from .yolo_service import RecognitionResult


def should_persist_realtime_result(
    now: float,
    last_persisted_at: float | None,
    interval_seconds: float,
) -> bool:
    if last_persisted_at is None:
        return True
    return now - last_persisted_at >= interval_seconds


@dataclass(frozen=True)
class RecognitionDetection:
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
class RecognitionRecord:
    source_type: str
    source_name: str | None
    backend: str
    model_version: str
    device: str
    inference_time_ms: float
    created_at: str
    detections: tuple[RecognitionDetection, ...]
    # 扩展列（契约落库；None 默认，路由层用 dataclasses.replace 填充）
    user_id: int | None = None
    session_id: int | None = None
    run_device: str | None = None
    confidence: float | None = None
    status: str | None = None
    remark: str | None = None
    source_image_path: str | None = None
    annotated_image_path: str | None = None
    thumbnail_path: str | None = None

    @classmethod
    def from_result(cls, result: RecognitionResult) -> "RecognitionRecord":
        return cls(
            source_type=result.source_type,
            source_name=result.source_name,
            backend=result.backend,
            model_version=result.model_version,
            device=result.device,
            inference_time_ms=float(result.inference_time_ms),
            created_at=result.created_at,
            detections=tuple(
                RecognitionDetection(
                    class_id=detection.class_id,
                    class_name=detection.class_name,
                    confidence=float(detection.confidence),
                    box=tuple(float(value) for value in detection.box),
                    area=float(detection.area),
                    material=detection.material,
                    material_confidence=detection.material_confidence,
                )
                for detection in result.detections
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "source_name": self.source_name,
            "backend": self.backend,
            "model_version": self.model_version,
            "device": self.device,
            "inference_time_ms": self.inference_time_ms,
            "created_at": self.created_at,
            "detections": [detection.to_dict() for detection in self.detections],
            "user_id": self.user_id,
            "session_id": self.session_id,
            "run_device": self.run_device,
            "confidence": self.confidence,
            "status": self.status,
            "remark": self.remark,
            "source_image_path": self.source_image_path,
            "annotated_image_path": self.annotated_image_path,
            "thumbnail_path": self.thumbnail_path,
        }


def build_recognition_record(result: RecognitionResult) -> RecognitionRecord:
    return RecognitionRecord.from_result(result)


def serialize_recognition_result(result: RecognitionResult) -> dict[str, Any]:
    """Return a JSON/database-safe representation without image objects."""
    return build_recognition_record(result).to_dict()


def save_recognition_result(result: RecognitionResult, repository: Any) -> int:
    """Persist a result and its informational system event atomically."""
    record = build_recognition_record(result)
    message = f"{result.source_type} recognition completed: {len(result.detections)} detections"
    if hasattr(repository, "create_record_with_log"):
        return repository.create_record_with_log(
            record,
            result.created_at,
            "INFO",
            "recognition",
            message,
        )
    record_id = repository.create_record(record)
    if hasattr(repository, "create_log"):
        repository.create_log(result.created_at, "INFO", "recognition", message)
    return record_id
