"""实时识别 WebSocket（接口设计 C-07 /detect/realtime）。

- 帧上行（4B 大端 frame_id + JPEG）→ 推理 → 框下行
- 丢帧：receiver/processor 双任务，latest 只留最新帧
- 心跳：客户端 ping → 服务端 pong
- 节流落库：should_persist_realtime_result + realtime.throttle_seconds
- 帧配额：全局 50fps，超额降频 5fps，仍超限 429
- guest 只读：可连可看，帧推理返回 403 消息（不推理不落库）

⚠️ PEP563：WebSocket / WebSocketDisconnect 必须模块顶层 import
（from __future__ import annotations 下 FastAPI 从 __globals__ 解析字符串注解）。
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from fastapi import WebSocket  # noqa: E402 - 模块顶层导入（PEP563 注解解析）
from PIL import Image
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from repositories.recognition_repository import RecognitionRepository
from repositories.settings_repository import SettingsRepository
from repositories.user_repository import UserRepository
from services import material_service, yolo_service
from services.camera_service import compute_smoothed_fps, is_camera_session_expired
from services.recognition_service import RecognitionRecord, should_persist_realtime_result

from ..adapters import max_confidence, top_class
from ..deps import get_recognition_repo, get_settings_repo, get_user_repo
from ..security import decode_token, effective_token_secret
from ..settings import get_settings
from .detect import _resolve_status

router = APIRouter(prefix="/api/v1/detect", tags=["realtime"])

GUEST_ERROR = "游客模式无法执行此操作，请先登录"


class FrameQuota:
    """全局帧配额（进程内单例；uvicorn 单 worker 约束下安全）。"""

    GLOBAL_LIMIT = 50
    DEFAULT_FPS = 10
    DEGRADED_FPS = 5

    def __init__(self) -> None:
        self._sessions: dict[int, int] = {}

    def register(self, session_id: int, requested_fps: int = DEFAULT_FPS) -> tuple[int | None, bool]:
        """返回 (分配 fps, 是否降频)；fps=None 表示 429 拒绝。

        预算 50 为 10fps 会话额度；超预算新会话先降频 5fps 作为补偿
        （最多额外容纳到 55），仍超限才 429（契约：先降频，仍超限才 429）。
        """
        used = sum(self._sessions.values())
        if used + requested_fps <= self.GLOBAL_LIMIT:
            self._sessions[session_id] = requested_fps
            return requested_fps, False
        if used + self.DEGRADED_FPS <= self.GLOBAL_LIMIT + self.DEGRADED_FPS:
            self._sessions[session_id] = self.DEGRADED_FPS
            return self.DEGRADED_FPS, True
        return None, True

    def unregister(self, session_id: int) -> None:
        self._sessions.pop(session_id, None)

    @property
    def used(self) -> int:
        return sum(self._sessions.values())


_FRAME_QUOTA = FrameQuota()


def _resolve_user(token: str | None, user_repo: UserRepository) -> dict[str, Any] | None:
    """解析 token → user 行；无 token / 无效返回 None（游客只读）。"""
    if not token:
        return None
    settings = get_settings()
    payload = decode_token(token, effective_token_secret(settings.token_secret))
    if not payload:
        return None
    try:
        user_id = int(payload["user_id"])
    except (KeyError, TypeError, ValueError):
        return None
    return user_repo.get_user(user_id)


@router.websocket("/realtime")
async def realtime(
    websocket: WebSocket,
    user_repo: UserRepository = Depends(get_user_repo),
    repo: RecognitionRepository = Depends(get_recognition_repo),
    settings_repo: SettingsRepository = Depends(get_settings_repo),
) -> None:
    await websocket.accept()
    query = websocket.query_params
    token = query.get("token")
    session_id_str = query.get("session_id", "")

    # L1 部署级 AUTH_TOKEN（应用级 deploy_auth 对 WS 跳过，此处按 query token 校验）
    settings = get_settings()
    if settings.auth_token:
        if token != settings.auth_token and decode_token(
            token, effective_token_secret(settings.token_secret)
        ) is None:
            await websocket.close(code=4401)
            return

    # L2 鉴权 + session 校验（guest 可只读连接）
    user = _resolve_user(token, user_repo)
    try:
        session_id = int(session_id_str)
    except ValueError:
        await websocket.close(code=4404)
        return
    session = repo.get_session(session_id)
    if session is None or session["status"] != "active":
        await websocket.close(code=4404)
        return
    if user is not None and session["user_id"] != user["id"]:
        await websocket.close(code=4403)
        return

    # 帧配额：429 拒绝 / 降频提示
    fps_assigned, degraded = _FRAME_QUOTA.register(session_id)
    if fps_assigned is None:
        await websocket.send_json({"type": "error", "error": "推理负载高，已达全局帧配额上限"})
        await websocket.close(code=4429)
        return
    if degraded:
        await websocket.send_json({"type": "degraded", "error": "推理负载高，已自动降频"})

    interval = float(settings_repo.get_value("realtime.throttle_seconds", 1))
    session_seconds = float(settings_repo.get_value("realtime.session_seconds", 60))
    fps_max = float(settings_repo.get_value("realtime.fps_max", 30))
    started_at = time.perf_counter()
    last_persisted_at: float | None = None
    last_material_at: float | None = None
    material_cache: list[Any] = []
    smoothed_fps = 0.0
    last_frame_at: float | None = None
    loop = asyncio.get_event_loop()
    latest: dict[str, Any] = {}
    has_frame = asyncio.Event()
    closed = False
    send_lock = asyncio.Lock()

    async def _send(payload: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    async def receiver() -> None:
        nonlocal closed
        while not closed:
            message = await websocket.receive()
            mtype = message.get("type")
            if mtype == "websocket.disconnect":
                closed = True
                break
            if mtype != "websocket.receive":
                continue
            if message.get("text") is not None:
                try:
                    data = json.loads(message["text"])
                    if data.get("type") == "ping":
                        await _send({"type": "pong"})
                except (ValueError, TypeError):
                    pass
            elif message.get("bytes"):
                data = message["bytes"]
                latest["frame_id"] = int.from_bytes(data[:4], "big")
                latest["jpeg"] = data[4:]
                has_frame.set()

    async def processor() -> None:
        nonlocal closed, last_persisted_at, last_material_at, smoothed_fps, last_frame_at
        while not closed:
            await has_frame.wait()
            has_frame.clear()
            frame_id = latest["frame_id"]
            jpeg = latest["jpeg"]
            now = time.perf_counter()
            if is_camera_session_expired(started_at, now, session_seconds):
                repo.update_session(
                    session_id,
                    status="completed",
                    ended_at=datetime.now(timezone.utc).isoformat(),
                    duration_seconds=now - started_at,
                )
                await websocket.close(code=4400)
                closed = True
                break
            if user is None:
                # guest 只读：不推理，下行 403 消息
                await _send({
                    "frame_id": frame_id, "detections": [], "counts": {},
                    "inference_time_ms": 0.0, "fps": round(smoothed_fps, 2),
                    "persisted": False, "error": GUEST_ERROR,
                })
                continue

            # 材质推理节流：与落库节流同源（throttle_seconds），节流帧才跑材质，非节流帧靠缓存延续
            material_due = should_persist_realtime_result(now, last_material_at, interval)

            def _infer() -> Any:
                image = Image.open(io.BytesIO(jpeg)).convert("RGB")
                return yolo_service.recognize_image(
                    image, source_type="realtime", source_name=f"camera-{session_id}",
                    run_material=material_due,
                )

            result = await loop.run_in_executor(None, _infer)
            if material_due:
                last_material_at = now
                material_service.update_material_cache(material_cache, result.detections)
            status = _resolve_status(settings_repo, result.detections)
            confidence = max_confidence(result.detections)
            persisted = False
            if should_persist_realtime_result(now, last_persisted_at, interval):
                record = dataclasses.replace(
                    RecognitionRecord.from_result(result),
                    user_id=user["id"], session_id=session_id,
                    status=status, confidence=confidence,
                )
                repo.create_record_with_log(
                    record, result.created_at, "INFO", "recognition",
                    f"realtime recognition: {len(result.detections)} detections",
                )
                repo.increment_session(session_id, confidence, top_class(result.detections))
                last_persisted_at = now
                persisted = True
            smoothed_fps, last_frame_at = compute_smoothed_fps(now, last_frame_at, smoothed_fps)
            await _send({
                "frame_id": frame_id,
                "detections": material_service.merge_carried_materials(
                    [d.to_dict() for d in result.detections], material_cache,
                ),
                "counts": dict(result.counts),
                "inference_time_ms": float(result.inference_time_ms),
                "fps": round(min(smoothed_fps, fps_max), 2),
                "persisted": persisted,
                "error": None,
            })

    receiver_task = asyncio.create_task(receiver())
    processor_task = asyncio.create_task(processor())
    try:
        await receiver_task
    except WebSocketDisconnect:
        pass
    finally:
        processor_task.cancel()
        _FRAME_QUOTA.unregister(session_id)
