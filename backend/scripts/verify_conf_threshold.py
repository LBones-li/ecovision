"""实测不同置信度阈值下的整体 P/R/F1，定位"乱框（背景误检）"与"召回损失"的最佳平衡点。

背景：混淆矩阵诊断显示模型最大痛点是背景误检——val 上 3.2 万个预测框中仅 ~11% 正确，
背景误检高达 2.8 万（尤其"其他垃圾"）。调高 conf 阈值可直接砍掉低置信度误检，但会损失召回。
本脚本用一次 val 的逐 conf 曲线（metrics.box.curves_results）扫出全部阈值效果，并给推荐值。

只读复用 services/model_cache.py、services/yolo_service.py、config.py（CLAUDE.md 保留清单，不改动）。

用法（backend/ 目录下）：
  "D:/Anaconda/envs/waste-yolo-gpu/python.exe" scripts/verify_conf_threshold.py

报告输出：backend/data/m3_conf_threshold_report.txt（UTF-8，Windows GBK 兼容）。
"""

from __future__ import annotations

import sys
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
_REPORT_PATH = ROOT / "data" / "m3_conf_threshold_report.txt"
sys.stdout = _Tee(str(_REPORT_PATH))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from config import DATA_YAML_PATH, IMAGE_SIZE, MODEL_VERSION, YOLO_MODEL_PATH  # noqa: E402
from services.model_cache import get_device, load_yolo_model  # noqa: E402
from services.yolo_service import recognize_image  # noqa: E402
from ultralytics import YOLO  # noqa: E402

CANDIDATE_CONFS = (0.4, 0.5, 0.6, 0.7, 0.8)


def _format_table_row(conf: float, precision: float, recall: float, f1: float) -> str:
    return f"  {conf:<6.2f}  {precision:>7.3f}  {recall:>7.3f}  {f1:>7.3f}"


def _find_value_at_conf(conf_axis: np.ndarray, values: np.ndarray, target: float) -> float:
    index = int(np.argmin(np.abs(conf_axis - target)))
    return float(values[index])


def _scan_thresholds(metrics_box: object) -> None:
    """从 val 结果逐 conf 曲线输出整体 P/R/F1 对比表，并给出 F1 最优阈值。"""
    box = metrics_box
    conf_axis = np.asarray(getattr(box, "px", []))
    # p/r/f1_curve 均为 (nc, npts) 逐 conf 曲线，取四类宏平均得整体曲线
    f1_curve = np.asarray(getattr(box, "f1_curve", [])).mean(axis=0)
    p_curve = np.asarray(getattr(box, "p_curve", [])).mean(axis=0)
    r_curve = np.asarray(getattr(box, "r_curve", [])).mean(axis=0)
    if conf_axis.size == 0 or f1_curve.size == 0:
        print("[警告] val 结果缺少逐 conf 曲线数据（px/f1_curve），无法扫描阈值。")
        return

    print("\n=== 整体（四类宏平均）不同置信度阈值下的 P/R/F1 ===")
    print(_format_table_row.__doc__ if False else "  conf    Precision   Recall      F1")
    for target in CANDIDATE_CONFS:
        precision = _find_value_at_conf(conf_axis, p_curve, target)
        recall = _find_value_at_conf(conf_axis, r_curve, target)
        f1 = _find_value_at_conf(conf_axis, f1_curve, target)
        print(_format_table_row(target, precision, recall, f1))

    best_index = int(np.argmax(f1_curve))
    best_conf = float(conf_axis[best_index])
    print(
        f"\n[整体 F1 最优] conf={best_conf:.3f} → F1={float(f1_curve[best_index]):.3f} "
        f"(P={float(p_curve[best_index]):.3f}, R={float(r_curve[best_index]):.3f})"
    )

    # 现状 0.5 与最优点的差距
    base = _find_value_at_conf(conf_axis, f1_curve, 0.5)
    print(f"[对比] conf=0.5 时整体 F1={base:.3f}；推荐调至 {best_conf:.3f}（+{best_conf - 0.5:.2f}）")
    return best_conf


def _compare_on_real_images() -> None:
    """用 2~3 张真实 val 图对比 0.5/0.6/0.7 三档的检出框数与标注图，直观展示乱框变化。"""
    val_dir = DATA_YAML_PATH.parent / "images" / "val"
    if not val_dir.is_dir():
        print("[跳过] 未找到 val 图片目录，跳过真实图对比。")
        return

    out_dir = ROOT / "data"
    samples = sorted(path for path in val_dir.glob("*.jpg"))[:3]
    print("\n=== 真实 val 图：三档阈值检出框数对比（直观乱框变化）===")
    print(f"  抽样 {len(samples)} 张（依次显示 0.5 / 0.6 / 0.7 的检出框数与类别）")

    for index, path in enumerate(samples):
        image = Image.open(path).convert("RGB")
        print(f"\n  [图{index + 1}] {path.name}")
        for conf in (0.5, 0.6, 0.7):
            result = recognize_image(
                image,
                conf_threshold=conf,
                device=get_device("auto"),
                source_type="spike",
                source_name="verify_conf_threshold",
            )
            print(
                f"    conf={conf:.1f}: 检出 {len(result.detections)} 框 · "
                f"counts={result.counts if result.counts else '{ }'}"
            )
            annotated = result.annotated_image
            if annotated is not None:
                target = out_dir / f"m3_annot_img{index + 1}_conf{conf:.1f}.jpg"
                annotated.save(target, "JPEG", quality=90)
        print(f"    标注图已保存: {out_dir / f'm3_annot_img{index + 1}_conf*.jpg'}")


def main() -> None:
    print("=" * 72)
    print("置信度阈值实测 · 智能垃圾分类系统 · " + MODEL_VERSION)
    print("=" * 72)

    device = get_device("auto")
    print(f"[设备] {device} · 模型: {YOLO_MODEL_PATH}")

    # 1) 一次 val 拿全部逐 conf 曲线
    print("\n[1/2] 运行 val（3157 张，约 20s）以提取逐置信度 P/R/F1 曲线...")
    model = YOLO(str(YOLO_MODEL_PATH))
    metrics = model.val(
        data=str(DATA_YAML_PATH),
        device=device,
        imgsz=IMAGE_SIZE,
        batch=16,
        workers=0,
        verbose=False,
    )
    best_conf = _scan_thresholds(metrics.box)
    print(f"\n[推荐阈值] {best_conf:.3f}（以整体 F1 最优点为准）")

    # 2) 真实图直观对比
    print("\n[2/2] 真实 val 图三档阈值对比...")
    _compare_on_real_images()

    print("\n" + "=" * 72)
    print("实测结束")
    print("=" * 72)


if __name__ == "__main__":
    main()
