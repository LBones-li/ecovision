"""Evaluation snapshot tests for services.metrics_service."""

import path_setup
import json
import os
import tempfile
import unittest
from pathlib import Path

import services.metrics_service as metrics_service


class EvaluationSnapshotTests(unittest.TestCase):
    def _write_snapshot(self, runs: Path, name: str, mAP50: float, mtime: float) -> Path:
        val = runs / name
        val.mkdir(parents=True, exist_ok=True)
        metrics = {
            "model_version": "test-model",
            "device": "cpu",
            "created_at": "2026-01-02T00:00:00+00:00",
            "mAP50": mAP50,
            "mAP50_95": 0.5,
            "precision": 0.8,
            "recall": 0.7,
            "names": ["a", "b"],
            "per_class": {"a": {"ap50": 0.9, "ap": 0.8, "p": 0.85, "r": 0.75}},
        }
        metrics_file = val / "metrics.json"
        metrics_file.write_text(json.dumps(metrics), encoding="utf-8")
        (val / "confusion_matrix_normalized.png").write_bytes(b"png")
        os.utime(metrics_file, (mtime, mtime))
        return val

    def test_no_metrics_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            original = metrics_service.PROJECT_ROOT
            metrics_service.PROJECT_ROOT = Path(td)
            try:
                self.assertIsNone(metrics_service.load_evaluation_snapshot())
            finally:
                metrics_service.PROJECT_ROOT = original

    def test_corrupt_metrics_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            runs = Path(td) / "runs" / "detect"
            val = runs / "val-1"
            val.mkdir(parents=True)
            (val / "metrics.json").write_text("{ not valid json", encoding="utf-8")
            original = metrics_service.PROJECT_ROOT
            metrics_service.PROJECT_ROOT = Path(td)
            try:
                self.assertIsNone(metrics_service.load_evaluation_snapshot())
            finally:
                metrics_service.PROJECT_ROOT = original

    def test_loads_latest_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            runs = Path(td) / "runs" / "detect"
            self._write_snapshot(runs, "val-1", 0.4, 1_700_000_000.0)
            self._write_snapshot(runs, "val-2", 0.9, 1_700_000_100.0)
            original = metrics_service.PROJECT_ROOT
            metrics_service.PROJECT_ROOT = Path(td)
            try:
                snapshot = metrics_service.load_evaluation_snapshot()
            finally:
                metrics_service.PROJECT_ROOT = original

            self.assertIsNotNone(snapshot)
            self.assertAlmostEqual(snapshot.mAP50, 0.9, places=6)
            self.assertEqual(snapshot.model_version, "test-model")
            self.assertEqual(snapshot.names, ("a", "b"))
            self.assertTrue(snapshot.confusion_matrix_png.is_file())


if __name__ == "__main__":
    unittest.main()
