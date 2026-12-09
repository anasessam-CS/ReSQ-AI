import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class GeminiKeyStoreTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.key_file = Path(workspace) / ".resq-local" / "gemini-key"
        self.enterContext(patch("gemini_key_store.KEY_FILE", self.key_file))
        self.enterContext(patch.dict(os.environ, {"GOOGLE_API_KEY": "", "RESQ_ALLOW_KEY_SAVE": "1"}))

    def click(self, app, label):
        next(button for button in app.button if button.label == label).click().run()
        self.assertFalse(app.exception)

    def test_save_reuses_key_in_new_session_and_can_be_replaced_or_removed(self):
        app = AppTest.from_file(APP_PATH).run()
        app.text_input(key="api_key").set_value("first-test-key")
        self.click(app, "احفظ مفتاح Gemini")
        self.assertEqual(app.text_input(key="api_key").value, "")
        self.assertEqual(self.key_file.read_text(encoding="utf-8"), "first-test-key")
        if os.name != "nt":
            self.assertEqual(self.key_file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.key_file.parent.stat().st_mode & 0o777, 0o700)

        fresh = AppTest.from_file(APP_PATH).run()
        self.assertEqual(fresh.text_input(key="api_key").value, "")
        self.assertTrue(any("المفتاح محفوظ" in element.value for element in fresh.success))
        fresh.text_area(key="report_text").set_value("حريق في المعادي")
        with patch("resq_engine.gemini_extract", side_effect=TimeoutError) as extract:
            self.click(fresh, "حلّل البلاغ")
        self.assertEqual(extract.call_args.args[1], "first-test-key")

        fresh.text_input(key="api_key").set_value("replacement-test-key")
        self.click(fresh, "حدّث مفتاح Gemini")
        self.assertEqual(self.key_file.read_text(encoding="utf-8"), "replacement-test-key")
        self.click(fresh, "امسح المفتاح المحفوظ")
        self.assertFalse(self.key_file.exists())
        self.assertEqual(fresh.text_input(key="api_key").value, "")

    def test_shared_installation_keeps_key_entry_temporary(self):
        self.key_file.parent.mkdir()
        self.key_file.write_text("private-test-key", encoding="utf-8")
        with patch.dict(os.environ, {"RESQ_ALLOW_KEY_SAVE": "0"}):
            app = AppTest.from_file(APP_PATH).run()
            self.assertNotIn("احفظ مفتاح Gemini", [button.label for button in app.button])
            app.text_area(key="report_text").set_value("حريق في المعادي")
            with patch("resq_engine.gemini_extract") as extract:
                self.click(app, "حلّل البلاغ")
            extract.assert_not_called()

    def test_configured_key_is_used_without_rendering_it(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "configured-test-key"}):
            app = AppTest.from_file(APP_PATH).run()
            self.assertNotIn("api_key", [field.key for field in app.text_input])
            app.text_area(key="report_text").set_value("حريق في المعادي")
            with patch("resq_engine.gemini_extract", side_effect=TimeoutError) as extract:
                self.click(app, "حلّل البلاغ")
            self.assertEqual(extract.call_args.args[1], "configured-test-key")
