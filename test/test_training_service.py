"""Training service tests: config validation and results.csv progress parsing."""

import path_setup
import tempfile
import unittest
from pathlib import Path

import services.training_service as training_service
from services.training_service import TrainingConfig


class TrainingConfigTests(unittest.TestCase):
    def test_valid_config_passes(self) -> None:
        TrainingConfig(base_model="yolov8n.pt", epochs=30, imgsz=640, batch=16).validate()

    def test_invalid_base_model_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TrainingConfig(base_model="efficientnet.pt").validate()

    def test_non_positive_epochs_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TrainingConfig(epochs=0).validate()

    def test_non_positive_imgsz_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TrainingConfig(imgsz=-1).validate()

    def test_non_positive_batch_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TrainingConfig(batch=0).validate()

    def test_start_rejected_when_already_running(self) -> None:
        original = dict(training_service._training_state)
        training_service._training_state["running"] = True
        try:
            with self.assertRaises(RuntimeError):
                training_service.start_training(TrainingConfig())
        finally:
            training_service._training_state.update(original)


class TrainingProgressTests(unittest.TestCase):
    def _write_results_csv(self, runs: Path, epochs: int) -> None:
        train = runs / "train-1"
        train.mkdir(parents=True, exist_ok=True)
        lines = ["epoch,   metrics/mAP50(B),  train/box_loss"]
        for i in range(epochs):
            lines.append(f"{i}, {0.5 + i * 0.1:.4f}, {1.0 - i * 0.1:.4f}")
        (train / "results.csv").write_text("\n".join(lines), encoding="utf-8")

    def test_no_train_dir_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            original = training_service.PROJECT_ROOT
            training_service.PROJECT_ROOT = Path(td)
            try:
                self.assertIsNone(training_service.read_training_progress())
            finally:
                training_service.PROJECT_ROOT = original

    def test_parses_results_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            runs = Path(td) / "runs" / "detect"
            self._write_results_csv(runs, 3)
            original = training_service.PROJECT_ROOT
            training_service.PROJECT_ROOT = Path(td)
            try:
                progress = training_service.read_training_progress()
            finally:
                training_service.PROJECT_ROOT = original

            self.assertIsNotNone(progress)
            self.assertEqual(progress["epoch_count"], 3)
            self.assertIn("metrics/mAP50(B)", progress["columns"])
            self.assertAlmostEqual(progress["rows"][2]["metrics/mAP50(B)"], 0.7, places=4)


if __name__ == "__main__":
    unittest.main()
