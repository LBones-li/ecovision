"""M0 实时链路可行性验证脚本（对应 docs/architecture-react-rebuild.md §6 / §11）。

验证目标：
  1. YOLO 模型首载耗时（best.pt，GPU）
  2. GPU 单帧推理耗时（yolov8n@640，锁内语义）
  3. 浏览器帧链路端到端延迟模拟：
     Canvas JPEG 压缩(≈PIL q75) → base64 → 解码 → predict → 检测框 JSON 序列化
  4. 15fps 上行带宽估算（JPEG 体积 × 帧率）
  5. 多用户推理配额模型：N 用户 × 15fps 的串行推理总预算是否 < 1s
  6. （可选）若 fastapi + uvicorn + websockets 可用，起真实 WS 回环测端到端往返延迟

用法：
  conda run -n waste-yolo-gpu python scripts/verify_m0_realtime.py
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
from pathlib import Path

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


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_REPORT_PATH = ROOT / "data" / "m0_realtime_report.txt"
sys.stdout = _Tee(str(_REPORT_PATH))

from PIL import Image

from config import IMAGE_SIZE, YOLO_MODEL_PATH
from services.model_cache import get_device, load_yolo_model
from services.yolo_service import parse_detections


def _load_test_image() -> Image.Image:
    """优先取真实 val 图片，失败回退合成图（推理 pipeline 一致）。"""
    val_dir = (
        ROOT
        / "垃圾四类检测YOLO"
        / "垃圾四类检测YOLO"
        / "垃圾四类检测YOLO"
        / "images"
        / "val"
    )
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


def _fmt_ms(seconds: float) -> str:
    return f"{seconds * 1000:.2f} ms"


def main() -> None:
    print("=" * 72)
    print("M0 实时链路可行性验证 · 智能垃圾分类系统")
    print("=" * 72)

    device = get_device("auto")
    print(f"[设备] {device}")
    if not device.startswith("cuda"):
        print("[警告] 当前为 CPU 推理，延迟将显著高于 GPU 基线，仅作参考。")

    image = _load_test_image()

    # 1) 模型首载耗时
    print("\n--- 1. 模型首载（best.pt）---")
    t0 = time.perf_counter()
    model = load_yolo_model(YOLO_MODEL_PATH, device)
    load_s = time.perf_counter() - t0
    print(f"首载耗时: {load_s:.2f} s")
    print(f"模型版本: {model.version if hasattr(model, 'version') else 'n/a'}")

    # 2) GPU 单帧推理耗时（warmup 后 n 次平均）
    print(f"\n--- 2. 单帧推理耗时（imgsz={IMAGE_SIZE}）---")
    for _ in range(3):  # warmup（CUDA 初始化）
        model.predict(source=image, conf=0.5, imgsz=IMAGE_SIZE, device=device, verbose=False)
    pred_times = []
    for _ in range(10):
        t0 = time.perf_counter()
        model.predict(source=image, conf=0.5, imgsz=IMAGE_SIZE, device=device, verbose=False)
        pred_times.append(time.perf_counter() - t0)
    pred_avg = sum(pred_times) / len(pred_times)
    pred_min = min(pred_times)
    print(f"推理耗时: 平均 {_fmt_ms(pred_avg)} · 最小 {_fmt_ms(pred_min)}")
    print(f"理论峰值: {1.0 / pred_avg:.0f} fps（锁内单帧）")

    # 3) 浏览器帧链路延迟模拟
    print("\n--- 3. 帧链路端到端延迟（编码→base64→解码→推理→序列化）---")
    link_times = {"encode_ms": [], "b64_ms": [], "decode_ms": [], "predict_ms": [], "serialize_ms": []}
    jpeg_sizes = []
    det_counts = []
    for _ in range(10):
        t = time.perf_counter()
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=75)
        link_times["encode_ms"].append((time.perf_counter() - t) * 1000)
        jpeg_bytes = buffer.getvalue()
        jpeg_sizes.append(len(jpeg_bytes))

        t = time.perf_counter()
        encoded = base64.b64encode(jpeg_bytes)
        link_times["b64_ms"].append((time.perf_counter() - t) * 1000)

        t = time.perf_counter()
        decoded = Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGB")
        link_times["decode_ms"].append((time.perf_counter() - t) * 1000)

        t = time.perf_counter()
        results = model.predict(source=decoded, conf=0.5, imgsz=IMAGE_SIZE, device=device, verbose=False)
        link_times["predict_ms"].append((time.perf_counter() - t) * 1000)
        detections = parse_detections(results[0], getattr(results[0], "names", None))
        det_counts.append(len(detections))

        t = time.perf_counter()
        json.dumps([d.to_dict() for d in detections], ensure_ascii=False)
        link_times["serialize_ms"].append((time.perf_counter() - t) * 1000)

    avg = {key: sum(values) / len(values) for key, values in link_times.items()}
    for key, value in avg.items():
        print(f"  {key:12s}: {value:.2f} ms")
    chain_ms = sum(avg.values())
    print(f"  单帧链路合计   : {chain_ms:.2f} ms（不含网络传输）")
    print(f"  检测目标数     : {sorted(set(det_counts))}（真实 val 图）")

    # 4) 15fps 带宽估算
    jpeg_avg = sum(jpeg_sizes) / len(jpeg_sizes)
    print("\n--- 4. 上行带宽估算 ---")
    for fps in (10, 15):
        mbps = jpeg_avg * fps / 1024 / 1024
        print(f"  {fps} fps × {jpeg_avg / 1024:.0f} KB/帧 ≈ {mbps:.2f} MB/s 上行")

    # 5) 多用户推理配额模型（串行 = 全局 _PREDICT_LOCK 语义）
    print("\n--- 5. 多用户推理配额（共享锁串行，GPU）---")
    for users in (1, 3, 5):
        frames = users * 15
        t0 = time.perf_counter()
        for _ in range(frames):
            model.predict(source=image, conf=0.5, imgsz=IMAGE_SIZE, device=device, verbose=False)
        total = time.perf_counter() - t0
        verdict = "可行" if total < 1.0 else "掉帧"
        print(f"  {users} 用户 × 15fps = {frames} 帧/s → 推理总耗时 {total:.3f}s"
              f"（GPU 占用 {total / 1.0 * 100:.0f}%）→ {verdict}")

    # 6) 真实 WS 回环端到端（可选）
    print("\n--- 6. 真实 WebSocket 回环往返延迟（可选）---")
    try:
        import asyncio
        import threading

        import uvicorn
        import websockets
        from fastapi import FastAPI, WebSocket

        loop_app = FastAPI()

        @loop_app.websocket("/ws")
        async def ws_endpoint(ws: WebSocket) -> None:
            await ws.accept()
            loop = asyncio.get_event_loop()
            while True:
                data = await ws.receive_bytes()
                decoded = Image.open(io.BytesIO(data)).convert("RGB")
                result = await loop.run_in_executor(
                    None,
                    lambda: model.predict(
                        source=decoded, conf=0.5, imgsz=IMAGE_SIZE, device=device, verbose=False
                    ),
                )
                detections = parse_detections(result[0], getattr(result[0], "names", None))
                payload = json.dumps(
                    {"detections": [d.to_dict() for d in detections], "count": len(detections)},
                    ensure_ascii=False,
                )
                await ws.send_text(payload)

        server_config = uvicorn.Config(loop_app, host="127.0.0.1", port=8765, log_level="error")
        server = uvicorn.Server(server_config)
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        time.sleep(2.0)

        async def ws_client() -> list[float]:
            async with websockets.connect("ws://127.0.0.1:8765/ws") as ws:
                latencies = []
                for _ in range(20):
                    buffer = io.BytesIO()
                    image.save(buffer, "JPEG", quality=75)
                    t0 = time.perf_counter()
                    await ws.send(buffer.getvalue())
                    await ws.recv()
                    latencies.append((time.perf_counter() - t0) * 1000)
                return latencies

        latencies = asyncio.run(ws_client())
        server.should_exit = True
        latencies.sort()
        avg_ms = sum(latencies) / len(latencies)
        print(f"  20 帧往返: 平均 {avg_ms:.2f} ms · 中位 {latencies[len(latencies)//2]:.2f} ms"
              f" · p95 {latencies[int(len(latencies) * 0.95)]:.2f} ms")
        print(f"  满足验收目标(p95<300ms): {'✅' if latencies[int(len(latencies)*0.95)] < 300 else '❌'}")
    except ImportError as exc:
        print(f"  跳过（缺少依赖: {exc.name if hasattr(exc, 'name') else exc}），"
              "真实 WS 回环在 RA-01 安装 fastapi/uvicorn/websockets 后补测")

    print("\n" + "=" * 72)
    print("M0 验证结束")
    print("=" * 72)


if __name__ == "__main__":
    main()
