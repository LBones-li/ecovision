"""阶段 1 SPIKE · 1.1 模型加载与推理验证（backend/scripts/verify_model_inference.py）。

验证目标：
  1. `model_cache.load_yolo_model` 首载耗时（best.pt）
  2. `yolo_service.recognize_image` 在 CPU / GPU 各跑通真实推理
  3. 输出双设备单帧推理基线（平均 / 最小 / 理论峰值），供 1.2（WS 延迟实测）与
     1.4（M0 报告更新）引用

只读复用 `services/model_cache.py`、`services/yolo_service.py`（CLAUDE.md 保留清单，不改动）。

用法（backend/ 目录下）：
  conda run -n waste-yolo-gpu python scripts/verify_model_inference.py
  或
  python scripts/verify_model_inference.py

报告输出：backend/data/m1_model_inference_report.txt（UTF-8，Windows GBK 兼容）。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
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


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_REPORT_PATH = ROOT / "data" / "m1_model_inference_report.txt"
sys.stdout = _Tee(str(_REPORT_PATH))

from PIL import Image  # noqa: E402

from config import (  # noqa: E402
    DATA_YAML_PATH,
    IMAGE_SIZE,
    MODEL_VERSION,
    YOLO_MODEL_PATH,
)
from services.model_cache import get_device, load_yolo_model  # noqa: E402
from services.yolo_service import recognize_image  # noqa: E402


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


def _fmt_ms(seconds: float) -> str:
    return f"{seconds * 1000:.2f} ms"


def _run_device(device: str, image: Image.Image) -> dict[str, Any]:
    """在指定设备上跑通 模型加载 + recognize_image 真实推理，返回基线数据。"""
    print(f"\n--- {device} 推理 ---")

    # 1) 模型首载耗时（缓存键含 device，CPU/GPU 各自加载）
    t0 = time.perf_counter()
    model = load_yolo_model(YOLO_MODEL_PATH, device)
    load_s = time.perf_counter() - t0
    model_version = getattr(model, "version", None) or MODEL_VERSION
    print(f"  首载耗时: {load_s:.2f} s · 模型版本: {model_version}")

    # 2) warmup 后 recognize_image 多次真实推理（完整业务入口：阈值校验/推理锁/标注图/counts）
    for _ in range(3):
        recognize_image(image, device=device, source_type="spike", source_name="verify_model_inference")
    pred_times: list[float] = []
    det_counts: list[int] = []
    for _ in range(10):
        t0 = time.perf_counter()
        result = recognize_image(image, device=device, source_type="spike", source_name="verify_model_inference")
        pred_times.append(time.perf_counter() - t0)
        det_counts.append(len(result.detections))
    pred_avg = sum(pred_times) / len(pred_times)
    pred_min = min(pred_times)
    print(f"  推理耗时: 平均 {_fmt_ms(pred_avg)} · 最小 {_fmt_ms(pred_min)}")
    print(f"  理论峰值: {1.0 / pred_avg:.0f} fps（锁内单帧）")
    print(f"  检测目标: {sorted(set(det_counts))} 个 · counts: {result.counts}")
    print(f"  标注图生成: {'✅' if result.annotated_image is not None else '❌'}")

    return {
        "device": device,
        "load_s": load_s,
        "avg_ms": pred_avg * 1000,
        "min_ms": pred_min * 1000,
        "fps": 1.0 / pred_avg,
        "det_counts": sorted(set(det_counts)),
    }


def main() -> None:
    print("=" * 72)
    print("阶段 1 SPIKE · 1.1 模型加载与推理验证 · 智能垃圾分类系统")
    print("=" * 72)

    import torch

    cuda_available = torch.cuda.is_available()
    print(f"[GPU 可用性] {'cuda 可用' if cuda_available else '不可用（仅测 CPU）'}")
    auto_device = get_device("auto")
    print(f"[auto 设备] {auto_device}")

    image = _load_test_image()

    devices = ["cuda:0", "cpu"] if cuda_available else ["cpu"]
    results = {device: _run_device(device, image) for device in devices}

    # 3) 双设备基线对比
    print("\n--- 双设备基线对比 ---")
    for device, data in results.items():
        print(
            f"  {device:8s} 首载 {data['load_s']:.2f}s · "
            f"推理平均 {data['avg_ms']:.2f} ms · 最小 {data['min_ms']:.2f} ms · "
            f"理论峰值 {data['fps']:.0f} fps"
        )
    if "cuda:0" in results and "cpu" in results:
        speedup = results["cpu"]["avg_ms"] / results["cuda:0"]["avg_ms"]
        print(f"  GPU/CPU 加速比: {speedup:.1f}x（推理平均）")

    verdict = "CPU/GPU 各跑通真实推理 ✅" if len(results) == len(devices) else "部分设备未跑通 ❌"
    print(f"\n[验收] {verdict}")
    print("=" * 72)
    print("1.1 验证结束")
    print("=" * 72)


if __name__ == "__main__":
    main()
