"""图像扰动管线与鲁棒性测试（B-13）。

扰动场景：光照、模糊、噪声、遮挡、多扰动组合。对真实图片应用扰动后
做 YOLO 推理，统计与原图基准类别一致的比率作为鲁棒性准确率。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

try:
    from config import DATA_YAML_PATH
except ModuleNotFoundError:
    from ..config import DATA_YAML_PATH

SCENES = ("light", "blur", "noise", "occlusion", "multi")

RecognizeFn = Callable[[Image.Image], Sequence[str]]


@dataclass(frozen=True)
class SceneResult:
    scene: str
    passed: int
    total: int

    @property
    def accuracy(self) -> float:
        return self.passed / self.total if self.total else 0.0


def _as_pil(image: Image.Image | np.ndarray) -> Image.Image:
    if isinstance(image, Image.Image):
        return image.convert("RGB")
    return Image.fromarray(np.asarray(image)[:, :, :3])


def apply_brightness(image: Image.Image | np.ndarray, factor: float) -> Image.Image:
    """光照扰动：factor>1 变亮，0<factor<1 变暗。"""
    if factor <= 0:
        raise ValueError("brightness factor must be positive")
    return ImageEnhance.Brightness(_as_pil(image)).enhance(factor)


def apply_blur(image: Image.Image | np.ndarray, radius: float) -> Image.Image:
    """模糊扰动：高斯模糊。"""
    if radius < 0:
        raise ValueError("blur radius must be non-negative")
    return _as_pil(image).filter(ImageFilter.GaussianBlur(radius=radius))


def apply_noise(
    image: Image.Image | np.ndarray, std: float, rng: np.random.Generator | None = None
) -> Image.Image:
    """高斯噪声扰动。std 为像素标准差。"""
    if std < 0:
        raise ValueError("noise std must be non-negative")
    generator = rng if rng is not None else np.random.default_rng()
    array = np.asarray(_as_pil(image)).astype(np.float64)
    noise = generator.normal(0.0, std, array.shape)
    array = np.clip(array + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(array)


def apply_occlusion(
    image: Image.Image | np.ndarray, ratio: float, rng: np.random.Generator | None = None
) -> Image.Image:
    """遮挡扰动：随机黑色矩形块覆盖。ratio 为单边遮挡比例（0~1）。"""
    if not 0.0 < ratio <= 1.0:
        raise ValueError("occlusion ratio must be in (0, 1]")
    generator = rng if rng is not None else np.random.default_rng()
    img = _as_pil(image)
    width, height = img.size
    block_w = max(1, int(width * ratio))
    block_h = max(1, int(height * ratio))
    x = generator.integers(0, max(1, width - block_w + 1))
    y = generator.integers(0, max(1, height - block_h + 1))
    draw = ImageDraw.Draw(img)
    draw.rectangle([x, y, x + block_w, y + block_h], fill=(0, 0, 0))
    return img


def apply_scene(
    image: Image.Image | np.ndarray,
    scene: str,
    rng: np.random.Generator | None = None,
) -> Image.Image:
    """按场景名应用扰动。"""
    if scene == "light":
        return apply_brightness(image, factor=1.5)
    if scene == "blur":
        return apply_blur(image, radius=3.0)
    if scene == "noise":
        return apply_noise(image, std=25.0, rng=rng)
    if scene == "occlusion":
        return apply_occlusion(image, ratio=0.25, rng=rng)
    if scene == "multi":
        blurred = apply_blur(image, radius=2.0)
        brightened = apply_brightness(blurred, factor=1.3)
        return apply_noise(brightened, std=15.0, rng=rng)
    raise ValueError(f"unknown scene {scene!r}, expected one of {SCENES}")


def load_val_images(limit: int = 10, seed: int | None = None) -> list[Image.Image]:
    """从数据集 val 集加载限量的真实图片（seed 保证可复现抽样）。"""
    if limit <= 0:
        raise ValueError("limit must be positive")
    import yaml

    data = yaml.safe_load(DATA_YAML_PATH.read_text(encoding="utf-8"))
    val_rel = data.get("val", "images/val")
    val_dir = Path(DATA_YAML_PATH).parent / str(val_rel)
    files = sorted(val_dir.glob("*.jpg"))
    if not files:
        raise FileNotFoundError(f"未在 {val_dir} 找到 val 图片")
    generator = np.random.default_rng(seed)
    if len(files) > limit:
        chosen = generator.choice(files, size=limit, replace=False)
    else:
        chosen = files
    return [Image.open(Path(path)).convert("RGB") for path in chosen]


def run_robustness_test(
    images: Iterable[Image.Image],
    recognize_fn: RecognizeFn,
    scenes: Sequence[str] = SCENES,
    seed: int | None = None,
) -> list[SceneResult]:
    """对每张图以原图类别为基准，统计各扰动场景下的保持一致比率。

    仅统计原图能检测到对象的图片（无基准的图不参与）。
    """
    generator = np.random.default_rng(seed)
    unknown = [s for s in scenes if s not in SCENES]
    if unknown:
        raise ValueError(f"unknown scenes {unknown}, expected subset of {SCENES}")

    counters: dict[str, list[int]] = {scene: [0, 0] for scene in scenes}
    for image in images:
        base = set(recognize_fn(image))
        if not base:
            continue
        for scene in scenes:
            perturbed = apply_scene(image, scene, rng=generator)
            detected = set(recognize_fn(perturbed))
            if detected and (detected & base):
                counters[scene][0] += 1
            counters[scene][1] += 1

    return [
        SceneResult(scene=scene, passed=counters[scene][0], total=counters[scene][1])
        for scene in scenes
    ]
