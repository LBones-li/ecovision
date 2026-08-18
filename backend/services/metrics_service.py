"""Read-only metrics snapshots for Streamlit pages."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    from config import PROJECT_ROOT
except ModuleNotFoundError:
    from ..config import PROJECT_ROOT


try:
    REPORT_TIMEZONE = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    # Windows installations without tzdata still have a fixed UTC+8 Shanghai offset.
    REPORT_TIMEZONE = timezone(timedelta(hours=8), name="Asia/Shanghai")


@dataclass(frozen=True)
class DashboardSnapshot:
    today_record_count: int
    average_confidence: float | None
    latest_model_version: str | None
    recent_records: tuple[dict[str, Any], ...]
    class_counts: dict[str, int]
    daily_counts: tuple[dict[str, Any], ...]
    hourly_counts: tuple[dict[str, Any], ...]


def _report_day_context(now: datetime | None = None) -> tuple[datetime, datetime, datetime]:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        current = current.replace(tzinfo=timezone.utc)
    local = current.astimezone(REPORT_TIMEZONE)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    return start_local, end_local, current


def utc_day_bounds(now: datetime | None = None) -> tuple[str, str]:
    """Return the UTC bounds of the current report-timezone calendar day."""
    start_local, end_local, _ = _report_day_context(now)
    return start_local.astimezone(timezone.utc).isoformat(), end_local.astimezone(
        timezone.utc
    ).isoformat()


def _fill_periods(rows: list[dict[str, Any]], periods: list[str]) -> tuple[dict[str, Any], ...]:
    values = {str(row["period"]): int(row["count"]) for row in rows}
    return tuple({"period": period, "count": values.get(period, 0)} for period in periods)


def build_dashboard_snapshot(
    repository: Any,
    now: datetime | None = None,
    recent_limit: int = 4,
    user_id: int | None = None,
) -> DashboardSnapshot:
    start, end = utc_day_bounds(now)
    start_local, _, _ = _report_day_context(now)
    recent = tuple(repository.get_recent_records(limit=recent_limit, user_id=user_id))
    latest_model = recent[0]["model_version"] if recent else None
    daily_start_local = start_local - timedelta(days=6)
    daily_start = daily_start_local.astimezone(timezone.utc)
    offset_minutes = int(start_local.utcoffset().total_seconds() // 60)
    daily_rows = repository.count_by_time_range(
        daily_start.isoformat(), end, timezone_offset_minutes=offset_minutes, user_id=user_id
    )
    daily_periods = [
        (daily_start_local + timedelta(days=offset)).date().isoformat()
        for offset in range(7)
    ]
    hour_rows = repository.count_by_hour(
        start, end, timezone_offset_minutes=offset_minutes, user_id=user_id
    )
    return DashboardSnapshot(
        today_record_count=repository.count_records(start, end, user_id=user_id),
        average_confidence=repository.average_confidence(start, end, user_id=user_id),
        latest_model_version=latest_model,
        recent_records=recent,
        class_counts=repository.count_by_class(start, end, user_id=user_id),
        daily_counts=_fill_periods(daily_rows, daily_periods),
        hourly_counts=_fill_periods(hour_rows, [f"{hour:02d}" for hour in range(24)]),
    )


def build_log_snapshot(repository: Any, level: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    return repository.get_logs(level=level, limit=limit)


def build_log_summary(
    repository: Any,
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    """J-02 日志聚合：{total, errors_today, levels:{ERROR,WARN,INFO,DEBUG}}（type=system）。"""
    levels = repository.count_logs_by_level(start_time, end_time, type_="system")
    return {
        "total": repository.count_logs(start_time, end_time, type_="system"),
        "errors_today": int(levels.get("ERROR", 0)),
        "levels": {
            "ERROR": int(levels.get("ERROR", 0)),
            "WARN": int(levels.get("WARN", 0)),
            "INFO": int(levels.get("INFO", 0)),
            "DEBUG": int(levels.get("DEBUG", 0)),
        },
    }


def build_records_summary(
    repository: Any,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    user_id: int | None = None,
    source_type: str | None = None,
    status: str | None = None,
    keyword: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """D-04 记录概览：{total, source_distribution, avg_confidence, alert_count,
    low_confidence_count, top_classes, today_count}。"""
    total = repository.count_records(
        start_time=start_time, end_time=end_time, user_id=user_id,
        source_type=source_type, status=status, keyword=keyword,
    )
    source_dist = repository.source_distribution(start_time=start_time, end_time=end_time, user_id=user_id)
    statuses = repository.status_counts(start_time=start_time, end_time=end_time, user_id=user_id)
    top = repository.count_by_class(start_time=start_time, end_time=end_time, user_id=user_id)
    today_start, today_end = utc_day_bounds(now)
    today_count = repository.count_records(start_time=today_start, end_time=today_end, user_id=user_id)
    return {
        "total": total,
        "source_distribution": {
            "realtime": int(source_dist.get("realtime", 0)),
            "upload": int(source_dist.get("upload", 0)),
        },
        "avg_confidence": repository.average_confidence(
            start_time=start_time, end_time=end_time, user_id=user_id,
        ),
        "alert_count": int(statuses.get("alert", 0)),
        "low_confidence_count": int(statuses.get("low_confidence", 0)),
        "top_classes": [
            {"class_name": name, "count": count}
            for name, count in sorted(top.items(), key=lambda item: -item[1])[:5]
        ],
        "today_count": today_count,
    }


def build_stats_overview(
    repository: Any,
    *,
    source_type: str = "all",
    range_: str = "week",
    timezone_offset_minutes: int = 480,
    user_id: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """F-02 数据概览：{kpi, category_distribution, source_compare, hourly, heatmap, category_table}。"""
    today_start, today_end = utc_day_bounds(now)
    start_local, _, _ = _report_day_context(now)
    if range_ == "today":
        start, end = today_start, today_end
    elif range_ == "month":
        start = (start_local - timedelta(days=29)).astimezone(timezone.utc)
        end = today_end
    else:  # week（默认）
        start = (start_local - timedelta(days=6)).astimezone(timezone.utc)
        end = today_end
    src = source_type if source_type in ("realtime", "upload") else None
    category = repository.count_by_class(start, end, user_id=user_id)
    source_dist = repository.source_distribution(start, end, user_id=user_id)
    hourly = repository.count_by_hour(
        start, end, timezone_offset_minutes=timezone_offset_minutes, user_id=user_id,
    )
    daily = repository.count_by_time_range(
        start, end, timezone_offset_minutes=timezone_offset_minutes, user_id=user_id,
    )
    kpi = {
        "total_records": repository.count_records(start, end, user_id=user_id, source_type=src),
        "today_records": repository.count_records(today_start, today_end, user_id=user_id, source_type=src),
        "avg_confidence": repository.average_confidence(start, end, user_id=user_id),
        "realtime_sessions_today": repository.count_sessions(today_start, today_end, "realtime", user_id),
        "realtime_fps": 0,
        "realtime_avg_ms": repository.avg_inference_time(start, end, "realtime", user_id) or 0,
        "upload_batches_today": repository.count_sessions(today_start, today_end, "upload", user_id),
        "upload_files_today": repository.count_records(today_start, today_end, user_id=user_id, source_type="upload"),
        "avg_targets_per_batch": repository.avg_session_target(start, end, "upload", user_id) or 0,
    }
    return {
        "kpi": kpi,
        "category_distribution": [
            {"class_name": name, "count": count}
            for name, count in sorted(category.items(), key=lambda item: -item[1])
        ],
        "source_compare": {
            "realtime": int(source_dist.get("realtime", 0)),
            "upload": int(source_dist.get("upload", 0)),
        },
        "hourly": hourly,
        "heatmap": [
            {"day": row["period"], "hour": "00", "count": row["count"]} for row in daily
        ],
        "category_table": [
            {"class_name": name, "count": count, "avg_confidence": None}
            for name, count in sorted(category.items(), key=lambda item: -item[1])
        ],
    }


def build_stats_trend(
    repository: Any,
    *,
    granularity: str,
    source_type: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    timezone_offset_minutes: int = 480,
    user_id: int | None = None,
) -> dict[str, Any]:
    """F-03 趋势：{granularity, periods}（day 或 hour）。"""
    if granularity == "hour":
        periods = repository.count_by_hour(
            start_time, end_time, timezone_offset_minutes=timezone_offset_minutes, user_id=user_id,
        )
    else:
        periods = repository.count_by_time_range(
            start_time, end_time, timezone_offset_minutes=timezone_offset_minutes, user_id=user_id,
        )
    return {"granularity": granularity, "periods": periods}


def build_today_hourly_classes(
    repository: Any,
    start_time: str,
    end_time: str,
    timezone_offset_minutes: int = 480,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    """F-01 today_hourly_classes：按小时类别分布，补 24 小时空桶。"""
    raw = repository.count_by_hour_class(
        start_time,
        end_time,
        timezone_offset_minutes=timezone_offset_minutes,
        user_id=user_id,
    )
    return [
        {"hour": hour, "counts": raw.get(f"{hour:02d}", {})}
        for hour in range(24)
    ]


@dataclass(frozen=True)
class EvaluationSnapshot:
    """Snapshot of the newest YOLO val evaluation for the evaluate page."""

    model_version: str
    device: str
    created_at: str
    mAP50: float
    mAP50_95: float
    precision: float
    recall: float
    names: tuple[str, ...]
    per_class: dict[str, dict[str, float]]
    save_dir: Path
    confusion_matrix_png: Path | None
    pr_curve_png: Path | None
    f1_curve_png: Path | None


def _latest_metrics_json() -> Path | None:
    base = PROJECT_ROOT / "runs" / "detect"
    if not base.is_dir():
        return None
    candidates = sorted(
        base.glob("val*/metrics.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def load_evaluation_snapshot() -> EvaluationSnapshot | None:
    """Return the newest val evaluation snapshot, or None when absent or unreadable."""
    metrics_json = _latest_metrics_json()
    if metrics_json is None:
        return None
    try:
        data = json.loads(metrics_json.read_text(encoding="utf-8"))
        save_dir = metrics_json.parent

        def image_file(name: str) -> Path | None:
            path = save_dir / name
            return path if path.is_file() else None

        per_class = {
            str(name): {key: float(value) for key, value in values.items()}
            for name, values in data.get("per_class", {}).items()
        }
        return EvaluationSnapshot(
            model_version=data.get("model_version", "unknown"),
            device=data.get("device", "unknown"),
            created_at=data.get("created_at", ""),
            mAP50=float(data["mAP50"]),
            mAP50_95=float(data["mAP50_95"]),
            precision=float(data["precision"]),
            recall=float(data["recall"]),
            names=tuple(data.get("names", [])),
            per_class=per_class,
            save_dir=save_dir,
            confusion_matrix_png=image_file("confusion_matrix_normalized.png"),
            pr_curve_png=image_file("BoxPR_curve.png"),
            f1_curve_png=image_file("BoxF1_curve.png"),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
