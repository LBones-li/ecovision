"""Perturbation pipeline tests for robustness testing (T-06)."""

import path_setup
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from services.perturbation import (
    apply_blur,
    apply_brightness,
    apply_noise,
    apply_occlusion,
    apply_scene,
    load_val_images,
    run_robustness_test,
)


def _solid_image(size: tuple[int, int] = (64, 64), color: tuple[int, int, int] = (128, 128, 128)) -> Image.Image:
    return Image.fromarray(np.full((*size, 3), color, dtype=np.uint8))


def _random_image(seed: int = 0) -> Image.Image:
    array = np.random.default_rng(seed).integers(0, 255, (64, 64, 3), dtype=np.uint8)
    return Image.fromarray(array)


class PerturbationFunctionTests(unittest.TestCase):
    def test_brightness_changes_pixels(self) -> None:
        image = _solid_image()
        brightened = apply_brightness(image, factor=2.0)
        self.assertGreater(brightened.getpixel((10, 10))[0], image.getpixel((10, 10))[0])

    def test_blur_changes_pixels(self) -> None:
        image = _random_image()
        blurred = apply_blur(image, radius=3.0)
        self.assertNotEqual(np.asarray(blurred).tolist(), np.asarray(image).tolist())

    def test_noise_changes_pixels(self) -> None:
        image = _solid_image()
        noisy = apply_noise(image, std=30.0, rng=np.random.default_rng(1))
        self.assertNotEqual(np.asarray(noisy).tolist(), np.asarray(image).tolist())

    def test_occlusion_draws_dark_block(self) -> None:
        image = _solid_image(color=(255, 255, 255))
        occluded = apply_occlusion(image, ratio=0.5, rng=np.random.default_rng(2))
        self.assertTrue((np.asarray(occluded) < 100).any())

    def test_seed_reproducibility(self) -> None:
        image = _solid_image()
        first = np.asarray(apply_noise(image, std=20.0, rng=np.random.default_rng(42)))
        second = np.asarray(apply_noise(image, std=20.0, rng=np.random.default_rng(42)))
        self.assertEqual(first.tolist(), second.tolist())

    def test_unknown_scene_rejected(self) -> None:
        with self.assertRaises(ValueError):
            apply_scene(_solid_image(), "unknown")

    def test_invalid_params_rejected(self) -> None:
        image = _solid_image()
        with self.assertRaises(ValueError):
            apply_brightness(image, factor=0)
        with self.assertRaises(ValueError):
            apply_blur(image, radius=-1)
        with self.assertRaises(ValueError):
            apply_noise(image, std=-1)
        with self.assertRaises(ValueError):
            apply_occlusion(image, ratio=0)


class RobustnessRunTests(unittest.TestCase):
    def test_consistent_detections_count_as_passed(self) -> None:
        def recognize_fn(_image):
            return ["a"]

        images = [_solid_image() for _ in range(4)]
        results = run_robustness_test(images, recognize_fn, scenes=["light"], seed=0)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].scene, "light")
        self.assertEqual(results[0].passed, 4)
        self.assertEqual(results[0].total, 4)
        self.assertEqual(results[0].accuracy, 1.0)

    def test_base_without_detection_is_skipped(self) -> None:
        def recognize_fn(_image):
            return []

        images = [_solid_image() for _ in range(3)]
        results = run_robustness_test(images, recognize_fn, scenes=["blur"], seed=1)
        self.assertEqual(results[0].total, 0)
        self.assertEqual(results[0].accuracy, 0.0)

    def test_different_class_after_perturbation_not_counted(self) -> None:
        calls = {"count": 0}

        def recognize_fn(_image):
            calls["count"] += 1
            # 每张图：第 1 次调用（原图）返回 ["a"]，之后（扰动图）返回 ["b"]
            return ["a"] if calls["count"] % 2 == 1 else ["b"]

        images = [_solid_image() for _ in range(3)]
        results = run_robustness_test(images, recognize_fn, scenes=["light"], seed=0)
        self.assertEqual(results[0].passed, 0)
        self.assertEqual(results[0].total, 3)
        self.assertEqual(results[0].accuracy, 0.0)

    def test_unknown_scene_in_run_rejected(self) -> None:
        images = [_solid_image()]
        with self.assertRaises(ValueError):
            run_robustness_test(images, lambda _i: ["a"], scenes=["light", "unknown"])

    @unittest.mock.patch("services.perturbation.DATA_YAML_PATH", Path("/nonexistent/data.yaml"))
    def test_load_val_images_missing_yaml_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_val_images(limit=3)


if __name__ == "__main__":
    unittest.main()
