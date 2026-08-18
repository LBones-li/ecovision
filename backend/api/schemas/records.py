"""记录/会话域序列化（RecordItem/SessionItem，接口设计 D/E）。"""

from __future__ import annotations

from typing import Any


def to_record_item(row: dict[str, Any]) -> dict[str, Any]:
    """repo 记录行（含 detections）→ RecordItem 契约形状。

    URL 字段暂 null（/files 端点阶段 M 实现后补）。
    """
    detections = row.get("detections") or []
    top_class: str | None = None
    if detections:
        counts: dict[str, int] = {}
        for detection in detections:
            name = detection["class_name"]
            counts[name] = counts.get(name, 0) + 1
        top_class = max(counts, key=lambda name: counts[name])
    return {
        "id": row["id"],
        "user_id": row.get("user_id"),
        "session_id": row.get("session_id"),
        "session_code": row.get("session_code"),
        "source_type": row["source_type"],
        "source_name": row.get("source_name"),
        "backend": row["backend"],
        "model_version": row["model_version"],
        "device": row["device"],
        "run_device": row.get("run_device"),
        "inference_time_ms": row["inference_time_ms"],
        "confidence": row.get("confidence"),
        "status": row.get("status") or "normal",
        "remark": row.get("remark"),
        "created_at": row["created_at"],
        "thumbnail_url": f"/api/v1/files/{row['id']}/thumbnail" if row.get("thumbnail_path") else None,
        "original_url": f"/api/v1/files/{row['id']}/original" if row.get("source_image_path") else None,
        "annotated_url": f"/api/v1/files/{row['id']}/annotated" if row.get("annotated_image_path") else None,
        "detections_count": len(detections),
        "top_class": top_class,
    }
