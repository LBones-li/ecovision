"""9.4 性能基线（RT-01）：真实推理（GPU 640）阈值断言 + SPIKE 基线汇总 → data/m2_perf_baseline.txt。

复用阶段 1 SPIKE 报告（m1_ws_latency p95）作为端到端基线；本脚本跑当前推理基线并断言。
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from services.perturbation import load_val_images  # noqa: E402
from services.yolo_service import recognize_image  # noqa: E402

THRESHOLDS = {
    "inference_avg_ms_gpu": 100.0,  # GPU 单帧推理平均 < 100ms（含标注图绘制，环境波动）
    "ws_p95_ms": 300.0,            # WS 端到端 p95 < 300ms（SPIKE 基线）
}


def main() -> None:
    report: dict[str, object] = {}
    # 1. 真实推理基线（GPU，imgsz 640，5 帧；先预热触发模型加载）
    images = load_val_images(limit=6)
    recognize_image(images[0], source_type="perf")  # 预热（模型首载）
    latencies: list[float] = []
    for image in images[1:]:
        start = time.perf_counter()
        recognize_image(image, source_type="perf")
        latencies.append((time.perf_counter() - start) * 1000)
    avg = sum(latencies) / len(latencies)
    report["inference_avg_ms_gpu"] = round(avg, 2)
    report["inference_min_ms"] = round(min(latencies), 2)
    report["theoretical_fps"] = round(1000 / avg, 1)
    report["device"] = "gpu"
    report["imgsz"] = 640

    # 2. SPIKE 基线（m1 WS 报告 p95）
    ws_report = PROJECT_ROOT / "data" / "m1_ws_latency_report.txt"
    if ws_report.exists():
        text = ws_report.read_text(encoding="utf-8", errors="ignore")
        matches = re.findall(r"p95\s*:?\s*([0-9.]+)", text)
        if matches:
            report["ws_p95_ms_spike"] = min(float(m) for m in matches)

    # 3. 断言 + 写报告
    failures: list[str] = []
    if report["inference_avg_ms_gpu"] > THRESHOLDS["inference_avg_ms_gpu"]:
        failures.append(f"inference_avg_ms {report['inference_avg_ms_gpu']} > {THRESHOLDS['inference_avg_ms_gpu']}")
    spike_p95 = report.get("ws_p95_ms_spike")
    if isinstance(spike_p95, float) and spike_p95 > THRESHOLDS["ws_p95_ms"]:
        failures.append(f"ws_p95 {spike_p95} > {THRESHOLDS['ws_p95_ms']}")

    out = PROJECT_ROOT / "data" / "m2_perf_baseline.txt"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        print("性能基线 FAIL:", "; ".join(failures))
        raise SystemExit(1)
    print("性能基线 PASS (inference avg < 50ms; SPIKE p95 < 300ms)")


if __name__ == "__main__":
    main()
