"""YOLO training service: configuration, background execution and progress reading.

训练在后台线程执行，避免阻塞 Streamlit 页面；页面通过轮询
``runs/detect/train*/results.csv`` 展示真实训练进度。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from config import DATA_YAML_PATH, PROJECT_ROOT
except ModuleNotFoundError:
    from ..config import DATA_YAML_PATH, PROJECT_ROOT

VALID_BASE_MODELS = ("yolov8n.pt", "yolov8s.pt", "yolov8m.pt")


@dataclass(frozen=True)
class TrainingConfig:
    base_model: str = "yolov8n.pt"
    epochs: int = 30
    imgsz: int = 640
    batch: int = 16

    def validate(self) -> None:
        if self.base_model not in VALID_BASE_MODELS:
            raise ValueError(
                f"base_model must be one of {VALID_BASE_MODELS}, got {self.base_model!r}"
            )
        if self.epochs <= 0:
            raise ValueError("epochs must be positive")
        if self.imgsz <= 0:
            raise ValueError("imgsz must be positive")
        if self.batch <= 0:
            raise ValueError("batch must be positive")


_training_state: dict[str, Any] = {"running": False, "error": None, "config": None}
_state_lock = threading.Lock()


def start_training(config: TrainingConfig) -> None:
    """Validate config and launch training in a background thread."""
    config.validate()
    with _state_lock:
        if _training_state["running"]:
            raise RuntimeError("训练已在运行中")
        _training_state.update({"running": True, "error": None, "config": config})
    thread = threading.Thread(target=_run_training, args=(config,), daemon=True)
    thread.start()


def active_training_config() -> TrainingConfig | None:
    """Return the config of the most recently started training, if any."""
    return _training_state.get("config")


def _run_training(config: TrainingConfig) -> None:
    from services.model_cache import get_device
    from ultralytics import YOLO

    try:
        device = get_device("auto")
        model = YOLO(config.base_model)
        model.train(
            data=str(DATA_YAML_PATH),
            epochs=config.epochs,
            imgsz=config.imgsz,
            batch=config.batch,
            device=device,
            workers=0,  # Windows 下避免多进程 DataLoader 的 spawn 权限问题
            verbose=False,
        )
        with _state_lock:
            _training_state.update({"running": False, "error": None})
    except Exception as exc:  # noqa: BLE001
        with _state_lock:
            _training_state.update({"running": False, "error": str(exc)})


def training_is_running() -> bool:
    return bool(_training_state["running"])


def training_error() -> str | None:
    return _training_state.get("error")


def latest_train_dir() -> Path | None:
    base = PROJECT_ROOT / "runs" / "detect"
    if not base.is_dir():
        return None
    candidates = sorted(
        base.glob("train*/"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def read_training_progress() -> dict[str, Any] | None:
    """Parse the latest train run's results.csv into a progress snapshot."""
    train_dir = latest_train_dir()
    if train_dir is None:
        return None
    results_csv = train_dir / "results.csv"
    if not results_csv.is_file():
        return None
    rows = _parse_results_csv(results_csv)
    if not rows:
        return {"epoch_count": 0, "rows": [], "columns": []}
    return {
        "epoch_count": len(rows),
        "rows": rows,
        "columns": list(rows[0].keys()),
    }


def _parse_results_csv(path: Path) -> list[dict[str, float]]:
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        return []
    header = [cell.strip() for cell in lines[0].split(",")]
    rows: list[dict[str, float]] = []
    for line in lines[1:]:
        cells = line.split(",")
        if len(cells) < len(header):
            continue
        row: dict[str, float] = {}
        for name, cell in zip(header, cells):
            try:
                row[name] = float(cell.strip())
            except ValueError:
                row[name] = 0.0
        rows.append(row)
    return rows
