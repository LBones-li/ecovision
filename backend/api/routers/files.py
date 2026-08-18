"""文件服务路由（接口设计 M-01，游客可读）。

- `/files/eval/{name}`：评估图（H-01 images URL，从 runs/detect/val*/ 读）
- `/files/{record_id}/{resource}`：识别记录图片（data/uploads/{record_id}/，original/annotated/thumbnail）
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from config import PROJECT_ROOT

from ..response import AppError

router = APIRouter(prefix="/api/v1/files", tags=["files"])

UPLOADS_DIR = PROJECT_ROOT / "data" / "uploads"
RUNS_DIR = PROJECT_ROOT / "runs" / "detect"

RESOURCE_NAMES = {
    "original": "source.png",
    "annotated": "annotated.png",
    "thumbnail": "thumbnail.png",
}


@router.get("/eval/{name}")
def eval_file(name: str) -> FileResponse:
    """评估图（取最新 val 目录同名文件）。"""
    candidates = sorted(
        RUNS_DIR.glob(f"val*/{name}"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise AppError(404, "文件不存在")
    return FileResponse(candidates[0], media_type="image/png")


@router.get("/{record_id}/{resource}")
def record_file(record_id: int, resource: str) -> FileResponse:
    """识别记录图片（data/uploads/{record_id}/{resource}）。"""
    filename = RESOURCE_NAMES.get(resource)
    if filename is None:
        raise AppError(404, "资源类型不存在")
    path = UPLOADS_DIR / str(record_id) / filename
    if not path.is_file():
        raise AppError(404, "文件不存在")
    return FileResponse(path, media_type="image/png")
