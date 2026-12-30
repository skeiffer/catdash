"""Explicit assignments never rewrite collected readings."""

import os
import tempfile
import unittest
from pathlib import Path

from catdash import db
from catdash.config import get_settings


class AssignmentFixture(unittest.TestCase):
    def setUp(self):
        self.previous_path = os.environ.get("DB_PATH")
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DB_PATH"] = str(Path(self.tmp.name) / "assignments.db")
        get_settings.cache_clear()
        db.init_db()
        db.upsert_pets([{"id": "a", "name": "A"}, {"id": "b", "name": "B"}])
        db.upsert_activities([
            {"robot_id": "lr", "timestamp": "2026-06-01T09:59:00+00:00", "action": "Cat Detected"},
            {"robot_id": "lr", "timestamp": "2026-06-01T10:00:00+00:00",
             "action": "Pet Weight Recorded: 10 lbs", "weight_lbs": 10},
            {"robot_id": "lr", "timestamp": "2026-06-01T10:20:00+00:00", "action": "Clean Cycle In Progress"},
        ])
        db.upsert_weight_readings([
            {"pet_id": "a", "timestamp": "2026-06-01T10:00:04+00:00", "weight_lbs": 10},
            {"pet_id": "b", "timestamp": "2026-06-01T11:00:00+00:00", "weight_lbs": 7},
        ])
        self.id = db.get_raw_weights()[0]["id"]

    def tearDown(self):
        if self.previous_path is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = self.previous_path
        get_settings.cache_clear()
        self.tmp.cleanup()

    def snapshot(self):
        with db.connect() as conn:
            return [list(map(tuple, conn.execute(f"SELECT * FROM {table} ORDER BY timestamp")))
                    for table in ("activities", "weight_readings")]


class AssignmentTest(AssignmentFixture):
    def test_assignment_unassigned_undo_and_preservation(self):
        original = self.snapshot()
        self.assertEqual(db.get_raw_weights()[0]["pet_id"], "a")
        row = db.set_weigh_in_assignment(self.id, "b")
        self.assertEqual(row["pet_id"], "b")
        self.assertTrue(row["assignment_overridden"])
        curated = db.get_weights(pet_id="b")[0]
        self.assertEqual(curated["original_pet_id"], "a")
        self.assertEqual(curated["weight_lbs"], 10)
        row = db.set_weigh_in_assignment(self.id, None)
        self.assertIsNone(row["pet_id"])
        self.assertTrue(row["assignment_overridden"])
        self.assertEqual(db.get_raw_weights(pet_id="a"), [])
        self.assertEqual(db.get_weights(pet_id="a"), [])
        self.assertEqual(db.get_stats(pet_id="a")["weight"]["count"], 0)
        self.assertIsNone(db.get_weights()[0]["pet_id"])
        row = db.set_weigh_in_assignment(self.id, None, undo=True)
        self.assertEqual(row["pet_id"], "a")
        self.assertFalse(row["assignment_overridden"])
        self.assertEqual(self.snapshot(), original)

    def test_effective_identity_in_consumers_invalid_and_recollection(self):
        db.set_weigh_in_assignment(self.id, "b")
        self.assertEqual(db.get_raw_weights(pet_id="a"), [])
        self.assertEqual(len(db.get_raw_weights(pet_id="b")), 1)
        self.assertEqual(db.get_stats(pet_id="a")["weight"]["count"], 0)
        self.assertEqual(db.get_stats(pet_id="b")["weight"]["count"], 2)
        feed = next(r for r in db.get_activities() if r["id"] == self.id)
        self.assertEqual(feed["pet_id"], "b")
        self.assertEqual(db.get_visit_durations()["samples"][0][2], "b")
        self.assertEqual(db.get_visit_durations(pet_id="a").get("samples", []), [])
        self.assertEqual(len(db.get_visit_durations(pet_id="b")["samples"]), 1)
        self.assertEqual(next(p for p in db.get_pets() if p["id"] == "b")["first_seen"],
                         "2026-06-01T10:00:00+00:00")
        updated = db.set_weigh_in_invalid(self.id, True)
        self.assertTrue(updated["invalid"])
        self.assertEqual(updated["pet_id"], "b")
        self.assertEqual(db.get_stats(pet_id="b")["weight"]["count"], 1)
        self.assertEqual(len(db.get_raw_weights(pet_id="b")), 1)
        db.init_db()
        db.upsert_activities([{
            "robot_id": "lr", "timestamp": "2026-06-01T10:00:00+00:00",
            "action": "Pet Weight Recorded: 10 lbs", "weight_lbs": 10,
        }])
        db.upsert_weight_readings([{
            "pet_id": "a", "timestamp": "2026-06-01T10:00:04+00:00", "weight_lbs": 10,
        }])
        self.assertEqual(db.get_raw_weights()[0]["pet_id"], "b")
        self.assertTrue(db.get_raw_weights()[0]["invalid"])

    def test_assignment_before_curated_history_and_later_twin(self):
        db.upsert_activities([{
            "robot_id": "lr",
            "timestamp": "2025-01-01T10:00:00+00:00", "action": "Pet Weight Recorded: 10 lbs",
            "weight_lbs": 10,
        }])
        old = db.get_raw_weights()[0]
        self.assertIsNone(old["pet_id"])
        db.set_weigh_in_assignment(old["id"], "b")
        db.upsert_weight_readings([{
            "pet_id": "a", "timestamp": "2025-01-01T10:00:04+00:00", "weight_lbs": 10,
        }])
        self.assertEqual(db.get_weights()[0]["pet_id"], "b")
        db.set_weigh_in_assignment(old["id"], None, undo=True)
        self.assertEqual(db.get_weights()[0]["pet_id"], "a")

    def test_correction_does_not_retrain_guesses_outside_period(self):
        db.upsert_activities([{
            "robot_id": "lr", "timestamp": "2026-07-01T10:00:00+00:00",
            "action": "Pet Weight Recorded: 10 lbs", "weight_lbs": 10,
        }])
        self.assertEqual(db.get_raw_weights()[-1]["pet_id"], "a")
        db.set_weigh_in_assignment(self.id, "b")
        self.assertEqual(db.get_raw_weights()[-1]["pet_id"], "a")
        self.assertEqual(db.get_raw_weights()[0]["automatic_pet_id"], "a")

    def test_curated_correction_only_follows_nearest_raw_twin(self):
        db.upsert_activities([{
            "robot_id": "other", "timestamp": "2026-06-01T10:01:00+00:00",
            "action": "Pet Weight Recorded: 10 lbs", "weight_lbs": 10,
        }])
        db.upsert_weight_readings([{
            "pet_id": "a", "timestamp": "2026-06-01T10:01:04+00:00", "weight_lbs": 10,
        }])
        db.set_weigh_in_assignment(self.id, "b")
        self.assertEqual([r["pet_id"] for r in db.get_weights()], ["b", "a", "b"])
        self.assertEqual([r["pet_id"] for r in db.get_raw_weights()], ["b", "a"])

    def test_bulk_inclusive_bounds_preview_and_undo(self):
        for ts, weight, robot in [
            ("2026-05-31T23:59:59+00:00", 8, "lr"),
            ("2026-06-01T00:00:00+00:00", 7, "lr"),
            ("2026-06-02T23:59:59.999999+00:00", 10, "other"),
            ("2026-06-03T00:00:00+00:00", 8, "lr"),
            ("2026-06-01T14:00:00+00:00", 6.99, "lr"),
            ("2026-06-01T15:00:00+00:00", 10.01, "lr"),
        ]:
            db.upsert_activities([{"timestamp": ts, "weight_lbs": weight, "robot_id": robot,
                                   "action": f"Pet Weight Recorded: {weight} lbs"}])
        db.set_weigh_in_invalid(self.id, True)
        original = self.snapshot()
        args = ("2026-06-01", "2026-06-02", 7, 10, "b")
        preview = db.bulk_weigh_in_assignment(*args)
        self.assertEqual(preview["count"], 3)
        self.assertFalse(any(r["assignment_overridden"] for r in db.get_raw_weights()))
        applied = db.bulk_weigh_in_assignment(*args, preview_token=preview["preview_token"])
        self.assertTrue(applied["applied"])
        assigned = [r for r in db.get_raw_weights() if r["assignment_overridden"]]
        self.assertEqual(len(assigned), 3)
        self.assertTrue(all(r["pet_id"] == "b" for r in assigned))
        self.assertTrue(next(r for r in assigned if r["id"] == self.id)["invalid"])
        preview = db.bulk_weigh_in_assignment(*args, undo=True)
        expected = {r["id"]: r["proposed_pet_id"] for r in preview["readings"]}
        db.bulk_weigh_in_assignment(*args, undo=True, preview_token=preview["preview_token"])
        self.assertEqual({r["id"]: r["pet_id"] for r in db.get_raw_weights() if r["id"] in expected},
                         expected)
        self.assertFalse(any(r["assignment_overridden"] for r in db.get_raw_weights()))
        self.assertEqual(self.snapshot(), original)

    def test_stale_preview_rejected_atomically(self):
        args = ("2026-06-01", "2026-06-01", 7, 10, "b")
        preview = db.bulk_weigh_in_assignment(*args)
        db.set_weigh_in_assignment(self.id, None)
        with self.assertRaises(db.AssignmentPreviewChanged):
            db.bulk_weigh_in_assignment(*args, preview_token=preview["preview_token"])
        self.assertIsNone(db.get_raw_weights()[0]["pet_id"])
        preview = db.bulk_weigh_in_assignment(*args)
        db.upsert_activities([{"robot_id": "lr", "timestamp": "2026-06-01T14:00:00+00:00", "weight_lbs": 8,
                               "action": "Pet Weight Recorded: 8 lbs"}])
        with self.assertRaises(db.AssignmentPreviewChanged):
            db.bulk_weigh_in_assignment(*args, preview_token=preview["preview_token"])
        self.assertFalse(db.get_raw_weights()[-1]["assignment_overridden"])

    def test_rejects_unknown_pet_and_non_weighins(self):
        with self.assertRaises(ValueError):
            db.set_weigh_in_assignment(self.id, "missing")
        self.assertIsNone(db.set_weigh_in_assignment(9999, "a"))
        with db.connect() as conn:
            event_id = conn.execute("SELECT id FROM activities WHERE weight_lbs IS NULL").fetchone()[0]
        self.assertIsNone(db.set_weigh_in_assignment(event_id, "a"))
        for args in [
            ("2026-06-02", "2026-06-01", 7, 10, "a"),
            ("2026-06-01", "2026-06-02", 10, 7, "a"),
            ("2026-06-01", "2026-06-02", float("nan"), 10, "a"),
        ]:
            with self.assertRaises(ValueError):
                db.bulk_weigh_in_assignment(*args)

    def test_http_assignment_validation_and_preview_guard(self):
        from fastapi.testclient import TestClient
        from catdash.main import app

        client = TestClient(app)  # No lifespan: never collect or contact Whisker.
        url = f"/api/weigh-ins/{self.id}/assignment"
        self.assertEqual(client.post(url, json={}).status_code, 422)
        self.assertEqual(client.post(url, json={"pet_id": 12}).status_code, 422)
        self.assertEqual(client.post(url, json={"pet_id": "missing"}).status_code, 400)
        self.assertEqual(client.post("/api/weigh-ins/9999/assignment",
                                     json={"pet_id": "b"}).status_code, 404)
        self.assertIsNone(client.post(url, json={"pet_id": None}).json()["weigh_in"]["pet_id"])
        self.assertTrue(db.get_raw_weights()[0]["assignment_overridden"])
        self.assertEqual(client.post(url, json={"pet_id": None, "undo": True}).json()
                         ["weigh_in"]["pet_id"], "a")
        body = {"start": "2026-06-01", "end": "2026-06-01",
                "min_weight": 7, "max_weight": 10, "pet_id": "b"}
        apply_url = "/api/weigh-in-assignments/apply"
        self.assertEqual(client.post(apply_url, json=body).status_code, 400)
        preview = client.post("/api/weigh-in-assignments/preview", json=body).json()
        self.assertEqual(preview["count"], 1)
        body["preview_token"] = preview["preview_token"]
        self.assertTrue(client.post(apply_url, json=body).json()["applied"])
        self.assertEqual(client.post(apply_url, json=body).status_code, 409)
        client.close()
