import path_setup
import sqlite3
import tempfile
import unittest
from pathlib import Path

from repositories.recognition_repository import RecognitionRepository
from services.recognition_service import RecognitionDetection, RecognitionRecord


class RecognitionRepositoryTests(unittest.TestCase):
    @staticmethod
    def make_record(
        created_at: str,
        detections: tuple[RecognitionDetection, ...] | None = None,
    ) -> RecognitionRecord:
        if detections is None:
            detections = (
                RecognitionDetection(
                    class_id=0,
                    class_name="recyclable waste",
                    confidence=0.91,
                    box=(1.0, 2.0, 30.0, 40.0),
                    area=1520.0,
                ),
            )
        return RecognitionRecord(
            source_type="upload",
            source_name="sample.jpg",
            backend="yolo",
            model_version="test-model",
            device="cpu",
            inference_time_ms=12.5,
            created_at=created_at,
            detections=detections,
        )

    def test_memory_repository_can_create_and_read_record(self) -> None:
        record = self.make_record(
            "2026-07-31T10:00:00+00:00",
            (
                RecognitionDetection(
                    class_id=0,
                    class_name="recyclable waste",
                    confidence=0.91,
                    box=(1.0, 2.0, 30.0, 40.0),
                    area=1520.0,
                ),
                RecognitionDetection(
                    class_id=3,
                    class_name="hazardous waste",
                    confidence=0.82,
                    box=(50.0, 60.0, 70.0, 80.0),
                    area=400.0,
                ),
            ),
        )

        with RecognitionRepository(":memory:") as repository:
            record_id = repository.create_record(record)
            saved = repository.get_record(record_id)

        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved["source_type"], "upload")
        self.assertEqual(saved["model_version"], "test-model")
        self.assertEqual(len(saved["detections"]), 2)
        self.assertEqual(saved["detections"][1]["class_name"], "hazardous waste")
        self.assertEqual(saved["detections"][1]["box"], [50.0, 60.0, 70.0, 80.0])

    def test_memory_repository_recent_records_and_aggregates(self) -> None:
        first = self.make_record(
            "2026-07-30T10:00:00+00:00",
            (
                RecognitionDetection(
                    class_id=0,
                    class_name="recyclable waste",
                    confidence=0.9,
                    box=(0.0, 0.0, 10.0, 10.0),
                    area=100.0,
                ),
                RecognitionDetection(
                    class_id=2,
                    class_name="kitchen waste",
                    confidence=0.8,
                    box=(10.0, 10.0, 20.0, 20.0),
                    area=100.0,
                ),
            ),
        )
        second = self.make_record("2026-07-31T10:00:00+00:00")

        with RecognitionRepository(":memory:") as repository:
            repository.create_record(first)
            repository.create_record(second)

            recent = repository.get_recent_records(limit=2)
            all_classes = repository.count_by_class()
            one_day_classes = repository.count_by_class(
                start_time="2026-07-31T00:00:00+00:00",
                end_time="2026-08-01T00:00:00+00:00",
            )
            by_day = repository.count_by_time_range()

        self.assertEqual([item["created_at"] for item in recent], [
            "2026-07-31T10:00:00+00:00",
            "2026-07-30T10:00:00+00:00",
        ])
        self.assertEqual(
            all_classes,
            {"recyclable waste": 2, "kitchen waste": 1},
        )
        self.assertEqual(one_day_classes, {"recyclable waste": 1})
        self.assertEqual(
            by_day,
            [
                {"period": "2026-07-30", "count": 1},
                {"period": "2026-07-31", "count": 1},
            ],
        )

    def test_file_backed_repository_persists_between_instances(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "nested" / "records.db"
            record = self.make_record("2026-07-31T12:00:00+00:00")

            first_repository = RecognitionRepository(database_path)
            record_id = first_repository.create_record(record)
            first_repository.close()

            second_repository = RecognitionRepository(database_path)
            try:
                saved = second_repository.get_record(record_id)
                self.assertTrue(database_path.parent.exists())
            finally:
                second_repository.close()

        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved["id"], record_id)

    def test_create_record_rolls_back_when_detection_insert_fails(self) -> None:
        invalid_record = self.make_record(
            "2026-07-31T13:00:00+00:00",
            (
                RecognitionDetection(
                    class_id=0,
                    class_name="recyclable waste",
                    confidence=1.5,
                    box=(0.0, 0.0, 10.0, 10.0),
                    area=100.0,
                ),
            ),
        )

        with RecognitionRepository(":memory:") as repository:
            with self.assertRaises(sqlite3.IntegrityError):
                repository.create_record(invalid_record)
            self.assertEqual(repository.get_recent_records(), [])

    def test_get_recent_records_rejects_non_positive_limit(self) -> None:
        with RecognitionRepository(":memory:") as repository:
            with self.assertRaises(ValueError):
                repository.get_recent_records(0)
            with self.assertRaises(ValueError):
                repository.get_recent_records(-1)

    def test_close_is_idempotent_and_blocks_operations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_paths = (":memory:", Path(temporary_directory) / "records.db")
            for database_path in database_paths:
                repository = RecognitionRepository(database_path)
                repository.close()
                repository.close()

                with self.assertRaises(RuntimeError):
                    repository.get_recent_records()

    def test_memory_repository_instances_are_isolated(self) -> None:
        record = self.make_record("2026-07-31T14:00:00+00:00")

        with RecognitionRepository(":memory:") as first_repository:
            first_repository.create_record(record)
            with RecognitionRepository(":memory:") as second_repository:
                self.assertEqual(second_repository.get_recent_records(), [])

    def test_on_delete_cascade_removes_detections(self) -> None:
        record = self.make_record("2026-07-31T15:00:00+00:00")

        with RecognitionRepository(":memory:") as repository:
            record_id = repository.create_record(record)
            connection = repository._get_connection()
            connection.execute(
                "DELETE FROM recognition_records WHERE id = ?",
                (record_id,),
            )
            connection.commit()
            remaining = connection.execute(
                "SELECT COUNT(*) FROM recognition_detections WHERE record_id = ?",
                (record_id,),
            ).fetchone()[0]

        self.assertEqual(remaining, 0)

    def test_get_records_uses_half_open_time_range(self) -> None:
        records = [
            self.make_record("2026-07-30T10:00:00+00:00"),
            self.make_record("2026-07-31T00:00:00+00:00"),
            self.make_record("2026-07-31T12:00:00+00:00"),
            self.make_record("2026-08-01T00:00:00+00:00"),
        ]
        with RecognitionRepository(":memory:") as repository:
            for record in records:
                repository.create_record(record)
            filtered = repository.get_records(
                start_time="2026-07-31T00:00:00+00:00",
                end_time="2026-08-01T00:00:00+00:00",
            )

        self.assertEqual(
            [item["created_at"] for item in filtered],
            ["2026-07-31T12:00:00+00:00", "2026-07-31T00:00:00+00:00"],
        )


if __name__ == "__main__":
    unittest.main()
