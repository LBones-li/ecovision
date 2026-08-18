"""鲁棒性路由（接口设计 I-01，需登录，同步执行）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from services import perturbation, yolo_service

from ..deps import require_user
from ..response import AppError, ok
from ..schemas.robust import RobustRunRequest

router = APIRouter(prefix="/api/v1/robust", tags=["robust"])


def _recognize_fn(image: Any) -> list[str]:
    result = yolo_service.recognize_image(image, source_type="robust", run_material=False)
    return [detection.class_name for detection in result.detections]


@router.post("/run")
def robust_run(
    body: RobustRunRequest | None = None,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    """I-01 鲁棒性测试（同步；overall_accuracy 供首页健康卡）。"""
    image_count = body.image_count if body and body.image_count else 10
    scenes = body.scenes if body and body.scenes else list(perturbation.SCENES)
    try:
        images = perturbation.load_val_images(limit=image_count)
    except FileNotFoundError:
        raise AppError(400, "数据集不可用")
    results = perturbation.run_robustness_test(images, _recognize_fn, scenes=scenes)
    overall = sum(result.accuracy for result in results) / len(results) if results else 0.0
    return ok({
        "results": [
            {"scene": result.scene, "passed": result.passed, "total": result.total, "accuracy": result.accuracy}
            for result in results
        ],
        "overall_accuracy": round(overall, 4),
    })
