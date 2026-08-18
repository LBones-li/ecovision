import path_setup
import sqlite3
import unittest

from repositories.recognition_repository import RecognitionRepository
from services.recognition_service import RecognitionDetection, RecognitionRecord


class DataBoundaryTests(unittest.TestCase):
    def make_record(self, created_at: str) -> RecognitionRecord:
        return RecognitionRecord(
            source_type="upload",
            source_name="sample.jpg",
            backend="yolo",
            model_version="test-model",
            device="cpu",
            inference_time_ms=10.0,
            created_at=created_at,
            detections=(
                RecognitionDetection(
                    class_id=0,
                    class_name="recyclable waste",
                    confidence=0.8,
                    box=(0.0, 0.0, 2.0, 2.0),
                    area=4.0,
                ),
                RecognitionDetection(
                    class_id=3,
                    class_name="hazardous waste",
                    confidence=0.6,
                    box=(2.0, 2.0, 4.0, 4.0),
                    area=4.0,
                ),
            ),
        )

    def test_aggregates_and_logs_share_memory_repository(self) -> None:
        with RecognitionRepository(":memory:") as repository:
            repository.create_record(self.make_record("2026-08-02T10:15:00+00:00"))
            repository.create_log(
                "2026-08-02T10:16:00+00:00",
                "INFO",
                "test",
                "识别完成, sample",
            )

            self.assertEqual(repository.count_records(), 1)
            self.assertAlmostEqual(repository.average_confidence(), 0.7)
            self.assertEqual(repository.count_by_hour()[0], {"period": "10", "count": 1})
            self.assertEqual(repository.get_logs()[0]["message"], "识别完成, sample")

    def test_record_and_log_commit_atomically(self) -> None:
        record = self.make_record("2026-08-02T10:00:00+00:00")
        with RecognitionRepository(":memory:") as repository:
            record_id = repository.create_record_with_log(
                record,
                record.created_at,
                "INFO",
                "test",
                "saved",
            )
            self.assertIsNotNone(repository.get_record(record_id))
            self.assertEqual(len(repository.get_logs()), 1)

    def test_log_failure_rolls_back_record_and_detections(self) -> None:
        record = self.make_record("2026-08-02T10:00:00+00:00")
        with RecognitionRepository(":memory:") as repository:
            original_insert_log = repository._insert_log

            def fail_log(*args: object, **kwargs: object) -> int:
                raise sqlite3.IntegrityError("simulated log failure")

            repository._insert_log = fail_log  # type: ignore[method-assign]
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    repository.create_record_with_log(
                        record,
                        record.created_at,
                        "INFO",
                        "test",
                        "failed",
                    )
            finally:
                repository._insert_log = original_insert_log  # type: ignore[method-assign]

            self.assertEqual(repository.get_recent_records(), [])
            self.assertEqual(repository.get_logs(), [])

    def test_log_filters_and_boundaries(self) -> None:
        with RecognitionRepository(":memory:") as repository:
            repository.create_log("2026-08-02T10:00:00+00:00", "INFO", "a", "first")
            repository.create_log("2026-08-02T11:00:00+00:00", "ERROR", "b", "second")

            logs = repository.get_logs(
                level="ERROR",
                start_time="2026-08-02T11:00:00+00:00",
                end_time="2026-08-02T12:00:00+00:00",
            )

        self.assertEqual([log["message"] for log in logs], ["second"])

    def test_invalid_log_values_and_limits_are_rejected(self) -> None:
        with RecognitionRepository(":memory:") as repository:
            with self.assertRaises(ValueError):
                repository.create_log("now", "NOTICE", "test", "bad")
            with self.assertRaises(ValueError):
                repository.get_logs(limit=0)


if __name__ == "__main__":
    unittest.main()
