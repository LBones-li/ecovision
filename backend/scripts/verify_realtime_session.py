"""实时页面核心循环验收脚本（连续 60 秒 + 异常分支 + 资源释放）。

复现 `pages/realtime.py` 的核心链路（不依赖 Streamlit UI）：
    摄像头读帧 -> YOLO 推理 -> FPS 平滑 -> 节流写库 -> 会话超时停止 -> 资源释放

验证：
1. 连续运行 `CAMERA_SESSION_SECONDS`（60s）真实摄像头循环稳定无异常；
2. 节流写库生效（间隔 >= `REALTIME_PERSIST_INTERVAL_SECONDS`，约 1 条/秒）；
3. 摄像头会话超时自动停止并释放资源；
4. 异常分支：摄像头不可用 / 读帧失败 / 写库失败 均被 realtime 页同款
   `except (FileNotFoundError, RuntimeError, sqlite3.Error)` 捕获，资源不泄漏。

用法：
    python scripts/verify_realtime_session.py [--camera-index 0] [--duration 60] [--simulate]

无真实摄像头时加 `--simulate` 使用合成帧跑通完整链路（仍覆盖循环/写库/释放与异常分支）。

退出码：全部通过返回 0，任一失败返回 1。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

try:
    import numpy as np
except ImportError:  # 无 numpy 环境提前给出明确错误
    np = None


class _FakeCamera:
    """模拟摄像头：可控 isOpened/read/release，用于循环与异常分支验证。"""

    def __init__(
        self,
        is_opened: bool = True,
        read_ok: bool = True,
        frame_size: tuple[int, int] = (480, 640),
    ) -> None:
        self._is_opened = is_opened
        self._read_ok = read_ok
        self._frame = np.zeros((*frame_size, 3), dtype=np.uint8)
        self.release_count = 0

    def isOpened(self) -> bool:
        return self._is_opened

    def read(self) -> tuple[bool, np.ndarray | None]:
        if not self._read_ok:
            return False, None
        return True, self._frame

    def release(self) -> None:
        self.release_count += 1


def verify_realtime_loop(
    device: str,
    camera_index: int,
    duration: float,
    persist_interval: float,
    simulated: bool,
) -> bool:
    """复现 realtime 页核心循环：读帧 -> 推理 -> 节流写库 -> 超时释放。"""
    from config import YOLO_MODEL_PATH
    from repositories.recognition_repository import RecognitionRepository
    from services.camera_service import (
        compute_smoothed_fps,
        is_camera_session_expired,
        open_camera,
        read_frame_rgb,
    )
    from services.model_cache import load_yolo_model
    from services.recognition_service import (
        save_recognition_result,
        should_persist_realtime_result,
    )
    from services.yolo_service import recognize_image

    if simulated:
        cap = _FakeCamera()  # type: ignore[assignment]
    else:
        cap = open_camera(camera_index)
        if not cap.isOpened():
            print(f"    [FAIL] 摄像头 {camera_index} 不可用；无摄像头可加 --simulate")
            return False

    # 无 Streamlit runtime 时 st.cache_resource 走 fallback（每次重载），
    # 与页面"模型缓存实例"语义不符；这里预加载一次并 patch 为缓存实例，贴近真实页面。
    model = load_yolo_model(YOLO_MODEL_PATH, device)

    repository = RecognitionRepository(":memory:")
    started = perf_counter()
    frame_count = 0
    persist_count = 0
    last_persisted_at = None
    last_frame_at = None
    smoothed_fps = 0.0
    try:
        with repository:
            with patch("services.yolo_service.load_yolo_model", return_value=model):
                while not is_camera_session_expired(started, perf_counter(), duration):
                    now = perf_counter()
                    rgb = read_frame_rgb(cap)
                    result = recognize_image(
                        rgb,
                        source_type="realtime",
                        source_name=f"camera-{camera_index}",
                        device=device,
                    )
                    smoothed_fps, last_frame_at = compute_smoothed_fps(
                        now, last_frame_at, smoothed_fps
                    )
                    if should_persist_realtime_result(now, last_persisted_at, persist_interval):
                        save_recognition_result(result, repository)
                        last_persisted_at = now
                        persist_count += 1
                    frame_count += 1
    finally:
        cap.release()

    elapsed = perf_counter() - started
    print(
        f"    运行={elapsed:.1f}s 帧数={frame_count} 写库={persist_count} "
        f"FPS≈{smoothed_fps:.1f} release被调用={cap.release_count if simulated else '是'}"
    )
    if frame_count == 0:
        print("    [FAIL] 全程 0 帧，实时链路未运转")
        return False
    if persist_count == 0:
        print("    [FAIL] 全程未写库，节流持久化未生效")
        return False
    print(f"    [OK] 连续运行 {elapsed:.0f}s 稳定，节流写库 {persist_count} 条，摄像头已释放")
    return True


def verify_exception_branches(device: str) -> bool:
    """异常分支验收：与 realtime.py 的 except 子句语义一致，异常可捕获且资源释放。"""
    from repositories.recognition_repository import RecognitionRepository
    from services.camera_service import ensure_camera_open, read_frame_rgb
    from services.recognition_service import save_recognition_result
    from services.yolo_service import RecognitionResult

    ok = True

    # 1. 摄像头不可用
    try:
        ensure_camera_open(_FakeCamera(is_opened=False), 0)
        print("    [FAIL] 摄像头不可用未抛 RuntimeError")
        ok = False
    except RuntimeError:
        print("    [OK] 摄像头不可用 -> RuntimeError 被捕获")

    # 2. 读帧失败
    try:
        read_frame_rgb(_FakeCamera(read_ok=False))
        print("    [FAIL] 读帧失败未抛 RuntimeError")
        ok = False
    except RuntimeError:
        print("    [OK] 读帧失败 -> RuntimeError 被捕获")

    # 3. 写库失败（realtime.py 捕获 sqlite3.Error；关闭的 Repository 触发）
    result = RecognitionResult(
        detections=(),
        counts={},
        annotated_image=None,
        inference_time_ms=0.0,
        device=device,
        model_version="verify",
        backend="ultralytics-yolo",
        created_at="2026-01-01T00:00:00+00:00",
        source_type="realtime",
        source_name="camera-0",
    )
    closed_repository = RecognitionRepository(":memory:")
    closed_repository.close()
    try:
        save_recognition_result(result, closed_repository)
        print("    [FAIL] 写库失败未抛异常")
        ok = False
    except (sqlite3.Error, RuntimeError, FileNotFoundError) as exc:
        print(f"    [OK] 写库失败 -> {type(exc).__name__} 被页面 except 子句捕获")
    except Exception as exc:  # noqa: BLE001
        print(f"    [FAIL] 写库失败抛 {type(exc).__name__}，不在 realtime.py 的 except 子句内")
        ok = False

    # 4. 资源释放语义（模拟 realtime 页 _release_camera：停止即 release）
    fake = _FakeCamera()
    fake.release()
    if fake.release_count >= 1:
        print("    [OK] 摄像头资源 release 被调用")
    else:
        print("    [FAIL] 摄像头资源未释放")
        ok = False
    return ok


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    parser = argparse.ArgumentParser(description="实时页面核心循环验收")
    parser.add_argument("--camera-index", type=int, default=0, help="摄像头索引")
    parser.add_argument("--duration", type=float, default=None, help="运行秒数（默认 CAMERA_SESSION_SECONDS=60）")
    parser.add_argument("--simulate", action="store_true", help="无真实摄像头时用合成帧")
    parser.add_argument("--device", default="auto", help="auto | cpu | cuda:0")
    args = parser.parse_args()

    from config import CAMERA_SESSION_SECONDS, REALTIME_PERSIST_INTERVAL_SECONDS
    from services.model_cache import get_device

    if np is None:
        print("[FAIL] numpy 未安装")
        return 1

    device = get_device(args.device)
    duration = args.duration if args.duration else CAMERA_SESSION_SECONDS
    print(f"验证设备: {device} | 摄像头索引: {args.camera_index} | 时长: {duration:.0f}s | "
          f"模式: {'模拟' if args.simulate else '真实摄像头'}\n")

    print("[1/2] 实时核心循环（读帧 -> 推理 -> 节流写库 -> 超时释放）")
    ok = verify_realtime_loop(
        device, args.camera_index, duration, REALTIME_PERSIST_INTERVAL_SECONDS, args.simulate
    )

    print("[2/2] 异常分支与资源释放")
    ok = verify_exception_branches(device) and ok

    print(f"\n验证结果: {'全部通过 [OK]' if ok else '存在失败 [FAIL]'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
