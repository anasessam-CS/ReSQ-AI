import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from operation_store import StateConflict, load_operations, save_operations
from resq_engine import local_intake, risk_score


class OperationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("operation_store.STATE_FILE", Path(folder) / "operations.sqlite3"))

    def test_saved_report_reappears_in_fresh_session(self):
        path = Path(__file__).resolve().parents[1] / "app.py"
        with patch.dict(os.environ, {"RESQ_PERSIST_STATE": "1", "GOOGLE_API_KEY": "", "RESQ_ALLOW_KEY_SAVE": "0"}):
            app = AppTest.from_file(path).run()
            app.text_area(key="report_text").set_value("في حريقة في المعادي وفيه كتير وفيات وإصابات")
            next(b for b in app.button if b.label == "حلّل البلاغ").click().run()
            self.assertEqual(app.session_state.draft["priority"], "Critical")
            self.assertIsNone(app.number_input(key="review_injured_1").value)
            next(b for b in app.button if b.label == "سجّل البلاغ وحدّث الخطة").click().run()
            self.assertFalse(app.exception)
            fresh = AppTest.from_file(path).run()
            self.assertEqual(fresh.session_state.incidents[-1]["id"], "INC-004")
            self.assertEqual(fresh.session_state.incidents[-1]["priority"], "Critical")
            self.assertEqual(fresh.session_state.next_id, 5)
            self.assertIn("INC-004", fresh.session_state.logs[-1]["event"])

    def test_stale_tab_cannot_overwrite_saved_state(self):
        self.assertEqual(save_operations(0, {"logs": ["first"]}), 1)
        with self.assertRaises(StateConflict):
            save_operations(0, {"logs": ["stale"]})
        self.assertEqual(load_operations(), (1, {"logs": ["first"]}))

    def test_many_casualties_are_critical_without_a_guessed_count(self):
        for report in ("حريقة فيها كتير وفيات وإصابات", "اصابات ووفيات كتير", "حادثة فيها إصابات كتيرة"):
            with self.subTest(report=report):
                incident = local_intake(report)
                self.assertTrue(incident["injured_unconfirmed"])
                self.assertEqual(incident["injured"], 0)
                self.assertEqual(risk_score({"report": report, **incident})[1], "Critical")
        for report in ("حادثة بسيطة ومفيش وفيات كتير", "حادثة ومفيش إصابات أو وفيات كتير"):
            self.assertNotEqual(risk_score({"report": report, **local_intake(report)})[1], "Critical")
