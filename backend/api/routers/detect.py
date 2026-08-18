"""识别与会话路由（接口设计 C-01~C-05，全部需登录）。

- C-01 /detect/upload：单图上传识别 + 落库
- C-02 /detect/batch：批量上传识别 + 建 upload 会话
- C-03 /detect/image：base64 单图识别（不落库）
- C-04 /detect/session/start：实时会话启动
- C-05 /detect/session/stop：实时会话停止
"""

from __future__ import annotations

import dataclasses
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile

from pathlib import Path

from repositories.recognition_repository import RecognitionRepository
from repositories.settings_repository import SettingsRepository
from services import yolo_service
from services.recognition_service import RecognitionRecord

from ..adapters import (
    base64_to_pil,
    derive_status,
    image_bytes_to_pil,
    max_confidence,
    top_class,
    validate_upload_bytes,
)
from ..deps import get_recognition_repo, get_settings_repo, require_user
from ..response import AppError, ok
from ..schemas.detect import (
    ImageRequest,
    SessionStartRequest,
    SessionStopRequest,
    to_detect_batch_response,
    to_detect_response,
    to_session_start_data,
    to_session_stop_data,
)

router = APIRouter(prefix="/api/v1/detect", tags=["detect"])

DEFAULT_RUN_DEVICE = "Edge-Nano-01"


def _resolve_threshold(
    settings_repo: SettingsRepository,
    source: str,
    conf_threshold: float | None,
) -> float:
    """conf_threshold 参数优先；缺省按 threshold.unified 开关取统一/分源阈值。"""
    if conf_threshold is not None:
        return conf_threshold
    unified = bool(settings_repo.get_value("threshold.unified", True))
    if unified:
        return float(settings_repo.get_value("threshold.value", 0.60))
    if source == "upload":
        return float(settings_repo.get_value("threshold.upload", 0.60))
    return float(settings_repo.get_value("threshold.realtime", 0.50))


def _resolve_status(settings_repo: SettingsRepository, detections: Any) -> str:
    alert_harmful = bool(settings_repo.get_value("alert.harmful", True))
    low_conf = float(settings_repo.get_value("alert.low_confidence_threshold", 0.60))
    return derive_status(detections, alert_harmful, low_conf)


def _resolve_save_original(
    settings_repo: SettingsRepository,
    requested: bool | None,
) -> bool:
    """save_original 请求参数优先；缺省取 DB 设置 upload.save_original（契约 C-01 缺省取设置）。"""
    if requested is not None:
        return requested
    return bool(settings_repo.get_value("upload.save_original", True))


def _error_result(session_id: int | None, message: str, created_at: str) -> dict[str, Any]:
    """单文件失败 → DetectResponse 形状 + error_message（C-02 红徽）。"""
    return {
        "detections": [],
        "counts": {},
        "inference_time_ms": 0.0,
        "device": "",
        "model_version": "",
        "created_at": created_at,
        "annotated_image_base64": None,
        "record_id": None,
        "session_id": session_id,
        "status": "normal",
        "confidence": None,
        "error_message": message,
    }


def _persist(
    repo: RecognitionRepository,
    result: Any,
    *,
    user_id: int,
    session_id: int | None,
    status: str,
    confidence: float | None,
    remark: str | None,
    save_original: bool = False,
    original_image: Any = None,
) -> int:
    """落库识别记录（原子写记录 + 审计日志）+ 联动会话计数 + 标注图落盘（M-01 配套）。"""
    record = dataclasses.replace(
        RecognitionRecord.from_result(result),
        user_id=user_id,
        session_id=session_id,
        status=status,
        confidence=confidence,
        remark=remark,
    )
    record_id = repo.create_record_with_log(
        record,
        result.created_at,
        "INFO",
        "recognition",
        f"recognition completed: {len(result.detections)} detections",
    )
    # 落盘标注图 + 缩略图（从数据库路径派生 uploads，测试临时库自动隔离）
    if result.annotated_image:
        try:
            upload_dir = Path(repo.database_path).parent / "uploads" / str(record_id)
            upload_dir.mkdir(parents=True, exist_ok=True)
            annotated_path = upload_dir / "annotated.png"
            result.annotated_image.save(annotated_path)
            thumbnail_path = upload_dir / "thumbnail.png"
            thumbnail = result.annotated_image.copy()
            thumbnail.thumbnail((128, 128))
            thumbnail.save(thumbnail_path)
            repo.update_record_paths(record_id, annotated_image_path=str(annotated_path), thumbnail_path=str(thumbnail_path))
            if save_original and original_image is not None:
                source_path = upload_dir / "source.png"
                original_image.save(source_path)
                repo.update_record_paths(record_id, source_image_path=str(source_path))
        except OSError:
            pass
    if session_id is not None:
        repo.increment_session(session_id, confidence, top_class(result.detections))
    return record_id


@router.post("/upload")
def detect_upload(
    file: UploadFile = File(...),
    conf_threshold: float | None = Form(default=None),
    remark: str | None = Form(default=None),
    save_original: bool | None = Form(default=None),
    session_id: int | None = Form(default=None),
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
    settings_repo: SettingsRepository = Depends(get_settings_repo),
) -> dict[str, Any]:
    """C-01 单图上传识别 + 落库。"""
    validate_upload_bytes(file.filename or "", file.size or 0)
    image = image_bytes_to_pil(file.file.read())
    threshold = _resolve_threshold(settings_repo, "upload", conf_threshold)
    result = yolo_service.recognize_image(
        image,
        conf_threshold=threshold,
        source_type="upload",
        source_name=file.filename,
    )
    status = _resolve_status(settings_repo, result.detections)
    confidence = max_confidence(result.detections)
    record_id = _persist(
        repo, result, user_id=user["id"], session_id=session_id,
        status=status, confidence=confidence, remark=remark,
        save_original=_resolve_save_original(settings_repo, save_original), original_image=image,
    )
    return ok(to_detect_response(
        result, record_id=record_id, session_id=session_id, status=status, confidence=confidence,
    ))


@router.post("/batch")
def detect_batch(
    files: list[UploadFile] = File(...),
    conf_threshold: float | None = Form(default=None),
    remark: str | None = Form(default=None),
    save_original: bool | None = Form(default=None),
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
    settings_repo: SettingsRepository = Depends(get_settings_repo),
) -> dict[str, Any]:
    """C-02 批量上传识别：建 upload 会话，逐文件识别，终态 actual+failed=target。"""
    batch_max = int(settings_repo.get_value("upload.batch_max", 20))
    files = files[:batch_max]
    started_at = datetime.now(timezone.utc).isoformat()
    session_id = repo.create_session(user["id"], "upload", None, len(files), started_at)
    session = repo.get_session(session_id)
    threshold = _resolve_threshold(settings_repo, "upload", conf_threshold)
    started_ms = time.perf_counter()
    results: list[dict[str, Any]] = []
    failed_count = 0
    total_targets = 0
    avg_conf: list[float] = []
    for file in files:
        try:
            validate_upload_bytes(file.filename or "", file.size or 0)
            image = image_bytes_to_pil(file.file.read())
            result = yolo_service.recognize_image(
                image, conf_threshold=threshold, source_type="upload", source_name=file.filename,
            )
            status = _resolve_status(settings_repo, result.detections)
            confidence = max_confidence(result.detections)
            record_id = _persist(
                repo, result, user_id=user["id"], session_id=session_id,
                status=status, confidence=confidence, remark=remark,
                save_original=_resolve_save_original(settings_repo, save_original), original_image=image,
            )
            total_targets += len(result.detections)
            if confidence is not None:
                avg_conf.append(confidence)
            item = to_detect_response(
                result, record_id=record_id, session_id=session_id, status=status, confidence=confidence,
            )
            item["error_message"] = None
        except AppError as exc:
            failed_count += 1
            results.append(_error_result(session_id, exc.message, started_at))
            continue
        except Exception:  # noqa: BLE001 - 单文件失败不阻断整批
            failed_count += 1
            results.append(_error_result(session_id, "图片识别失败", started_at))
            continue
        results.append(item)
    total_ms = (time.perf_counter() - started_ms) * 1000
    if failed_count:
        repo.update_session(session_id, failed_count=failed_count)
    summary = {
        "total_files": len(files),
        "total_targets": total_targets,
        "avg_confidence": (sum(avg_conf) / len(avg_conf)) if avg_conf else None,
        "failed_count": failed_count,
    }
    return ok(to_detect_batch_response(
        session, total_ms=total_ms, summary=summary, results=results,
    ))


@router.post("/image")
def detect_image(
    body: ImageRequest,
    user: dict[str, Any] = Depends(require_user),
    settings_repo: SettingsRepository = Depends(get_settings_repo),
) -> dict[str, Any]:
    """C-03 base64 单图识别（不落库，record_id/session_id = null）。"""
    image = base64_to_pil(body.image_base64)
    threshold = _resolve_threshold(settings_repo, "image", body.conf_threshold)
    result = yolo_service.recognize_image(
        image, conf_threshold=threshold, source_type="image", source_name=None,
    )
    status = _resolve_status(settings_repo, result.detections)
    confidence = max_confidence(result.detections)
    return ok(to_detect_response(
        result, record_id=None, session_id=None, status=status, confidence=confidence,
    ))


@router.post("/session/start")
def session_start(
    body: SessionStartRequest | None = None,
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
    settings_repo: SettingsRepository = Depends(get_settings_repo),
) -> dict[str, Any]:
    """C-04 实时会话启动：唯一 active；残留 active 会话自动停旧建新。target_count 按节流间隔×时长估算。

    2026-08-17 决策：前端刷新/断线可能残留 active 会话（异步 stop 请求丢失），用户再次点开始应
    无感恢复 —— 残留会话一律先自动结束再建新，不再 409 阻塞。
    """
    session_seconds = float(settings_repo.get_value("realtime.session_seconds", 60))
    existing = repo.active_realtime_session_exists(user["id"])
    if existing:
        existing_session = repo.get_session(existing)
        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(existing_session["started_at"])).total_seconds()
        ended_at = datetime.now(timezone.utc).isoformat()
        repo.update_session(
            existing, status="completed", ended_at=ended_at, duration_seconds=elapsed,
        )
    run_device = body.run_device if body and body.run_device else DEFAULT_RUN_DEVICE
    auto_stop = (
        body.auto_stop_after
        if body and body.auto_stop_after
        else int(session_seconds)
    )
    throttle = float(settings_repo.get_value("realtime.throttle_seconds", 1))
    target_count = max(1, int(auto_stop / throttle)) if throttle > 0 else max(1, auto_stop)
    started_at = datetime.now(timezone.utc).isoformat()
    session_id = repo.create_session(user["id"], "realtime", run_device, target_count, started_at)
    session = repo.get_session(session_id)
    expires_at = (datetime.fromisoformat(started_at) + timedelta(seconds=auto_stop)).isoformat()
    return ok(to_session_start_data(session, expires_at))


@router.post("/session/stop")
def session_stop(
    body: SessionStopRequest,
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """C-05 实时会话停止：回填 ended_at/duration/status=completed。"""
    session = repo.get_session(body.session_id)
    if session is None:
        raise AppError(404, "会话不存在")
    if session["user_id"] != user["id"]:
        raise AppError(403, "无权操作他人会话")
    if session["status"] == "completed":
        raise AppError(400, "会话已结束")
    ended_at = datetime.now(timezone.utc).isoformat()
    duration = (datetime.fromisoformat(ended_at) - datetime.fromisoformat(session["started_at"])).total_seconds()
    repo.update_session(session["id"], status="completed", ended_at=ended_at, duration_seconds=duration)
    updated = repo.get_session(session["id"])
    return ok(to_session_stop_data(updated))
