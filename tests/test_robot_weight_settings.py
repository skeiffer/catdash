"""Box calibration affects displayed weights, never measurements or identity."""

from test_weigh_in_assignments import AssignmentFixture
from catdash import db


class RobotWeightSettingsTest(AssignmentFixture):
    def setUp(self):
        super().setUp()
        db.upsert_litter_robots([{"id": "lr", "name": "Box"}, {"id": "other", "name": "Other"}])

    def test_defaults_offset_omission_and_preservation(self):
        original = self.snapshot()
        row = db.get_raw_weights()[0]
        self.assertEqual(row["weight_lbs"], row["display_weight_lbs"])
        self.assertFalse(row["weight_omitted"])
        db.set_weigh_in_assignment(self.id, "b")
        self.assertTrue(db.set_litter_robot_weight_settings("lr", False, .4))
        raw = db.get_raw_weights()[0]
        self.assertEqual((raw["weight_lbs"], raw["display_weight_lbs"]), (10, 10.4))
        self.assertTrue(raw["weight_omitted"])
        self.assertEqual(raw["pet_id"], "b")
        twin = db.get_weights()[0]
        self.assertEqual(twin["robot_id"], "lr")
        self.assertTrue(twin["weight_omitted"])
        self.assertEqual(twin["display_weight_lbs"], 10.4)
        self.assertEqual(db.get_stats(pet_id="b")["weight"]["count"], 1)
        self.assertEqual(len(db.get_raw_weights(pet_id="b")), 1)
        self.assertEqual(len(db.get_visit_durations(pet_id="b")["samples"]), 1)
        self.assertEqual(sum(r["weighins"] for r in db.get_usage()), 1)
        self.assertEqual(next(r for r in db.get_activities() if r["id"] == self.id)["display_weight_lbs"], 10.4)
        db.set_litter_robot_weight_settings("lr", True, -.2)
        self.assertAlmostEqual(db.get_stats(pet_id="b")["weight"]["max"], 9.8)
        self.assertEqual(self.snapshot(), original)
        db.upsert_litter_robots([{"id": "lr", "name": "Renamed"}])
        db.init_db()
        self.assertEqual(db.get_litter_robots()[0]["weight_offset_lbs"], -.2)
        db.set_litter_robot_weight_settings("lr", True, 0)
        self.assertEqual(db.get_weights()[0]["display_weight_lbs"], 10)

    def test_ambiguous_and_missing_curated_source_unchanged(self):
        db.upsert_activities([{
            "robot_id": "other", "timestamp": "2026-06-01T10:01:00+00:00",
            "action": "Pet Weight Recorded: 10 lbs", "weight_lbs": 10,
        }])
        db.set_litter_robot_weight_settings("lr", False, .4)
        db.set_litter_robot_weight_settings("other", False, -.4)
        curated = db.get_weights()
        self.assertTrue(all(r["robot_id"] is None for r in curated))
        self.assertTrue(all(not r["weight_omitted"] for r in curated))
        self.assertEqual([r["display_weight_lbs"] for r in curated], [10, 7])
        self.assertTrue(all(r["weight_omitted"] for r in db.get_raw_weights()))
        self.assertEqual(db.get_stats()["weight"]["count"], 2)

    def test_offset_does_not_change_bulk_measured_filter_or_guess(self):
        db.set_litter_robot_weight_settings("lr", False, 2)
        preview = db.bulk_weigh_in_assignment("2026-06-01", "2026-06-01", 10, 10, "b")
        self.assertEqual(preview["count"], 1)
        self.assertEqual(preview["readings"][0]["weight_lbs"], 10)
        self.assertEqual(preview["readings"][0]["display_weight_lbs"], 12)
        self.assertEqual(db.bulk_weigh_in_assignment("2026-06-01", "2026-06-01", 12, 12, "b")["count"], 0)
        self.assertEqual(db.get_raw_weights()[0]["automatic_pet_id"], "a")
        db.set_litter_robot_weight_settings("lr", True, 0)
        with self.assertRaises(db.AssignmentPreviewChanged):
            db.bulk_weigh_in_assignment("2026-06-01", "2026-06-01", 10, 10, "b",
                                       preview_token=preview["preview_token"])

    def test_settings_api_and_invalid_readings(self):
        from fastapi.testclient import TestClient
        from catdash.main import app

        client = TestClient(app)  # No lifespan or Whisker connections.
        url = "/api/litter-robots/lr/weight-settings"
        self.assertEqual(client.put(url, json={}).status_code, 422)
        self.assertEqual(client.put(url, json={"weight_enabled": "yes", "weight_offset_lbs": 0}).status_code, 422)
        self.assertEqual(client.put("/api/litter-robots/missing/weight-settings",
                                     json={"weight_enabled": True, "weight_offset_lbs": 0}).status_code, 404)
        self.assertEqual(client.put(url, json={"weight_enabled": True, "weight_offset_lbs": .3}).status_code, 200)
        db.set_weigh_in_invalid(self.id, True)
        self.assertTrue(db.get_raw_weights()[0]["invalid"])
        self.assertEqual(db.get_stats()["weight"]["count"], 1)
        self.assertEqual(len(db.get_raw_weights()), 1)
        with self.assertRaises(ValueError):
            db.set_litter_robot_weight_settings("lr", True, float("inf"))
        client.close()

    def test_legacy_robot_schema_migration_preserves_rows(self):
        with db.connect() as conn:
            conn.execute("DROP TABLE litter_robots")
            conn.execute("""CREATE TABLE litter_robots (
                id TEXT PRIMARY KEY, name TEXT, serial TEXT, setup_at TEXT, updated_at TEXT NOT NULL)""")
            conn.execute("INSERT INTO litter_robots VALUES ('lr', 'Old', NULL, NULL, 'x')")
        db.init_db()
        db.init_db()
        robot = db.get_litter_robots()[0]
        self.assertEqual(robot["name"], "Old")
        self.assertTrue(robot["weight_enabled"])
        self.assertEqual(robot["weight_offset_lbs"], 0)
