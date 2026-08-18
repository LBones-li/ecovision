"""材质分类服务测试（识别增强，开发任务顺序列表阶段 10.8）。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from services.material_service import (
    RECYCLABLE_CLASS,
    MaterialResult,
    classify_material,
    material_model_available,
    merge_carried_materials,
    update_material_cache,
)


def _crop() -> Image.Image:
    return Image.new("RGB", (64, 64), color="gray")


class ClassifyMaterialTests(unittest.TestCase):
    def test_model_unavailable_returns_none(self):
        """模型文件缺失 / MATERIAL_ENABLED 关闭 → None（无模型降级路径）。"""
        with mock.patch("services.material_service.material_model_available", return_value=False):
            self.assertIsNone(classify_material(_crop()))

    def test_model_path_missing_gate(self):
        """material_model_available 依赖文件存在性判断。"""
        fake_path = mock.Mock(is_file=lambda: False)
        with mock.patch("services.material_service.MATERIAL_MODEL_PATH", new=fake_path):
            self.assertFalse(material_model_available())
            self.assertIsNone(classify_material(_crop()))

    def test_predict_exception_returns_none(self):
        """推理抛异常 → 降级 None，不传播。"""
        model = mock.Mock()
        model.predict.side_effect = RuntimeError("boom")
        with mock.patch("services.material_service.material_model_available", return_value=True), \
             mock.patch("services.material_service.load_yolo_model", return_value=model), \
             mock.patch("services.material_service.get_device", return_value="cpu"):
            self.assertIsNone(classify_material(_crop()))

    def test_probs_top1_parsed(self):
        """cls 结果经 probs.top1/top1conf/names 解析为 MaterialResult。"""
        fake_result = SimpleNamespace(
            probs=SimpleNamespace(top1=2, top1conf=0.91),
            names={2: "plastic"},
        )
        model = mock.Mock()
        model.predict.return_value = [fake_result]
        with mock.patch("services.material_service.material_model_available", return_value=True), \
             mock.patch("services.material_service.load_yolo_model", return_value=model), \
             mock.patch("services.material_service.get_device", return_value="cpu"):
            result = classify_material(_crop())
        self.assertIsInstance(result, MaterialResult)
        self.assertEqual(result.material, "plastic")
        self.assertAlmostEqual(result.confidence, 0.91)

    def test_name_not_in_enum_returns_none(self):
        """模型输出不在 8 材质枚举 → 拒绝。"""
        fake_result = SimpleNamespace(
            probs=SimpleNamespace(top1=0, top1conf=0.9),
            names={0: "unknown_stuff"},
        )
        model = mock.Mock()
        model.predict.return_value = [fake_result]
        with mock.patch("services.material_service.material_model_available", return_value=True), \
             mock.patch("services.material_service.load_yolo_model", return_value=model), \
             mock.patch("services.material_service.get_device", return_value="cpu"):
            self.assertIsNone(classify_material(_crop()))

    def test_probs_missing_returns_none(self):
        """cls 结果无 probs（如误用检测模型）→ None。"""
        fake_result = SimpleNamespace(probs=None, names={})
        model = mock.Mock()
        model.predict.return_value = [fake_result]
        with mock.patch("services.material_service.material_model_available", return_value=True), \
             mock.patch("services.material_service.load_yolo_model", return_value=model), \
             mock.patch("services.material_service.get_device", return_value="cpu"):
            self.assertIsNone(classify_material(_crop()))

    def test_weak_material_returns_none(self):
        """弱类（wood/textile/other）推理侧排除 → None（2026-08-17 决策：先不识别）。"""
        for weak in ("wood", "textile", "other"):
            fake_result = SimpleNamespace(
                probs=SimpleNamespace(top1=0, top1conf=0.9),
                names={0: weak},
            )
            model = mock.Mock()
            model.predict.return_value = [fake_result]
            with mock.patch("services.material_service.material_model_available", return_value=True), \
                 mock.patch("services.material_service.load_yolo_model", return_value=model), \
                 mock.patch("services.material_service.get_device", return_value="cpu"):
                self.assertIsNone(classify_material(_crop()))


def _detection(box: tuple[float, float, float, float], material=None, confidence=0.9, cls=RECYCLABLE_CLASS):
    return SimpleNamespace(
        class_name=cls,
        material=material,
        box=box,
        material_confidence=confidence,
    )


class CacheMergeTests(unittest.TestCase):
    def test_update_cache_collects_only_recyclable_with_material(self):
        cache: list = []
        update_material_cache(cache, [
            _detection((10, 20, 110, 120), material="metal"),
            _detection((200, 200, 300, 300), material=None),
            _detection((400, 400, 500, 500), material="plastic", cls="kitchen waste"),
        ])
        self.assertEqual(len(cache), 1)
        center, material, confidence = cache[0]
        self.assertEqual(material, "metal")
        self.assertEqual(center, (60.0, 70.0))

    def test_merge_within_radius(self):
        cache: list = []
        update_material_cache(cache, [_detection((100, 100, 200, 200), material="glass")])
        items = merge_carried_materials(
            [{"class_name": RECYCLABLE_CLASS, "box": [105, 105, 205, 205], "material": None}],
            cache, radius=128,
        )
        self.assertEqual(items[0]["material"], "glass")

    def test_merge_beyond_radius_untouched(self):
        cache: list = []
        update_material_cache(cache, [_detection((10, 10, 50, 50), material="paper")])
        items = merge_carried_materials(
            [{"class_name": RECYCLABLE_CLASS, "box": [500, 500, 600, 600], "material": None}],
            cache, radius=128,
        )
        self.assertIsNone(items[0]["material"])

    def test_merge_skips_non_recyclable(self):
        cache: list = []
        update_material_cache(cache, [_detection((0, 0, 50, 50), material="metal")])
        items = merge_carried_materials(
            [{"class_name": "kitchen waste", "box": [0, 0, 50, 50], "material": None}],
            cache, radius=128,
        )
        self.assertIsNone(items[0].get("material"))

    def test_merge_empty_cache_returns_unchanged(self):
        items = [{"class_name": RECYCLABLE_CLASS, "box": [0, 0, 10, 10], "material": None}]
        self.assertIs(merge_carried_materials(items, []), items)

    def test_merge_keeps_existing_material(self):
        cache: list = []
        update_material_cache(cache, [_detection((0, 0, 50, 50), material="metal")])
        items = merge_carried_materials(
            [{"class_name": RECYCLABLE_CLASS, "box": [5, 5, 55, 55], "material": "glass"}],
            cache, radius=128,
        )
        self.assertEqual(items[0]["material"], "glass")


if __name__ == "__main__":
    unittest.main()
