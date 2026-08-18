import path_setup
import csv
import io
import unittest
from datetime import datetime, timedelta, timezone

from repositories.recognition_repository import RecognitionRepository
from services.log_service import log_event
from services.metrics_service import build_dashboard_snapshot, utc_day_bounds
from services.recognition_service import (
    RecognitionDetection,
    RecognitionRecord,
    save_recognition_result,
)
from services.report_service import (
    MAX_EXPORT_ROWS,
    _safe_cell,
    export_log_csv,
    log_csv,
    recognition_csv,
)
from services.yolo_service import Detection, RecognitionResult


class ServiceTests(unittest.TestCase):
    def make_record(self) -> RecognitionRecord:
        return RecognitionRecord(
            source_type="upload",
            source_name="sample.jpg",
            backend="yolo",
            model_version="test-model",
            device="cpu",
            inference_time_ms=10.0,
            created_at="2026-08-02T10:15:00+00:00",
            detections=(
                RecognitionDetection(0, "recyclable waste", 0.8, (0, 0, 2, 2), 4),
            ),
        )

    def test_report_day_uses_shanghai_calendar_bounds(self) -> None:
        start, end = utc_day_bounds(datetime(2026, 8, 2, 0, 30, tzinfo=timezone(timedelta(hours=8))))

        self.assertEqual(start, "2026-08-01T16:00:00+00:00")
        self.assertEqual(end, "2026-08-02T16:00:00+00:00")

    def test_empty_dashboard_has_real_empty_values(self) -> None:
        with RecognitionRepository(":memory:") as repository:
            snapshot = build_dashboard_snapshot(
                repository,
                now=datetime(2026, 8, 2, 12, tzinfo=timezone.utc),
            )

        self.assertEqual(snapshot.today_record_count, 0)
        self.assertIsNone(snapshot.average_confidence)
        self.assertIsNone(snapshot.latest_model_version)
        self.assertEqual(len(snapshot.hourly_counts), 24)
        self.assertTrue(all(row["count"] == 0 for row in snapshot.hourly_counts))

    def test_save_recognition_result_writes_record_and_log(self) -> None:
        result = RecognitionResult(
            detections=(Detection(0, "recyclable waste", 0.8, (0, 0, 2, 2), 4.0),),
            counts={"recyclable waste": 1},
            annotated_image=None,
            inference_time_ms=10.0,
            device="cpu",
            model_version="test-model",
            backend="yolo",
            created_at="2026-08-02T10:15:00+00:00",
            source_type="upload",
            source_name="sample.jpg",
        )
        with RecognitionRepository(":memory:") as repository:
            record_id = save_recognition_result(result, repository)
            self.assertIsNotNone(repository.get_record(record_id))
            self.assertEqual(len(repository.get_logs()), 1)

    def test_csv_formula_guard_handles_leading_whitespace(self) -> None:
        for value in ("=1+1", " +1", "\t=1+1", "\n-1+1", "﻿@cmd"):
            with self.subTest(value=value):
                self.assertTrue(_safe_cell(value).startswith("'"))

    def test_export_limit_is_rejected_or_detected(self) -> None:
        with self.assertRaises(ValueError):
            export_log_csv(RecognitionRepository(":memory:"), limit=MAX_EXPORT_ROWS + 1)

    def test_dashboard_and_csv_use_repository_data(self) -> None:
        with RecognitionRepository(":memory:") as repository:
            repository.create_record(self.make_record())
            log_event(repository, "INFO", "test", "hello, world")
            snapshot = build_dashboard_snapshot(
                repository,
                now=datetime(2026, 8, 2, 12, tzinfo=timezone.utc),
            )
            recognition_output = recognition_csv(repository.get_records())
            log_output = log_csv(repository.get_logs())

        self.assertEqual(snapshot.today_record_count, 1)
        self.assertAlmostEqual(snapshot.average_confidence or 0, 0.8)
        self.assertIn("recyclable waste", recognition_output)
        self.assertIn('"hello, world"', log_output)
        self.assertEqual(len(list(csv.reader(io.StringIO(recognition_output)))), 2)


if __name__ == "__main__":
    unittest.main()
