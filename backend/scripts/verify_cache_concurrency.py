"""模型缓存并发与权重失效验证脚本（B-07）。

在真实模型权重上验证三类行为：

1. **权重指纹失效**：原地替换权重后 `_weight_fingerprint`（mtime_ns, size）变化，
   使 `st.cache_resource` 缓存键失效（Streamlit runtime 下权重替换后重新加载；
   无 runtime 的脚本/后台场景每次加载即视为重载，指纹契约仍成立）。
2. **真实链路冒烟**：`recognize_image` 在指定设备完成一次推理并返回合法结果。
3. **共享实例并发串行化**：缓存模型实例由多会话/多线程共享，并发 predict 被
   `_PREDICT_LOCK` 串行化（与 `recognize_image` 的锁内代码一致），不出现并行撕裂。

用法：
    python scripts/verify_cache_concurrency.py [--device auto] [--threads 4]

退出码：全部验证通过返回 0，任一失败返回 1。
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from time import perf_counter

try:
    from PIL import Image
except ImportError:  # 无 Pillow 环境提前给出明确错误
    Image = None


def _load_sample_image() -> Image.Image:
    """优先取 val 集第一张真实图作为推理输入，不可用时退回合成图。"""
    if Image is None:
        raise RuntimeError("Pillow 未安装，无法构造推理输入")
    from config import DATA_YAML_PATH, IMAGE_FORMATS

    data_yaml = Path(DATA_YAML_PATH)
    if data_yaml.is_file():
        try:
            import yaml

            cfg = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
            val_dir = Path(str(cfg.get("val", "")))
            if not val_dir.is_absolute():
                val_dir = data_yaml.parent / val_dir
            images = sorted(
                p
                for p in val_dir.glob("*")
                if p.is_file() and p.suffix.lower().lstrip(".") in IMAGE_FORMATS
            )
            if images:
                return Image.open(images[0]).convert("RGB")
        except Exception as exc:  # noqa: BLE001
            print(f"    (数据集采样失败，退回合成图: {exc})")
    return Image.new("RGB", (640, 480), (60, 80, 120))


def verify_fingerprint() -> bool:
    """复制真实权重到临时目录，验证原地替换后指纹（缓存键）变化。"""
    from config import YOLO_MODEL_PATH
    from services.model_cache import _weight_fingerprint

    weight = Path(YOLO_MODEL_PATH)
    if not weight.is_file():
        print(f"    [FAIL] 权重缺失: {weight}，跳过指纹验证")
        return False

    with tempfile.TemporaryDirectory() as temporary_directory:
        copy = Path(temporary_directory) / "best.pt"
        shutil.copy2(weight, copy)
        before = _weight_fingerprint(copy)
        # 原地替换权重内容（改变 size），模拟发布新权重
        copy.write_bytes(b"placeholder-weight-for-cache-key-check")
        after = _weight_fingerprint(copy)

        print(f"    替换前指纹(mtime_ns, size): {before}")
        print(f"    替换后指纹(mtime_ns, size): {after}")
        if before == after:
            print("    [FAIL] 原地替换后指纹未变化，缓存不会失效")
            return False
        print("    [OK] 原地替换后指纹变化，缓存键随之失效")
        return True


def verify_smoke(device: str) -> bool:
    """真实链路冒烟：recognize_image 完整走一遍加载、锁内推理、结果转换。"""
    from services.yolo_service import recognize_image

    image = _load_sample_image()
    try:
        result = recognize_image(image, device=device)
    except Exception as exc:  # noqa: BLE001
        print(f"    [FAIL] 真实链路冒烟失败: {exc}")
        return False
    print(
        f"    [OK] 真实链路推理成功 device={result.device} "
        f"耗时={result.inference_time_ms:.1f}ms 检测数={len(result.detections)} "
        f"类别统计={dict(result.counts)}"
    )
    return True


def verify_concurrency(device: str, threads: int) -> bool:
    """共享模型实例并发 predict 串行化验证（与 recognize_image 锁内代码一致）。"""
    from config import CONF_THRESHOLD, IMAGE_SIZE, IOU_THRESHOLD, YOLO_MODEL_PATH
    from services.model_cache import load_yolo_model
    from services.yolo_service import _PREDICT_LOCK

    model = load_yolo_model(YOLO_MODEL_PATH, device)
    image = _load_sample_image()

    state: dict[str, object] = {"active": 0, "max_active": 0, "errors": [], "times": []}
    state_lock = threading.Lock()

    def worker() -> None:
        start = perf_counter()
        try:
            with _PREDICT_LOCK:
                with state_lock:
                    state["active"] = int(state["active"]) + 1  # type: ignore[assignment]
                    state["max_active"] = max(  # type: ignore[arg-type]
                        int(state["max_active"]), int(state["active"])  # type: ignore[arg-type]
                    )
                try:
                    model.predict(
                        source=image,
                        conf=CONF_THRESHOLD,
                        iou=IOU_THRESHOLD,
                        imgsz=IMAGE_SIZE,
                        device=device,
                        verbose=False,
                    )
                finally:
                    with state_lock:
                        state["active"] = int(state["active"]) - 1  # type: ignore[assignment]
            state["times"].append(perf_counter() - start)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001
            state["errors"].append(exc)  # type: ignore[arg-type]

    pool = [threading.Thread(target=worker) for _ in range(threads)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join()

    errors = state["errors"]
    if errors:
        print(f"    [FAIL] 并发推理异常: {errors}")
        return False

    times = state["times"]
    total_ms = sum(times) * 1000.0
    max_active = state["max_active"]
    print(f"    并发线程数={threads} max_active={max_active}")
    print(f"    各线程耗时(ms): {', '.join(f'{t * 1000:.1f}' for t in times)}")
    print(f"    串行总耗时={total_ms:.1f}ms（串行化时 ≈ 各单次耗时之和）")
    if max_active != 1:
        print(f"    [FAIL] max_active={max_active}，并发 predict 未被串行化，共享实例可能被并行撕裂")
        return False
    print("    [OK] 共享模型实例的并发 predict 被 _PREDICT_LOCK 串行化")
    return True


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    parser = argparse.ArgumentParser(description="模型缓存并发与权重失效验证")
    parser.add_argument("--device", default="auto", help="auto | cpu | cuda:0")
    parser.add_argument("--threads", type=int, default=4, help="并发线程数")
    args = parser.parse_args()

    from services.model_cache import get_device

    device = get_device(args.device)
    print(f"验证设备: {device}\n")

    print("[1/3] 权重指纹失效验证")
    ok = verify_fingerprint()

    print("[2/3] 真实链路冒烟")
    ok = verify_smoke(device) and ok

    print("[3/3] 共享实例并发串行化验证")
    ok = verify_concurrency(device, args.threads) and ok

    print(f"\n验证结果: {'全部通过 [OK]' if ok else '存在失败 [FAIL]'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
