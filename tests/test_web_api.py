import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from operation_store import load_operations
from web_api import app


class WebApiTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.store = Path(directory) / "operations.sqlite3"
        self.enterContext(patch("operation_store.STATE_FILE", self.store))
        self.enterContext(patch.dict(os.environ, {"GOOGLE_API_KEY": "", "RESQ_ALLOW_KEY_SAVE": "0"}))
        self.client = self.enterContext(TestClient(app))

    def test_preview_resolves_pin_without_saving_or_mutating_operation_state(self):
        snapshot = self.client.get("/api/operations")
        self.assertEqual(snapshot.status_code, 200)
        self.assertEqual(snapshot.headers["Cache-Control"], "no-store")
        self.assertEqual(snapshot.json()["revision"], 0)
        self.assertEqual(len(snapshot.json()["incidents"]), 3)

        preview = self.client.post("/api/reports/preview", json={
            "report": "الحقونا، في حريقة وفيه تلاتة محاصرين واتنين اتعوروا",
            "pin": [30.06, 31.31],
        })
        self.assertEqual(preview.status_code, 200)
        draft = preview.json()
        self.assertEqual((draft["lat"], draft["lon"]), (30.06, 31.31))
        self.assertEqual((draft["injured"], draft["trapped"], draft["priority"]), (2, 3, "Critical"))
        self.assertEqual(self.client.get("/api/operations").json()["revision"], 0)
        self.assertFalse(self.store.exists())

    def test_reviewed_report_persists_and_stale_mutation_cannot_duplicate_it(self):
        report = {
            "report": "في حريقة بالمعادي",
            "location": "المعادي",
            "type": "Fire",
            "injured": 4,
            "trapped": 0,
            "deaths": None,
            "revision": 0,
        }
        response = self.client.post("/api/reports", json=report)
        self.assertEqual(response.status_code, 201)
        snapshot = response.json()
        self.assertEqual(snapshot["revision"], 1)
        case = snapshot["incidents"][-1]
        self.assertEqual((case["id"], case["injured"], case["deaths_unconfirmed"]), ("INC-004", 4, True))
        plan = next(item for item in snapshot["plan"] if item["incident_id"] == case["id"])
        self.assertTrue(plan["assignments"])
        self.assertFalse(snapshot["audit"]["conflicts"])

        stale = self.client.post("/api/reports", json=report)
        self.assertEqual(stale.status_code, 409)
        self.assertIsInstance(stale.json()["detail"], str)
        self.assertEqual(self.client.get("/api/operations").json(), snapshot)
        revision, stored = load_operations()
        self.assertEqual((revision, stored["next_id"], stored["plan_revision"]), (1, 5, 1))
        self.assertEqual(stored["result"]["plan"], snapshot["plan"])

    def test_supervisor_can_reject_but_cannot_approve_unresolved_plan(self):
        saved = self.client.post("/api/reports", json={"report": "في حريقة", "revision": 0})
        self.assertEqual(saved.status_code, 201)

        blocked = self.client.post("/api/decision", json={"decision": "approve", "revision": 1})
        self.assertEqual(blocked.status_code, 422)
        self.assertEqual(load_operations()[0], 1)

        rejected = self.client.post("/api/decision", json={
            "decision": "reject", "note": "الموقع محتاج تأكيد", "revision": 1,
        })
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(rejected.json()["revision"], 2)
        self.assertIn("مرفوضة", rejected.json()["decision"])
        self.assertIn("الموقع محتاج تأكيد", rejected.json()["logs"][-1]["event"])

    def test_can_approve_seed_plan_and_rejects_wrong_revision(self):
        approved = self.client.post("/api/decision", json={
            "decision": "approve", "revision": 0,
        })
        self.assertEqual(approved.status_code, 200)
        self.assertIn("معتمدة", approved.json()["decision"])
        stale = self.client.post("/api/decision", json={"decision": "reject", "revision": 0})
        self.assertEqual(stale.status_code, 409)

    def test_validation_returns_safe_errors_without_saving(self):
        self.assertEqual(self.client.post("/api/reports/preview", json={"report": "  "}).status_code, 422)
        self.assertEqual(self.client.post("/api/reports/preview", json={
            "report": "في حريقة", "pin": [0, 0],
        }).status_code, 422)
        rejected = self.client.post("/api/reports", json={"report": "في حريقة", "revision": 0, "injured": -1})
        self.assertEqual(rejected.status_code, 422)
        self.assertIsInstance(rejected.json()["detail"], str)
        self.assertFalse(self.store.exists())

    def test_does_not_accept_cross_origin_form_body(self):
        response = self.client.post(
            "/api/decision",
            headers={"content-type": "text/plain", "origin": "https://outside.example"},
            content='{"decision":"approve","revision":0}',
        )
        self.assertEqual(response.status_code, 415)
        self.assertFalse(self.store.exists())

    def test_assignment_replacement_is_audited_and_persists(self):
        snapshot = self.client.get("/api/operations").json()
        assigned = {item["unit_id"] for plan in snapshot["plan"] for item in plan["assignments"]}
        plan, assignment, replacement = next(
            (plan, assignment, unit)
            for plan in snapshot["plan"]
            for assignment in plan["assignments"]
            for unit in snapshot["units"]
            if unit["kind"] == assignment["kind"] and unit["id"] not in assigned
        )
        response = self.client.post("/api/assignments", json={
            "incident_id": plan["incident_id"], "unit_id": assignment["unit_id"],
            "replacement_id": replacement["id"], "revision": 0,
        })
        self.assertEqual(response.status_code, 200)
        updated = response.json()
        self.assertTrue(updated["audit"]["passed"])
        changed = next(item for item in updated["plan"] if item["incident_id"] == plan["incident_id"])
        self.assertIn(replacement["id"], {item["unit_id"] for item in changed["assignments"]})
        self.assertEqual(updated["logs"][-1]["mode"], "Human edit")
