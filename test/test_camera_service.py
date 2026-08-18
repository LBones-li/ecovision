import path_setup
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from services.camera_service import (
    compute_smoothed_fps,
    ensure_camera_open,
    is_camera_session_expired,
    open_camera,
    read_frame_rgb,
)


class FakeCap:
    """最小 VideoCapture 替身，用于纯逻辑测试。"""

    def __init__(self, opened: bool = True, read_result=(True, None)) -> None:
        self._opened = opened
        self._read_result = read_result
        self._released = False

    def isOpened(self) -> bool:
        return self._opened

    def read(self):
        return self._read_result

    def release(self) -> None:
        self._released = True


class CameraServiceTests(unittest.TestCase):
    def test_compute_smoothed_fps_first_frame_uses_now(self) -> None:
        smoothed, last_frame_at = compute_smoothed_fps(
            now=5.0,
            last_frame_at=None,
            previous_smoothed=0.0,
        )
        self.assertEqual(last_frame_at, 5.0)
        # 首帧无上一帧时间戳，间隔退化为 1e-9，瞬时 FPS 极大（保持既有语义）
        self.assertGreater(smoothed, 1e6)

    def test_compute_smoothed_fps_applies_ema(self) -> None:
        smoothed, last_frame_at = compute_smoothed_fps(
            now=6.0,
            last_frame_at=5.0,
            previous_smoothed=10.0,
        )
        self.assertEqual(last_frame_at, 6.0)
        instant_fps = 1.0
        self.assertAlmostEqual(smoothed, 10.0 * 0.8 + instant_fps * 0.2)

    def test_session_expiry_boundaries(self) -> None:
        self.assertFalse(is_camera_session_expired(0.0, 59.0, 60.0))
        self.assertTrue(is_camera_session_expired(0.0, 60.0, 60.0))
        # 无起点视为刚启动，不判定超时
        self.assertFalse(is_camera_session_expired(None, 5.0, 60.0))

    def test_read_frame_rgb_returns_rgb_array(self) -> None:
        frame = np.zeros((4, 6, 3), dtype=np.uint8)
        cap = FakeCap(read_result=(True, frame))

        rgb = read_frame_rgb(cap)

        self.assertEqual(rgb.shape, (4, 6, 3))
        self.assertEqual(rgb.dtype, np.uint8)

    def test_read_frame_rgb_failure_raises(self) -> None:
        cap = FakeCap(read_result=(False, None))
        with self.assertRaisesRegex(RuntimeError, "帧失败"):
            read_frame_rgb(cap)

    def test_ensure_camera_open_reuses_session_cap(self) -> None:
        cap = FakeCap(opened=True)
        result = ensure_camera_open(cap, 0)
        self.assertIs(result, cap)

    def test_ensure_camera_open_creates_when_missing(self) -> None:
        cap = FakeCap(opened=True)
        with patch("services.camera_service.open_camera", return_value=cap):
            result = ensure_camera_open(None, 0)
        self.assertIs(result, cap)

    def test_ensure_camera_open_raises_when_not_opened(self) -> None:
        cap = FakeCap(opened=False)
        with self.assertRaisesRegex(RuntimeError, "摄像头不可用"):
            ensure_camera_open(cap, 0)

    @patch("services.camera_service.os.name", "nt")
    @patch("services.camera_service.cv2.VideoCapture")
    def test_open_camera_windows_uses_direct_show(self, mock_video_capture) -> None:
        open_camera(0)
        mock_video_capture.assert_called_once_with(0, cv2.CAP_DSHOW)

    @patch("services.camera_service.os.name", "posix")
    @patch("services.camera_service.cv2.VideoCapture")
    def test_open_camera_posix_uses_default_backend(self, mock_video_capture) -> None:
        open_camera(1)
        mock_video_capture.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
