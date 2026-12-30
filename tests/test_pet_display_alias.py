"""Local aliases affect labels only; collection owns original profile names."""

from test_weigh_in_assignments import AssignmentFixture
from catdash import db


class PetDisplayAliasTest(AssignmentFixture):
    def pet(self):
        return next(p for p in db.get_pets() if p["id"] == "a")

    def test_persistence_clear_and_identity_preservation(self):
        db.set_weigh_in_assignment(self.id, "b")
        original = self.snapshot()
        raw = db.get_raw_weights()
        curated = db.get_weights()
        self.assertTrue(db.set_pet_display_alias("a", "  Local label  "))
        self.assertEqual(self.pet()["name"], "Local label")
        self.assertEqual(self.pet()["original_name"], "A")
        self.assertEqual(self.pet()["display_alias"], "Local label")
        db.upsert_pets([{"id": "a", "name": "New Whisker label"}])
        db.init_db()
        self.assertEqual(self.pet()["name"], "Local label")
        self.assertEqual(self.pet()["original_name"], "New Whisker label")
        self.assertEqual(db.get_raw_weights(), raw)
        self.assertEqual(db.get_weights(), curated)
        self.assertEqual(self.snapshot(), original)
        self.assertTrue(db.set_pet_display_alias("a", None))
        self.assertEqual(self.pet()["name"], "New Whisker label")
        self.assertIsNone(self.pet()["display_alias"])
        db.set_pet_display_alias("a", "Another")
        db.set_pet_display_alias("a", "   ")
        self.assertEqual(self.pet()["name"], "New Whisker label")

    def test_api_validation_and_source_name(self):
        from fastapi.testclient import TestClient
        from catdash.main import app

        client = TestClient(app)  # No lifespan or collection.
        url = "/api/pets/a/display-alias"
        self.assertEqual(client.put(url, json={}).status_code, 422)
        self.assertEqual(client.put(url, json={"display_alias": 3}).status_code, 422)
        self.assertEqual(client.put(url, json={"display_alias": "x" * 65}).status_code, 400)
        self.assertEqual(client.put(url, json={"display_alias": "A\nB"}).status_code, 400)
        self.assertEqual(client.put("/api/pets/missing/display-alias",
                                     json={"display_alias": "Alias"}).status_code, 404)
        pet = client.put(url, json={"display_alias": "Alias"}).json()["pet"]
        self.assertEqual((pet["id"], pet["name"], pet["original_name"]), ("a", "Alias", "A"))
        self.assertEqual(client.get("/api/pets").json()[0]["name"], "Alias")
        self.assertEqual(client.put(url, json={"display_alias": ""}).json()["pet"]["name"], "A")
        client.close()

    def test_alias_migration_preserves_original_profiles(self):
        with db.connect() as conn:
            conn.execute("ALTER TABLE pets DROP COLUMN display_alias")
        db.init_db()
        db.init_db()
        self.assertEqual(self.pet()["name"], "A")
        self.assertIsNone(self.pet()["display_alias"])
