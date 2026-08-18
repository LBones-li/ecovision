"""识别域 Pydantic 请求模型与响应序列化（接口设计 C-01~C-05）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..adapters import pil_to_data_uri


class ImageRequest(BaseModel):
    image_base64: str
    conf_threshold: float | None = Field(default=None, ge=0.1, le=0.9)


class SessionStartRequest(BaseModel):
    run_device: str | None = None
    auto_stop_after: int | None = None


class SessionStopRequest(BaseModel):
    session_id: int


def to_detect_response(
    result: Any,
    *,
    record_id: int | None = None,
    session_id: int | None = None,
    status: str | None = None,
    confidence: float | None = None,
) -> dict[str, Any]:
    """RecognitionResult → DetectResponse 契约形状（annotated_image 转 PNG data URI）。"""
    return {
        "detections": [detection.to_dict() for detection in result.detections],
        "counts": dict(result.counts),
        "inference_time_ms": float(result.inference_time_ms),
        "device": result.device,
        "model_version": result.model_version,
        "created_at": result.created_at,
        "annotated_image_base64": (
            pil_to_data_uri(result.annotated_image) if result.annotated_image else None
        ),
        "record_id": record_id,
        "session_id": session_id,
        "status": status,
        "confidence": confidence,
    }


def to_detect_batch_response(
    session: dict[str, Any],
    *,
    total_ms: float,
    summary: dict[str, Any],
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """会话行 + 结果列表 → DetectBatchResponse。"""
    return {
        "session_id": session["id"],
        "session_code": session["session_code"],
        "total_ms": total_ms,
        "summary": summary,
        "results": results,
    }


def to_session_start_data(session: dict[str, Any], expires_at: str) -> dict[str, Any]:
    return {
        "session_id": session["id"],
        "session_code": session["session_code"],
        "started_at": session["started_at"],
        "expires_at": expires_at,
    }


def to_session_stop_data(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": session["id"],
        "status": session["status"],
        "actual_count": session["actual_count"],
        "target_count": session["target_count"],
        "duration_seconds": session["duration_seconds"],
    }
