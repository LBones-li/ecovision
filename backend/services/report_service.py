"""CSV exports for persisted recognition and system log data."""

from __future__ import annotations

import csv
import io
import re
from typing import Any, Iterable


MAX_EXPORT_ROWS = 1000


RECOGNITION_FIELDS = (
    "record_id",
    "created_at",
    "source_type",
    "source_name",
    "backend",
    "model_version",
    "device",
    "inference_time_ms",
    "class_id",
    "class_name",
    "confidence",
    "x1",
    "y1",
    "x2",
    "y2",
    "area",
)
LOG_FIELDS = ("id", "created_at", "level", "module", "message")


_DANGEROUS_CELL = re.compile(r"^[\s\x00-\x1f﻿]*[=+\-@]")


def _safe_cell(value: Any) -> Any:
    if isinstance(value, str) and _DANGEROUS_CELL.match(value):
        return "'" + value
    return value


def recognition_rows(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in records:
        detections = record.get("detections") or [None]
        for detection in detections:
            box = detection.get("box", []) if detection else []
            rows.append(
                {
                    "record_id": record.get("id"),
                    "created_at": record.get("created_at"),
                    "source_type": record.get("source_type"),
                    "source_name": record.get("source_name"),
                    "backend": record.get("backend"),
                    "model_version": record.get("model_version"),
                    "device": record.get("device"),
                    "inference_time_ms": record.get("inference_time_ms"),
                    "class_id": detection.get("class_id") if detection else "",
                    "class_name": detection.get("class_name") if detection else "",
                    "confidence": detection.get("confidence") if detection else "",
                    "x1": box[0] if len(box) > 0 else "",
                    "y1": box[1] if len(box) > 1 else "",
                    "x2": box[2] if len(box) > 2 else "",
                    "y2": box[3] if len(box) > 3 else "",
                    "area": detection.get("area") if detection else "",
                }
            )
    return rows


def _to_csv(rows: Iterable[dict[str, Any]], fields: tuple[str, ...]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: _safe_cell(row.get(field, "")) for field in fields})
    return buffer.getvalue()


def recognition_csv(records: Iterable[dict[str, Any]]) -> str:
    return _to_csv(recognition_rows(records), RECOGNITION_FIELDS)


def log_csv(logs: Iterable[dict[str, Any]]) -> str:
    return _to_csv(logs, LOG_FIELDS)


def _validate_limit(limit: int) -> int:
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ValueError("export limit must be a positive integer")
    if limit > MAX_EXPORT_ROWS:
        raise ValueError(f"export limit must not exceed {MAX_EXPORT_ROWS}")
    return limit


def export_recognition_csv(
    repository: Any,
    start_time: str | None = None,
    end_time: str | None = None,
    limit: int = MAX_EXPORT_ROWS,
    source_type: str | None = None,
    keyword: str | None = None,
    user_id: int | None = None,
) -> str:
    limit = _validate_limit(limit)
    records = repository.get_records(
        start_time, end_time, limit + 1,
        user_id=user_id, source_type=source_type, keyword=keyword,
    )
    if len(records) > limit:
        raise ValueError("recognition export exceeds the configured row limit")
    return recognition_csv(records)


def export_log_csv(
    repository: Any,
    start_time: str | None = None,
    end_time: str | None = None,
    limit: int = 100,
    level: str | None = None,
    type_: str | None = None,
) -> str:
    limit = _validate_limit(limit)
    logs = repository.get_logs(
        start_time=start_time, end_time=end_time, limit=limit + 1,
        level=level, type_=type_,
    )
    if len(logs) > limit:
        raise ValueError("log export exceeds the configured row limit")
    return log_csv(logs)
