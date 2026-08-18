import path_setup
import importlib
import os
import unittest
from pathlib import Path

import config


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.previous_database_path = os.environ.get("DATABASE_PATH")
        self.previous_data_yaml_path = os.environ.get("DATA_YAML_PATH")

    def reload_with_database_path(self, value: str) -> object:
        os.environ["DATABASE_PATH"] = value
        return importlib.reload(config)

    def tearDown(self) -> None:
        if self.previous_database_path is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = self.previous_database_path
        if self.previous_data_yaml_path is None:
            os.environ.pop("DATA_YAML_PATH", None)
        else:
            os.environ["DATA_YAML_PATH"] = self.previous_data_yaml_path
        importlib.reload(config)

    def test_database_path_env_preserves_memory_sentinel(self) -> None:
        loaded_config = self.reload_with_database_path(":memory:")

        self.assertEqual(loaded_config.DATABASE_PATH, ":memory:")

    def test_database_path_env_resolves_regular_relative_path(self) -> None:
        loaded_config = self.reload_with_database_path("data/test-app.db")

        self.assertEqual(
            loaded_config.DATABASE_PATH,
            loaded_config.PROJECT_ROOT / "data" / "test-app.db",
        )
        self.assertTrue(Path(loaded_config.DATABASE_PATH).is_absolute())

    def test_data_yaml_path_default_resolves_project_copy(self) -> None:
        os.environ.pop("DATA_YAML_PATH", None)
        loaded_config = importlib.reload(config)

        self.assertEqual(
            loaded_config.DATA_YAML_PATH,
            loaded_config.PROJECT_ROOT
            / "datasets"
            / "垃圾四类检测YOLO"
            / "垃圾四类检测YOLO"
            / "垃圾四类检测YOLO"
            / "data.yaml",
        )
        self.assertTrue(Path(loaded_config.DATA_YAML_PATH).is_absolute())

    def test_data_yaml_path_env_overrides_default(self) -> None:
        os.environ["DATA_YAML_PATH"] = "dataset/custom/data.yaml"
        loaded_config = importlib.reload(config)

        self.assertEqual(
            loaded_config.DATA_YAML_PATH,
            loaded_config.PROJECT_ROOT / "dataset" / "custom" / "data.yaml",
        )

    def test_runtime_constants_are_defined(self) -> None:
        expected = {
            "BACKEND": "ultralytics-yolo",
            "IMAGE_FORMATS": ("jpg", "jpeg", "png", "bmp"),
            "CAMERA_INDEXES": (0, 1, 2),
            "REALTIME_PERSIST_INTERVAL_SECONDS": 1.0,
            "CAMERA_SESSION_SECONDS": 60.0,
            "TREND_LIMIT": 60,
            "FRAGMENT_REFRESH_SECONDS": 0.1,
            "LOG_EXPORT_LIMIT": 100,
        }
        for name, value in expected.items():
            with self.subTest(constant=name):
                self.assertEqual(getattr(config, name), value)


if __name__ == "__main__":
    unittest.main()
