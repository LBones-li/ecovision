"""Face detection service tests (B-14)."""

import path_setup
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

import services.face_detection as face_detection


def _image(size: tuple[int, int] = (100, 100)) -> Image.Image:
    return Image.fromarray(np.zeros((*size, 3), dtype=np.uint8))


class FaceDetectionTests(unittest.TestCase):
    @patch("services.face_detection._detector_available", return_value=False)
    def test_load_returns_none_when_model_missing(self, _mock_available) -> None:
        self.assertIsNone(face_detection.load_face_detector())

    @patch("services.face_detection._detector_available", return_value=False)
    def test_detect_faces_degrades_gracefully(self, _mock_available) -> None:
        result = face_detection.detect_faces(_image())
        self.assertEqual(result.faces, ())
        self.assertFalse(result.model_loaded)
        self.assertIn("人脸检测模型缺失", result.message)

    def test_invalid_threshold_rejected(self) -> None:
        with self.assertRaises(ValueError):
            face_detection.detect_faces(_image(), confidence_threshold=1.5)

    @patch("services.face_detection._detector_available", return_value=True)
    @patch("cv2.dnn.readNetFromCaffe")
    def test_detects_faces_when_model_present(
        self, mock_readnet, _mock_available
    ) -> None:
        detector = Mock()
        # OpenCV SSD 输出格式：[batch, class, confidence, x1, y1, x2, y2]
        detections = np.array(
            [
                [
                    [
                        [0, 0, 0.9, 0.1, 0.2, 0.3, 0.0],
                        [0, 0, 0.8, 0.4, 0.5, 0.6, 0.0],
                        [0, 0, 0.1, 0.0, 0.0, 0.1, 0.0],
                    ]
                ]
            ],
            dtype=np.float32,
        )
        detector.forward.return_value = detections
        mock_readnet.return_value = detector

        result = face_detection.detect_faces(_image(), confidence_threshold=0.5)
        self.assertTrue(result.model_loaded)
        self.assertEqual(len(result.faces), 2)


if __name__ == "__main__":
    unittest.main()
