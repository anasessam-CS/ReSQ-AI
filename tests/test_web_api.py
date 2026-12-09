import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from operation_store import load_operations, save_operations
from resq_engine import INITIAL_HOSPITALS, INITIAL_UNITS, ResQOrchestrator, demo_incidents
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

    def test_older_store_get_expands_fleet_without_altering_plan_or_decision(self):
        units = [dict(unit) for unit in INITIAL_UNITS[:8]]
        units[0]["status"] = "Unavailable"
        hospitals = INITIAL_HOSPITALS[:3]
        result = ResQOrchestrator().run(demo_incidents(), units, hospitals)
        save_operations(0, {
            "result": result, "incidents": result["incidents"], "units": units, "hospitals": hospitals,
            "next_id": 4, "plan_revision": 1, "decision": "معتمدة داخل المحاكاة", "logs": [],
        })

        snapshot = self.client.get("/api/operations").json()
        self.assertEqual(len(snapshot["units"]), len(INITIAL_UNITS))
        self.assertEqual(len(snapshot["hospitals"]), len(INITIAL_HOSPITALS))
        self.assertEqual(snapshot["plan"], result["plan"])
        self.assertIn("معتمدة", snapshot["decision"])
        self.assertEqual(snapshot["units"][0]["status"], "Unavailable")
        revision, saved = load_operations()
        self.assertEqual(revision, 1)
        self.assertEqual(len(saved["units"]), 8)

        updated = self.client.post("/api/reports", json={"report": "في حريقة في المعادي", "revision": 1})
        self.assertEqual(updated.status_code, 201)
        self.assertEqual(len(load_operations()[1]["units"]), len(INITIAL_UNITS))
        self.assertEqual(load_operations()[1]["units"][0]["status"], "Unavailable")

    def test_unit_feedback_updates_supervisor_log_and_keeps_assignment(self):
        operations = self.client.get("/api/operations").json()
        plan = next(plan for plan in operations["plan"] if plan["assignments"])
        unit_id = plan["assignments"][0]["unit_id"]
        resource = f"/api/units/{unit_id}"
        proposed = self.client.get(resource).json()
        self.assertEqual(proposed["assignments"][0]["plan_status"], "Proposed")
        self.assertEqual(proposed["assignments"][0]["incident"]["id"], plan["incident_id"])
        self.assertEqual(proposed["field_reports"], [])

        self.assertEqual(self.client.post("/api/decision", json={"decision": "approve", "revision": 0}).status_code, 200)
        feedback = {
            "incident_id": plan["incident_id"], "status": "on_scene", "note": "وصلنا إلى الموقع",
            "support_requested": True, "support_note": "فريق إضافي", "revision": 1,
        }
        incomplete = self.client.post(f"{resource}/feedback", json={**feedback, "support_note": " "})
        self.assertEqual(incomplete.status_code, 422)
        sent = self.client.post(f"{resource}/feedback", json=feedback)
        self.assertEqual(sent.status_code, 201)
        self.assertEqual(sent.json()["revision"], 2)
        self.assertEqual(sent.json()["assignments"][0]["plan_status"], "Approved")
        report = sent.json()["field_reports"][0]
        self.assertEqual((report["status"], report["support_note"]), ("on_scene", "فريق إضافي"))
        snapshot = self.client.get("/api/operations").json()
        self.assertEqual(snapshot["field_reports"], [report])
        self.assertEqual(snapshot["plan"], operations["plan"])
        self.assertIn("طلب دعم", snapshot["logs"][-1]["event"])

        stale = self.client.post(f"{resource}/feedback", json=feedback)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.client.get(resource).json()["field_reports"], [report])

    def test_hospital_can_report_on_referral_but_cannot_use_vehicle_status(self):
        operations = self.client.get("/api/operations").json()
        plan = next(plan for plan in operations["plan"] if plan["hospital"])
        hospital_id = plan["hospital"]["id"]
        resource = f"/api/units/{hospital_id}"
        result = self.client.get(resource).json()
        self.assertEqual(result["unit"]["kind"], "Hospital")
        assignment = next(item for item in result["assignments"] if item["incident"]["id"] == plan["incident_id"])
        self.assertEqual(assignment["beds_reserved"], plan["hospital"]["beds_reserved"])

        feedback = {"incident_id": plan["incident_id"], "status": "on_scene"}
        self.assertEqual(self.client.post(f"{resource}/feedback", json=feedback).status_code, 422)
        feedback["status"] = "received"
        sent = self.client.post(f"{resource}/feedback", json=feedback)
        self.assertEqual(sent.status_code, 201)
        self.assertEqual(sent.json()["field_reports"][0]["status"], "received")

    def test_feedback_requires_matching_active_resource_assignment(self):
        operations = self.client.get("/api/operations").json()
        plan = next(plan for plan in operations["plan"] if plan["assignments"])
        other_plan = next(other for other in operations["plan"] if other["incident_id"] != plan["incident_id"])
        resource = f"/api/units/{plan['assignments'][0]['unit_id']}"
        self.assertEqual(self.client.get("/api/units/UNKNOWN").status_code, 404)
        feedback = {"incident_id": other_plan["incident_id"], "status": "on_scene"}
        self.assertEqual(self.client.post(f"{resource}/feedback", json=feedback).status_code, 409)
        self.assertEqual(self.client.post("/api/decision", json={"decision": "reject", "revision": 0}).status_code, 200)
        self.assertEqual(self.client.get(resource).json()["assignments"][0]["plan_status"], "Rejected")
        feedback["incident_id"] = plan["incident_id"]
        self.assertEqual(self.client.post(f"{resource}/feedback", json=feedback).status_code, 409)
        self.assertEqual(self.client.get("/api/operations").json()["field_reports"], [])

    def test_registration_key_replays_receipt_without_overwriting_other_reports(self):
        payload = {"report": "حريق في المعادي", "revision": 0, "idempotency_key": "test-request-key-001"}
        saved = self.client.post("/api/reports", json=payload)
        self.assertEqual(saved.status_code, 201)
        self.assertEqual(saved.json()["saved_incident_id"], "INC-004")
        another = self.client.post("/api/reports", json={**payload, "idempotency_key": "test-request-key-002"})
        self.assertEqual(another.status_code, 201)
        replay = self.client.post("/api/reports", json=payload)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["saved_incident_id"], "INC-004")
        self.assertEqual(replay.json()["revision"], 2)
        self.assertEqual(len(replay.json()["incidents"]), 5)
        self.assertEqual(self.client.post("/api/reports", json={**payload, "report": "حادث في الدقي"}).status_code, 409)

    def test_support_decision_reaches_crew_and_retains_reinforcement_after_replan(self):
        operations = self.client.get("/api/operations").json()
        plan = next(item for item in operations["plan"] if item["assignments"])
        requester = plan["assignments"][0]["unit_id"]
        assigned = {unit["unit_id"] for item in operations["plan"] for unit in item["assignments"]}
        support = next(unit["id"] for unit in operations["units"] if unit["id"] not in assigned and unit["kind"] == "Ambulance")
        sent = self.client.post(f"/api/units/{requester}/feedback", json={
            "incident_id": plan["incident_id"], "status": "on_scene",
            "support_requested": True, "support_note": "إسعاف إضافي", "revision": 0,
        })
        self.assertEqual(sent.status_code, 201)
        request_id = sent.json()["field_reports"][0]["id"]
        route = f"/api/support/{request_id}/decision"
        approval = {"decision": "approve", "note": "اتأكد الاحتياج", "unit_id": requester, "revision": 1}
        self.assertEqual(self.client.post(route, json=approval).status_code, 422)
        approval["unit_id"] = support
        result = self.client.post(route, json=approval)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.post(route, json={**approval, "revision": 2}).status_code, 409)
        crew = self.client.get(f"/api/units/{requester}").json()
        self.assertEqual(crew["field_reports"][0]["support_response"]["unit_id"], support)
        self.assertEqual(crew["field_reports"][0]["support_response"]["note"], "اتأكد الاحتياج")
        replanned = self.client.post("/api/reports", json={"report": "حريق في المعادي", "revision": 2}).json()
        target_plan = next(item for item in replanned["plan"] if item["incident_id"] == plan["incident_id"])
        self.assertTrue(any(item.get("support_request_id") == request_id and item["unit_id"] == support
                            for item in target_plan["assignments"]))
        self.assertTrue(replanned["audit"]["passed"])

    def test_reject_support_records_reason_without_allocating(self):
        operations = self.client.get("/api/operations").json()
        plan = next(item for item in operations["plan"] if item["assignments"])
        requester = plan["assignments"][0]["unit_id"]
        sent = self.client.post(f"/api/units/{requester}/feedback", json={
            "incident_id": plan["incident_id"], "status": "on_scene",
            "support_requested": True, "support_note": "إسعاف إضافي", "revision": 0,
        }).json()
        request_id = sent["field_reports"][0]["id"]
        response = self.client.post(f"/api/support/{request_id}/decision", json={
            "decision": "reject", "note": "الوحدات الموجودة كافية", "revision": 1,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["plan"], operations["plan"])
        self.assertEqual(response.json()["field_reports"][0]["support_response"]["decision"], "reject")

    def test_agent_workflow_shows_five_run_steps_and_human_handoff(self):
        result = self.client.get("/api/operations").json()
        workflow = result["workflow"]
        self.assertEqual([step["id"] for step in workflow["steps"]], [
            "intake", "risk", "resource", "planner", "supervisor",
        ])
        self.assertTrue(all(step["input"] and step["output"] and step["summary"] for step in workflow["steps"]))
        self.assertTrue(all(step["duration_ms"] >= 0 for step in workflow["steps"]))
        self.assertTrue(all("details" not in step for step in workflow["steps"]))
        self.assertEqual(workflow["handoffs"][-1]["to"], "Human Supervisor")
        self.assertFalse(self.store.exists())
