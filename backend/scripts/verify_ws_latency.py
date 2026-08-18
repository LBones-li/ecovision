"""阶段 1 SPIKE · 1.2 实时 WS 延迟实测（backend/scripts/verify_ws_latency.py）。

验证目标（对齐接口设计 C-07）：
  1. 模拟浏览器真实链路：Canvas JPEG 压缩(q75) → WS 二进制上行（4B frame_id + JPEG bytes）
     → 服务端 recognize_image 推理 → JSON 下行
  2. 实测端到端往返延迟，验收口径 **p95 < 300ms**（M0 关键验证）
  3. 附带基线：上行带宽估算、服务端推理占比、与 1.1 双设备基线开销分解

⚠️ 独立 SPIKE 验证：内嵌临时 FastAPI + WS 回环（独立端口 8765），
   不注册进 backend/api/，不触碰阶段 0（0.2/0.3）与阶段 4.4 接口实现范围。

只读复用 services/model_cache.py、services/yolo_service.py（CLAUDE.md 保留清单）。

用法（backend/ 目录下）：
  "D:/Anaconda/envs/waste-yolo-gpu/python.exe" scripts/verify_ws_latency.py
  （避开 conda run 的 Windows GBK 编码坑，见项目记忆 run-verify-scripts-windows-gbk）

报告输出：backend/data/m1_ws_latency_report.txt（UTF-8，Windows GBK 兼容）。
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
_REPORT_PATH = ROOT / "data" / "m1_ws_latency_report.txt"
sys.stdout = _Tee(str(_REPORT_PATH))

from PIL import Image  # noqa: E402
from fastapi import WebSocket  # noqa: E402 - 模块顶层导入，进入 endpoint.__globals__，供 PEP563 字符串注解解析
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from config import DATA_YAML_PATH, IMAGE_SIZE, YOLO_MODEL_PATH  # noqa: E402
from services.model_cache import get_device, load_yolo_model  # noqa: E402
from services.yolo_service import recognize_image  # noqa: E402

_WS_HOST = "127.0.0.1"
_WS_PORT = 8765
_JPEG_QUALITY = 75  # 对齐前端 Canvas toBlob 默认 q0.75
_WARMUP_FRAMES = 3
_SAMPLE_FRAMES = 30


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


def _percentile(sorted_values: list[float], ratio: float) -> float:
    if not sorted_values:
        return 0.0
    index = min(len(sorted_values) - 1, int(len(sorted_values) * ratio))
    return sorted_values[index]


def _build_ws_app(device: str):
    """构建独立 WS 回环 app（不注册进 backend/api，纯 SPIKE 验证）。"""
    import uvicorn  # noqa: F401 - 由调用方负责启动
    from fastapi import FastAPI

    loop_app = FastAPI()
    model = load_yolo_model(YOLO_MODEL_PATH, device)

    @loop_app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        loop = asyncio.get_event_loop()
        try:
            while True:
                data = await ws.receive_bytes()
                # 对齐 C-07：4 字节大端 frame_id 前缀 + JPEG bytes
                frame_id = int.from_bytes(data[:4], "big")
                decoded = Image.open(io.BytesIO(data[4:])).convert("RGB")

                def _infer() -> dict[str, Any]:
                    result = recognize_image(
                        decoded,
                        device=device,
                        source_type="realtime",
                        source_name="ws-latency",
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
        except WebSocketDisconnect:
            pass  # 客户端正常断开，清理退出

    return loop_app, model


async def _ws_client(image: Image.Image, jpeg_bytes: bytes) -> list[float]:
    """客户端模拟浏览器：warmup 后连续发送帧，统计 send→recv 往返延迟。"""
    import websockets

    latencies: list[float] = []
    frame_id = 0
    async with websockets.connect(f"ws://{_WS_HOST}:{_WS_PORT}/ws") as ws:
        for _ in range(_WARMUP_FRAMES):
            await ws.send(frame_id.to_bytes(4, "big") + jpeg_bytes)
            await ws.recv()
            frame_id += 1
        for _ in range(_SAMPLE_FRAMES):
            frame = frame_id.to_bytes(4, "big") + jpeg_bytes
            t0 = perf_counter()
            await ws.send(frame)
            await ws.recv()
            latencies.append((perf_counter() - t0) * 1000)
            frame_id += 1
    return latencies


def main() -> None:
    import uvicorn

    print("=" * 72)
    print("阶段 1 SPIKE · 1.2 实时 WS 延迟实测 · 智能垃圾分类系统")
    print("=" * 72)

    device = get_device("auto")
    print(f"[设备] {device}")
    if not device.startswith("cuda"):
        print("[警告] 当前为 CPU 推理，延迟将显著高于 GPU 基线，仅作参考。")

    image = _load_test_image()
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=_JPEG_QUALITY)
    jpeg_bytes = buffer.getvalue()
    print(f"[帧] JPEG q{_JPEG_QUALITY} · {jpeg_bytes.__len__() / 1024:.0f} KB/帧")

    # 1) 服务端推理基线（recognize_image，含标注图生成的保守口径）
    print("\n--- 1. 服务端推理基线（recognize_image）---")
    for _ in range(3):
        recognize_image(image, device=device, source_type="realtime", source_name="ws-latency")
    infer_times = []
    for _ in range(10):
        t0 = perf_counter()
        recognize_image(image, device=device, source_type="realtime", source_name="ws-latency")
        infer_times.append((perf_counter() - t0) * 1000)
    infer_avg = sum(infer_times) / len(infer_times)
    print(f"  推理耗时: 平均 {_fmt_ms(infer_avg)} · 最小 {_fmt_ms(min(infer_times))}")

    # 2) 启动独立 WS 回环服务（独立端口，不碰 backend/api）
    print(f"\n--- 2. WS 回环服务（{_WS_HOST}:{_WS_PORT}）---")
    loop_app, _model = _build_ws_app(device)
    server_config = uvicorn.Config(loop_app, host=_WS_HOST, port=_WS_PORT, log_level="error")
    server = uvicorn.Server(server_config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    time.sleep(2.0)  # 等待服务就绪

    latencies = asyncio.run(_ws_client(image, jpeg_bytes))
    server.should_exit = True

    # 3) 延迟统计
    latencies.sort()
    avg_ms = sum(latencies) / len(latencies)
    stats = {
        "avg": avg_ms,
        "p50": _percentile(latencies, 0.50),
        "p95": _percentile(latencies, 0.95),
        "p99": _percentile(latencies, 0.99),
        "max": latencies[-1],
    }
    print(f"  采样 {len(latencies)} 帧往返延迟（含编解码/网络/推理全链路）:")
    for key, value in stats.items():
        print(f"    {key:4s}: {_fmt_ms(value)}")
    passed = stats["p95"] < 300.0
    print(f"  验收目标（p95<300ms）: {'✅' if passed else '❌'}")

    # 4) 上行带宽估算（15fps）
    jpeg_kb = len(jpeg_bytes) / 1024
    print("\n--- 3. 上行带宽估算 ---")
    for fps in (10, 15):
        print(f"  {fps} fps × {jpeg_kb:.0f} KB/帧 ≈ {jpeg_kb * fps / 1024:.2f} MB/s 上行")

    # 5) 开销分解
    print("\n--- 4. 开销分解（RTT − 服务端推理）---")
    overhead = avg_ms - infer_avg
    print(f"  往返平均      : {_fmt_ms(avg_ms)}")
    print(f"  服务端推理平均: {_fmt_ms(infer_avg)}（含标注图生成，保守口径）")
    print(f"  网络+编解码开销: {_fmt_ms(max(overhead, 0.0))}")

    print(f"\n[验收] WS 往返 p95 = {_fmt_ms(stats['p95'])}"
          f" → {'达标 ✅' if passed else '未达标 ❌'}")
    print("=" * 72)
    print("1.2 验证结束")
    print("=" * 72)


if __name__ == "__main__":
    main()
