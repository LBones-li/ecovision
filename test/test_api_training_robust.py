"""阶段 8 契约测试：训练（G-01~G-03）/ 鲁棒（I-01）/ 评估快照核对（H-01）。"""

import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from io import BytesIO
from unittest.mock import patch

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from PIL import Image


class TrainingRobustApiTests(unittest.TestCase):
    """G/I/H 契约测试（临时库；训练后台线程 mock 避免真实训练）。"""

    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp()
        cls._db_path = os.path.join(cls._tmpdir, "app.db")
        os.environ["WASTE_DATABASE_PATH"] = cls._db_path
        from api.settings import get_settings

        get_settings.cache_clear()
        from repositories.database import initialize_database

        initialize_database(cls._db_path)
        from api.main import create_app

        cls.app = create_app()
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        from api.settings import get_settings

        get_settings.cache_clear()
        os.environ.pop("WASTE_DATABASE_PATH", None)
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = sqlite3.connect(self._db_path)
        try:
            for table in (
                "training_tasks", "recognition_detections", "recognition_records",
                "recognition_sessions", "login_history", "users", "system_logs", "settings",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")
            conn.commit()
        finally:
            conn.close()

    def _auth(self) -> dict[str, str]:
        self.client.post(
            "/api/v1/auth/register",
            json={"username": "alice", "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "secret1", "device_token": "dev", "device_name": "n"},
        ).json()["data"]["token"]
        return {"Authorization": f"Bearer {token}"}

    # ---------- G-01 训练创建 ----------

    def test_train_create_and_409(self):
        auth = self._auth()
        with patch("services.training_service.start_training"), patch("services.training_service.training_is_running", return_value=False):
            r = self.client.post("/api/v1/train", json={"base_model": "yolov8n.pt"}, headers=auth)
            self.assertEqual(r.status_code, 200)
            data = r.json()["data"]
            self.assertEqual(data["status"], "queued")
            self.assertIsNotNone(data["task_id"])
            time.sleep(0.6)  # 等后台线程完成
            # 完成后可再建（非 running）
            r2 = self.client.post("/api/v1/train", json={"base_model": "yolov8n.pt"}, headers=auth)
            self.assertEqual(r2.status_code, 200)

    def test_train_conflict_when_running(self):
        auth = self._auth()
        # 手动插入 running 任务
        from repositories.training_repository import TrainingRepository

        with TrainingRepository(self._db_path) as repo:
            tid = repo.create_task(1, "yolov8n.pt", 30, 640, 16, "data.yaml")
            repo.update_task(tid, status="running", started_at="2026-08-12T02:00:00+00:00")
        r = self.client.post("/api/v1/train", json={"base_model": "yolov8n.pt"}, headers=auth)
        self.assertEqual(r.status_code, 409)

    def test_train_guest_403(self):
        r = self.client.post("/api/v1/train", json={"base_model": "yolov8n.pt"})
        self.assertEqual(r.status_code, 403)

    # ---------- G-02/G-03 状态与列表 ----------

    def test_train_status_and_tasks(self):
        auth = self._auth()
        from repositories.training_repository import TrainingRepository

        with TrainingRepository(self._db_path) as repo:
            tid = repo.create_task(1, "yolov8n.pt", 30, 640, 16, "data.yaml")
            repo.update_task(tid, status="completed", progress=100, completed_at="2026-08-12T03:00:00+00:00")
        r = self.client.get(f"/api/v1/train/status?task_id={tid}", headers=auth)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["progress"], 100)
        r = self.client.get("/api/v1/train/tasks", headers=auth)
        self.assertEqual(r.json()["data"]["total"], 1)
        self.assertEqual(r.json()["data"]["items"][0]["base_model"], "yolov8n.pt")
        # 404 他人任务
        self.client.post(
            "/api/v1/auth/register",
            json={"username": "bob", "password": "secret1", "confirm_password": "secret1"},
        )
        bob = self.client.post(
            "/api/v1/auth/login",
            json={"username": "bob", "password": "secret1", "device_token": "d", "device_name": "n"},
        ).json()["data"]["token"]
        r = self.client.get(f"/api/v1/train/status?task_id={tid}", headers={"Authorization": f"Bearer {bob}"})
        self.assertEqual(r.status_code, 404)

    # ---------- I-01 鲁棒 ----------

    def test_robust_run(self):
        auth = self._auth()
        from services.yolo_service import Detection, RecognitionResult

        def fake_recognize(image, **kwargs):
            return RecognitionResult(
                detections=(Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100),),
                counts={"kitchen waste": 1},
                annotated_image=None,
                inference_time_ms=5.0,
                device="cuda:0",
                model_version="yolov8n-waste-baseline",
                backend="ultralytics-yolo",
                created_at="2026-08-12T02:00:00+00:00",
                source_type="robust",
                source_name=None,
            )

        with patch("services.perturbation.load_val_images", return_value=[Image.new("RGB", (16, 16), "red") for _ in range(2)]), patch(
            "services.yolo_service.recognize_image", side_effect=fake_recognize
        ):
            r = self.client.post("/api/v1/robust/run", json={"image_count": 2}, headers=auth)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertAlmostEqual(data["overall_accuracy"], 1.0)
        self.assertEqual(len(data["results"]), 5)  # SCENES 默认 5

    # ---------- H-01 评估快照核对（8.2）----------

    def test_evaluate_snapshot_with_data(self):
        auth = self._auth()
        from pathlib import Path
        from services.metrics_service import EvaluationSnapshot

        snapshot = EvaluationSnapshot(
            model_version="yolov8n-waste-baseline",
            device="cuda:0",
            created_at="2026-08-12T02:00:00+00:00",
            mAP50=0.8053,
            mAP50_95=0.6756,
            precision=0.8329,
            recall=0.7309,
            names=("kitchen waste", "recyclable waste"),
            per_class={"kitchen waste": {"ap50": 0.84}},
            save_dir=Path("/tmp/val"),
            confusion_matrix_png=None,
            pr_curve_png=None,
            f1_curve_png=None,
        )
        with patch("services.metrics_service.load_evaluation_snapshot", return_value=snapshot):
            r = self.client.get("/api/v1/evaluate/snapshot", headers=auth)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertAlmostEqual(data["mAP50"], 0.8053)
        self.assertEqual(data["model_version"], "yolov8n-waste-baseline")


if __name__ == "__main__":
    unittest.main()
