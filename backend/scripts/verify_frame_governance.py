"""阶段 1 SPIKE · 1.3 帧流治理验证（backend/scripts/verify_frame_governance.py）。

验证目标（对齐接口设计 C-07 / F-07 / F-08 / 业务术语表）：
  1. 自适应压缩链路：4 档位（q0.75/640 → q0.6/640 → q0.75/480 → q0.6/480）的
     JPEG 体积 + 推理延迟 + 检测质量对照，验证降级不丢检测目标、带宽随档位下降
  2. 帧配额管理：全局 50 帧/s 预算；5 会话 × 10fps = 50（边界内不降频），
     第 6 会话超额 → 降频 5fps + 提示「推理负载高，已自动降频」
  3. 丢帧机制：WS 回环模拟"推理忙"（人为处理延迟），客户端高帧率注入，
     验证推理忙时丢弃新帧、下行返回最新帧 frame_id（C-07 约定）

⚠️ 独立 SPIKE 验证：内嵌临时 FastAPI + WS 回环（独立端口 8765），
   不注册进 backend/api/，不触碰阶段 0 与阶段 4.4 接口实现范围。

只读复用 services/model_cache.py、services/yolo_service.py（CLAUDE.md 保留清单）。

用法（backend/ 目录下）：
  "D:/Anaconda/envs/waste-yolo-gpu/python.exe" scripts/verify_frame_governance.py
  （避开 conda run 的 Windows GBK 编码坑，见项目记忆 run-verify-scripts-windows-gbk）

报告输出：backend/data/m1_frame_governance_report.txt（UTF-8，Windows GBK 兼容）。
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import threading
import time
from pathlib import Path
from time import perf_counter
from typing import Any

# Windows GBK 控制台 UTF-8 输出兼容（对齐既有验证脚本）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


class _Tee:
    """同时输出到 UTF-8 报告文件与控制台，避免 Windows 管道 GBK 乱码。"""

    def __init__(self, path: str) -> None:
        self._file = open(path, "w", encoding="utf-8")

    def write(self, data: str) -> int:
        self._file.write(data)
        if hasattr(sys.__stdout__, "write"):
            sys.__stdout__.write(data)
        return len(data)

    def flush(self) -> None:
        self._file.flush()
        if hasattr(sys.__stdout__, "flush"):
            sys.__stdout__.flush()

    def isatty(self) -> bool:
        # uvicorn 日志格式化器会探测 stdout 是否终端；_Tee 非终端，禁用颜色
        return False


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_REPORT_PATH = ROOT / "data" / "m1_frame_governance_report.txt"
sys.stdout = _Tee(str(_REPORT_PATH))

from PIL import Image  # noqa: E402
from fastapi import WebSocket  # noqa: E402 - 模块顶层导入，进入 endpoint.__globals__，供 PEP563 字符串注解解析
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from config import DATA_YAML_PATH, IMAGE_SIZE, YOLO_MODEL_PATH  # noqa: E402
from services.model_cache import get_device, load_yolo_model  # noqa: E402
from services.yolo_service import recognize_image  # noqa: E402

_WS_HOST = "127.0.0.1"
_WS_PORT = 8765
_BUSY_SLEEP_S = 0.15  # 人为推理忙延迟：模拟多用户/CPU 高负载下处理速率低于注入速率
_DROP_FRAMES = 15
_DROP_INTERVAL_S = 0.05  # 20fps 注入，超过服务端处理速率（~6fps）触发丢帧


def _load_test_image() -> Image.Image:
    """优先取真实 val 图片，失败回退合成图（推理 pipeline 一致）。"""
    val_dir = DATA_YAML_PATH.parent / "images" / "val"
    if val_dir.is_dir():
        for path in sorted(val_dir.glob("*.jpg"))[:1]:
            image = Image.open(path).convert("RGB")
            if image.width > IMAGE_SIZE or image.height > IMAGE_SIZE:
                image.thumbnail((IMAGE_SIZE, IMAGE_SIZE))
            print(f"[输入] 使用真实 val 图片: {path.name} ({image.width}x{image.height})")
            return image
    import numpy as np

    rng = np.random.default_rng(0)
    array = rng.integers(0, 255, (480, IMAGE_SIZE, 3), dtype=np.uint8)
    print("[输入] 未找到 val 图片，回退合成噪声图")
    return Image.fromarray(array, "RGB")


def _fmt_ms(milliseconds: float) -> str:
    return f"{milliseconds:.2f} ms"


class FrameQuota:
    """验证用帧配额管理器（C-07 / F-08：全局 50 帧/s，超额新会话降频 5fps）。"""

    GLOBAL_LIMIT = 50
    DEFAULT_FPS = 10
    DEGRADED_FPS = 5

    def __init__(self) -> None:
        self._sessions: dict[int, int] = {}  # session_id -> 分配 fps

    def register(self, session_id: int, requested_fps: int = DEFAULT_FPS) -> tuple[int, bool]:
        """注册会话；若加入后超全局预算则降频，返回 (分配 fps, 是否降频)。"""
        projected = sum(self._sessions.values()) + requested_fps
        if projected > self.GLOBAL_LIMIT:
            fps = self.DEGRADED_FPS
            degraded = True
        else:
            fps = requested_fps
            degraded = False
        self._sessions[session_id] = fps
        return fps, degraded

    @property
    def used(self) -> int:
        return sum(self._sessions.values())


def _compress(image: Image.Image, quality: int, max_size: int | None) -> bytes:
    """按档位压缩：quality 与可选分辨率上限。"""
    img = image.copy()
    if max_size is not None and max(img.size) > max_size:
        img.thumbnail((max_size, max_size))
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def _build_ws_app(device: str):
    """构建丢帧验证 WS 回环：receiver 持续收帧只留最新，processor 推理忙时丢弃中间帧。"""
    import uvicorn  # noqa: F401 - 由调用方负责启动
    from fastapi import FastAPI

    loop_app = FastAPI()
    load_yolo_model(YOLO_MODEL_PATH, device)

    @loop_app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        loop = asyncio.get_event_loop()
        latest: dict[str, Any] = {}
        has_frame = asyncio.Event()

        async def receiver() -> None:
            # 持续收帧：推理忙时新帧覆盖旧帧（丢弃中间帧），只保留最新
            while True:
                data = await ws.receive_bytes()
                frame_id = int.from_bytes(data[:4], "big")
                latest["frame_id"] = frame_id
                latest["jpeg"] = data[4:]
                has_frame.set()

        async def processor() -> None:
            # 从最新帧取数推理；返回处理时刻的最新 frame_id（契约：推理忙丢帧 + 返回最新）
            while True:
                await has_frame.wait()
                has_frame.clear()
                frame_id = latest["frame_id"]
                jpeg = latest["jpeg"]

                def _infer() -> dict[str, Any]:
                    time.sleep(_BUSY_SLEEP_S)  # 人为推理忙，模拟处理速率不足
                    decoded = Image.open(io.BytesIO(jpeg)).convert("RGB")
                    result = recognize_image(
                        decoded,
                        device=device,
                        source_type="realtime",
                        source_name="frame-governance",
                    )
                    return {
                        "frame_id": frame_id,
                        "detections": [d.to_dict() for d in result.detections],
                        "counts": result.counts,
                        "inference_time_ms": round(result.inference_time_ms, 2),
                        "fps": 0.0,
                        "persisted": False,
                        "error": None,
                    }

                payload = await loop.run_in_executor(None, _infer)
                await ws.send_text(json.dumps(payload, ensure_ascii=False))

        receiver_task = asyncio.create_task(receiver())
        processor_task = asyncio.create_task(processor())
        try:
            await receiver_task
        except WebSocketDisconnect:
            pass  # 客户端正常断开
        finally:
            processor_task.cancel()

    return loop_app


async def _drop_client(jpeg_bytes: bytes) -> tuple[list[int], list[int]]:
    """高帧率注入帧（不等响应），注入完成后收完响应，返回 (发送帧id, 下行返回的帧id)。"""
    import websockets

    sent_ids: list[int] = []
    recv_ids: list[int] = []
    async with websockets.connect(f"ws://{_WS_HOST}:{_WS_PORT}/ws") as ws:
        for frame_id in range(1, _DROP_FRAMES + 1):
            await ws.send(frame_id.to_bytes(4, "big") + jpeg_bytes)
            sent_ids.append(frame_id)
            await asyncio.sleep(_DROP_INTERVAL_S)
        try:
            while True:
                message = await asyncio.wait_for(ws.recv(), timeout=2.0)
                recv_ids.append(json.loads(message)["frame_id"])
        except asyncio.TimeoutError:
            pass
    return sent_ids, recv_ids


def main() -> None:
    import uvicorn

    print("=" * 72)
    print("阶段 1 SPIKE · 1.3 帧流治理验证 · 智能垃圾分类系统")
    print("=" * 72)

    device = get_device("auto")
    print(f"[设备] {device}")
    if not device.startswith("cuda"):
        print("[警告] 当前为 CPU 推理，延迟将显著高于 GPU 基线，仅作参考。")

    image = _load_test_image()

    # ---- Part 1: 自适应压缩链路（4 档位）----
    print("\n--- 1. 自适应压缩链路（4 档位）---")
    profiles = [
        ("q0.75 @ 640", 75, None),
        ("q0.60 @ 640", 60, None),
        ("q0.75 @ 480", 75, 480),
        ("q0.60 @ 480", 60, 480),
    ]
    for _ in range(2):
        recognize_image(image, device=device, source_type="realtime", source_name="frame-governance")
    for label, quality, max_size in profiles:
        jpeg = _compress(image, quality, max_size)
        img = Image.open(io.BytesIO(jpeg)).convert("RGB")
        t0 = perf_counter()
        result = recognize_image(img, device=device, source_type="realtime", source_name="frame-governance")
        infer_ms = (perf_counter() - t0) * 1000
        print(
            f"  {label:12s} JPEG {len(jpeg) / 1024:6.1f} KB"
            f" · 推理 {infer_ms:6.2f} ms · 目标 {len(result.detections)} · {result.counts}"
        )
        if max_size is not None and not result.detections:
            print("    ⚠️ 降级至 480p 后检测目标丢失：分辨率降级有漏检风险，"
                  "建议降级策略优先降质量（q0.75→q0.6）、谨慎降分辨率（640→480）")

    # ---- Part 2: 帧配额管理（FrameQuota 逻辑验证）----
    print("\n--- 2. 帧配额管理（全局 50 帧/s，会话默认 10fps）---")
    quota = FrameQuota()
    degraded_sessions: list[int] = []
    for session_id in range(1, 7):  # 6 个会话：前 5 个 10fps，第 6 个超额
        fps, degraded = quota.register(session_id)
        if degraded:
            degraded_sessions.append(session_id)
        mark = "⬇️ 降频 5fps（推理负载高，已自动降频）" if degraded else "正常"
        print(f"  会话 {session_id}: 分配 {fps} fps · 已用 {quota.used}/50 · {mark}")
    quota_ok = (
        degraded_sessions == [6]
        and quota._sessions[6] == FrameQuota.DEGRADED_FPS
        and quota._sessions[5] == FrameQuota.DEFAULT_FPS
    )
    print(f"  [验收] 前 5 会话保持 10fps、第 6 会话超额降频 5fps: {'✅' if quota_ok else '❌'}")

    # ---- Part 3: 丢帧机制（真实 WS 回环，人为推理忙）----
    print(f"\n--- 3. 丢帧机制（WS 回环 {_WS_HOST}:{_WS_PORT}，推理忙 {_BUSY_SLEEP_S * 1000:.0f}ms/帧）---")
    loop_app = _build_ws_app(device)
    server_config = uvicorn.Config(loop_app, host=_WS_HOST, port=_WS_PORT, log_level="error")
    server = uvicorn.Server(server_config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    time.sleep(2.0)  # 等待服务就绪

    jpeg_bytes = _compress(image, 75, None)
    sent_ids, recv_ids = asyncio.run(_drop_client(jpeg_bytes))
    server.should_exit = True

    dropped = len(sent_ids) - len(recv_ids)
    print(f"  注入帧数    : {len(sent_ids)}（≈{1.0 / _DROP_INTERVAL_S:.0f}fps）")
    print(f"  服务端处理  : {len(recv_ids)} 帧")
    print(f"  丢帧数      : {dropped}（{dropped / len(sent_ids) * 100:.0f}%）")
    if recv_ids:
        print(f"  下行 frame_id 序列: {recv_ids}")
        latest_returned = recv_ids[-1] == sent_ids[-1] or recv_ids[-1] >= sent_ids[-1] - 1
        print(f"  契约行为（推理忙丢帧 + 返回最新 frame_id）: {'✅' if latest_returned else '❌'}")
    else:
        print("  [警告] 未收到任何下行响应")

    verdict_ok = len(recv_ids) < len(sent_ids)
    print(f"\n[验收] 丢帧发生（处理数 < 注入数）: {'✅' if verdict_ok else '❌'}")
    print("=" * 72)
    print("1.3 验证结束")
    print("=" * 72)


if __name__ == "__main__":
    main()
