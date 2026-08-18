import path_setup
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image

from config import MODEL_VERSION
from services.model_cache import _weight_fingerprint, get_device, load_yolo_model
from services.yolo_service import (
    _PREDICT_LOCK,
    _class_name,
    _to_pil_rgb,
    parse_detections,
    recognize_image,
)


class YoloInputConversionTests(unittest.TestCase):
    def test_uint8_rgb_is_preserved(self) -> None:
        source = np.array([[[1, 2, 3], [10, 20, 30]]], dtype=np.uint8)

        converted = _to_pil_rgb(source)

        self.assertEqual(converted.mode, "RGB")
        np.testing.assert_array_equal(np.asarray(converted), source)

    def test_grayscale_and_rgba_inputs_become_rgb(self) -> None:
        grayscale = np.array([[0, 128], [200, 255]], dtype=np.uint8)
        rgba = np.array(
            [[[1, 2, 3, 4], [10, 20, 30, 40]]],
            dtype=np.uint8,
        )

        gray_result = _to_pil_rgb(grayscale)
        rgba_result = _to_pil_rgb(rgba)

        self.assertEqual(gray_result.mode, "RGB")
        self.assertEqual(rgba_result.mode, "RGB")
        np.testing.assert_array_equal(
            np.asarray(gray_result),
            np.stack([grayscale, grayscale, grayscale], axis=-1),
        )
        np.testing.assert_array_equal(np.asarray(rgba_result), rgba[:, :, :3])

    def test_float_values_in_unit_range_are_scaled_to_uint8(self) -> None:
        source = np.array([[[0.0, 0.5, 1.0]]], dtype=np.float32)

        converted = _to_pil_rgb(source)

        np.testing.assert_array_equal(
            np.asarray(converted),
            np.array([[[0, 127, 255]]], dtype=np.uint8),
        )

    def test_uint16_values_are_scaled_to_uint8(self) -> None:
        source = np.array([[0, 32768, 65535]], dtype=np.uint16)

        converted = _to_pil_rgb(source)

        np.testing.assert_array_equal(
            np.asarray(converted),
            np.array([[[0, 0, 0], [128, 128, 128], [255, 255, 255]]], dtype=np.uint8),
        )

    def test_float_values_in_byte_range_are_clipped(self) -> None:
        source = np.array([[[0.0, 127.5, 300.0]]], dtype=np.float32)

        converted = _to_pil_rgb(source)

        np.testing.assert_array_equal(
            np.asarray(converted),
            np.array([[[0, 127, 255]]], dtype=np.uint8),
        )

    def test_pil_input_is_converted_to_rgb(self) -> None:
        source = Image.new("RGBA", (1, 1), (1, 2, 3, 4))

        converted = _to_pil_rgb(source)

        self.assertEqual(converted.mode, "RGB")
        self.assertEqual(converted.getpixel((0, 0)), (1, 2, 3))

    def test_non_finite_values_are_rejected(self) -> None:
        source = np.array([[[np.nan, 0.0, 1.0]]], dtype=np.float32)

        with self.assertRaisesRegex(ValueError, "finite"):
            _to_pil_rgb(source)

    def test_invalid_shape_and_dtype_are_rejected(self) -> None:
        invalid_shapes = (
            np.empty((0, 2, 3), dtype=np.uint8),
            np.empty((2, 2, 2), dtype=np.uint8),
            np.empty((2, 2, 3, 1), dtype=np.uint8),
        )
        for source in invalid_shapes:
            with self.subTest(shape=source.shape):
                with self.assertRaises(ValueError):
                    _to_pil_rgb(source)

        with self.assertRaisesRegex(ValueError, "numeric"):
            _to_pil_rgb(np.array([[[("not", "numeric")]]], dtype=object))


class YoloServiceContractTests(unittest.TestCase):
    """recognize_image 输入契约：阈值范围校验必须在加载模型之前触发。"""

    def test_conf_threshold_out_of_range_is_rejected(self) -> None:
        image = Image.new("RGB", (8, 8), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "conf_threshold"):
            recognize_image(image, conf_threshold=1.1)
        with self.assertRaisesRegex(ValueError, "conf_threshold"):
            recognize_image(image, conf_threshold=-0.1)

    def test_iou_threshold_out_of_range_is_rejected(self) -> None:
        image = Image.new("RGB", (8, 8), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "iou_threshold"):
            recognize_image(image, iou_threshold=1.1)
        with self.assertRaisesRegex(ValueError, "iou_threshold"):
            recognize_image(image, iou_threshold=-0.1)


class ParseDetectionsTests(unittest.TestCase):
    """parse_detections 将 Ultralytics boxes 转为应用自有 Detection。"""

    def test_missing_boxes_returns_empty(self) -> None:
        result = SimpleNamespace(boxes=None)
        self.assertEqual(parse_detections(result, names=None), [])

    def test_no_detections_returns_empty(self) -> None:
        result = SimpleNamespace(
            boxes=SimpleNamespace(
                xyxy=np.empty((0, 4), dtype=np.float32),
                conf=np.empty((0,), dtype=np.float32),
                cls=np.empty((0,), dtype=np.float32),
            )
        )
        self.assertEqual(parse_detections(result, names={}), [])

    def test_builds_detection_values_in_order(self) -> None:
        names = {0: "cardboard", 1: "plastic"}
        result = SimpleNamespace(
            boxes=SimpleNamespace(
                xyxy=np.array([[10, 20, 30, 40], [0, 0, 5, 5]], dtype=np.float32),
                conf=np.array([0.9, 0.7], dtype=np.float32),
                cls=np.array([0, 1], dtype=np.float32),
            )
        )

        detections = parse_detections(result, names)

        self.assertEqual(len(detections), 2)
        first, second = detections
        self.assertEqual(first.class_id, 0)
        self.assertEqual(first.class_name, "cardboard")
        self.assertAlmostEqual(first.confidence, 0.9)
        self.assertEqual(first.box, (10.0, 20.0, 30.0, 40.0))
        self.assertAlmostEqual(first.area, 20.0 * 20.0)
        self.assertEqual(second.class_name, "plastic")
        self.assertEqual(second.to_dict()["box"], [0.0, 0.0, 5.0, 5.0])

    def test_tensor_like_inputs_are_supported(self) -> None:
        class FakeTensor:
            def __init__(self, data: np.ndarray) -> None:
                self._data = data

            def detach(self) -> "FakeTensor":
                return self

            def cpu(self) -> "FakeTensor":
                return self

            def numpy(self) -> np.ndarray:
                return self._data

        result = SimpleNamespace(
            boxes=SimpleNamespace(
                xyxy=FakeTensor(np.array([[0, 0, 4, 4]], dtype=np.float32)),
                conf=FakeTensor(np.array([0.6], dtype=np.float32)),
                cls=FakeTensor(np.array([2], dtype=np.float32)),
            )
        )
        detections = parse_detections(result, names={2: "glass"})
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].class_name, "glass")


class ClassNameMappingTests(unittest.TestCase):
    """_class_name 对 dict/sequence/越界/None 的类别名映射。"""

    def test_mapping_names(self) -> None:
        self.assertEqual(_class_name({0: "cardboard", 1: "glass"}, 0), "cardboard")
        self.assertEqual(_class_name({0: "cardboard"}, 99), "class_99")

    def test_string_key_mapping_falls_back(self) -> None:
        self.assertEqual(_class_name({"0": "cardboard"}, 0), "cardboard")

    def test_sequence_names(self) -> None:
        self.assertEqual(_class_name(["cardboard", "glass"], 1), "glass")
        self.assertEqual(_class_name(["cardboard"], 5), "class_5")

    def test_none_names(self) -> None:
        self.assertEqual(_class_name(None, 3), "class_3")


class DeviceSelectionTests(unittest.TestCase):
    """model_cache.get_device 设备选择契约（patch 全局 torch.cuda）。"""

    @patch("torch.cuda.is_available", return_value=True)
    def test_auto_uses_cuda_when_available(self, mock_is_available: MagicMock) -> None:
        self.assertEqual(get_device("auto"), "cuda:0")

    @patch("torch.cuda.is_available", return_value=False)
    def test_auto_falls_back_to_cpu(self, mock_is_available: MagicMock) -> None:
        self.assertEqual(get_device("auto"), "cpu")

    def test_cpu_is_returned(self) -> None:
        self.assertEqual(get_device("cpu"), "cpu")

    @patch("torch.cuda.device_count", return_value=2)
    @patch("torch.cuda.is_available", return_value=True)
    def test_cuda_index_validated(
        self,
        mock_is_available: MagicMock,
        mock_device_count: MagicMock,
    ) -> None:
        self.assertEqual(get_device("cuda:1"), "cuda:1")

    @patch("torch.cuda.device_count", return_value=1)
    @patch("torch.cuda.is_available", return_value=True)
    def test_cuda_index_out_of_range(
        self,
        mock_is_available: MagicMock,
        mock_device_count: MagicMock,
    ) -> None:
        with self.assertRaisesRegex(ValueError, "not available"):
            get_device("cuda:3")

    @patch("torch.cuda.is_available", return_value=False)
    def test_cuda_unavailable_raises(self, mock_is_available: MagicMock) -> None:
        with self.assertRaisesRegex(RuntimeError, "CUDA is unavailable"):
            get_device("cuda:0")

    def test_unsupported_device_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported device"):
            get_device("gpu")


class ModelLoadTests(unittest.TestCase):
    def test_missing_weights_raise_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            missing = Path(temporary_directory) / "missing.pt"
            with self.assertRaisesRegex(FileNotFoundError, "YOLO weights not found"):
                load_yolo_model(missing)


class RecognizeImageFlowTests(unittest.TestCase):
    """recognize_image 主流程（mock load_yolo_model，不依赖真实 best.pt）。"""

    @staticmethod
    def _fake_model() -> MagicMock:
        boxes = MagicMock()
        boxes.xyxy = np.array([[0, 0, 10, 10]], dtype=np.float32)
        boxes.conf = np.array([0.8], dtype=np.float32)
        boxes.cls = np.array([2], dtype=np.float32)
        result = MagicMock()
        result.boxes = boxes
        result.names = {2: "plastic"}
        result.plot.return_value = np.zeros((10, 10, 3), dtype=np.uint8)
        model = MagicMock()
        model.names = {2: "plastic"}
        model.predict.return_value = [result]
        return model

    def test_recognize_image_returns_owned_result_without_pil_leak(self) -> None:
        model = self._fake_model()
        with patch("services.yolo_service.get_device", return_value="cpu"):
            with patch("services.yolo_service.load_yolo_model", return_value=model):
                image = Image.new("RGB", (10, 10), (0, 0, 0))
                result = recognize_image(
                    image,
                    conf_threshold=0.5,
                    device="cpu",
                )

        self.assertEqual(len(result.detections), 1)
        detection = result.detections[0]
        self.assertEqual(detection.class_name, "plastic")
        self.assertAlmostEqual(detection.confidence, 0.8)
        self.assertEqual(result.counts, {"plastic": 1})
        self.assertEqual(result.device, "cpu")
        self.assertEqual(result.backend, "ultralytics-yolo")
        self.assertEqual(result.model_version, MODEL_VERSION)
        self.assertIsInstance(result.annotated_image, Image.Image)
        self.assertIsInstance(result.created_at, str)

        model.predict.assert_called_once()
        _, kwargs = model.predict.call_args
        self.assertEqual(kwargs["conf"], 0.5)
        self.assertEqual(kwargs["device"], "cpu")

    def test_recognize_image_empty_result_has_empty_counts(self) -> None:
        model = self._fake_model()
        empty_result = MagicMock()
        empty_result.boxes = MagicMock()
        empty_result.boxes.xyxy = np.empty((0, 4), dtype=np.float32)
        empty_result.boxes.conf = np.empty((0,), dtype=np.float32)
        empty_result.boxes.cls = np.empty((0,), dtype=np.float32)
        empty_result.names = {2: "plastic"}
        empty_result.plot.return_value = np.zeros((10, 10, 3), dtype=np.uint8)
        model.predict.return_value = [empty_result]

        with patch("services.yolo_service.get_device", return_value="cpu"):
            with patch("services.yolo_service.load_yolo_model", return_value=model):
                image = Image.new("RGB", (10, 10), (0, 0, 0))
                result = recognize_image(image, device="cpu")

        self.assertEqual(result.detections, ())
        self.assertEqual(result.counts, {})
        self.assertEqual(result.model_version, MODEL_VERSION)


class ModelCacheFingerprintTests(unittest.TestCase):
    """权重指纹（mtime_ns + size）用于缓存失效判定。"""

    def test_weight_fingerprint_changes_when_file_replaced(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            weight = Path(temporary_directory) / "weights.pt"
            weight.write_bytes(b"v1")
            first = _weight_fingerprint(weight)
            weight.write_bytes(b"v2-much-longer-content")
            second = _weight_fingerprint(weight)

            self.assertNotEqual(first, second)

    def test_weight_fingerprint_stable_without_change(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            weight = Path(temporary_directory) / "weights.pt"
            weight.write_bytes(b"stable")
            first = _weight_fingerprint(weight)
            second = _weight_fingerprint(weight)
            self.assertEqual(first, second)


class CacheReloadTriggerTests(unittest.TestCase):
    """权重指纹参与缓存键：原地替换权重后缓存键应变化并触发重载。

    本测试验证 `load_yolo_model` 传给缓存层的三个关键参数
    `(path, device, fingerprint)`：原地替换权重后指纹变化，进而使
    `st.cache_resource` 的缓存键失效（Streamlit runtime 下触发重载；
    无 runtime 的 fallback 下每次调用即重载，指纹契约仍成立）。
    """

    def test_weight_replace_changes_cache_key_and_reloads(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            weight = Path(temporary_directory) / "best.pt"
            weight.write_bytes(b"weights-v1")
            with patch("services.model_cache._load_yolo_cached") as loader:
                loader.side_effect = lambda *args, **kwargs: object()
                first = load_yolo_model(weight)
                weight.write_bytes(b"weights-v2-with-more-bytes")
                second = load_yolo_model(weight)

            self.assertIsNot(first, second)
            self.assertEqual(loader.call_count, 2)
            first_key = loader.call_args_list[0][0]
            second_key = loader.call_args_list[1][0]
            self.assertEqual(first_key[0], str(weight.resolve()))
            self.assertEqual(first_key[1], second_key[1])
            self.assertNotEqual(first_key[2], second_key[2])

    def test_unchanged_weight_keeps_stable_cache_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            weight = Path(temporary_directory) / "best.pt"
            weight.write_bytes(b"weights-v1")
            with patch("services.model_cache._load_yolo_cached") as loader:
                loader.side_effect = lambda *args, **kwargs: object()
                load_yolo_model(weight)
                load_yolo_model(weight)

            first_key = loader.call_args_list[0][0]
            second_key = loader.call_args_list[1][0]
            self.assertEqual(first_key, second_key)


class InferenceLockTests(unittest.TestCase):
    def test_predict_lock_supports_lock_protocol(self) -> None:
        self.assertTrue(callable(_PREDICT_LOCK.acquire))
        self.assertTrue(callable(_PREDICT_LOCK.release))


class PredictConcurrencyTests(unittest.TestCase):
    """全局推理锁应保证并发 predict 串行执行，避免共享模型实例被并行撕裂。"""

    @staticmethod
    def _empty_result() -> MagicMock:
        boxes = MagicMock()
        boxes.xyxy = np.empty((0, 4), dtype=np.float32)
        boxes.conf = np.empty((0,), dtype=np.float32)
        boxes.cls = np.empty((0,), dtype=np.float32)
        result = MagicMock()
        result.boxes = boxes
        result.names = {}
        result.plot.return_value = np.zeros((10, 10, 3), dtype=np.uint8)
        return result

    def test_concurrent_predict_calls_are_serialized(self) -> None:
        active = 0
        max_active = 0
        state_lock = threading.Lock()
        errors: list[Exception] = []

        def slow_predict(*args, **kwargs) -> list[MagicMock]:
            nonlocal active, max_active
            with state_lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.05)
            with state_lock:
                active -= 1
            return [self._empty_result()]

        model = MagicMock()
        model.names = {}
        model.predict.side_effect = slow_predict

        def worker() -> None:
            try:
                with patch("services.yolo_service.get_device", return_value="cpu"):
                    with patch("services.yolo_service.load_yolo_model", return_value=model):
                        image = Image.new("RGB", (10, 10), (0, 0, 0))
                        recognize_image(image, device="cpu")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(model.predict.call_count, 4)
        self.assertEqual(max_active, 1, "并发 predict 未被串行化，共享模型实例可能被并行撕裂")


if __name__ == "__main__":
    unittest.main()
