import os
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
REPORT_PIN = (30.119781, 31.349229)
REPORT_LINK = "https://www.google.com/maps/search/?api=1&query=30.119781%2C31.349229"


class ReportMapPinTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "GOOGLE_API_KEY": "",
            "GOOGLE_MAPS_EMBED_KEY": "",
            "RESQ_ALLOW_KEY_SAVE": "0",
        }))
        self.app = AppTest.from_file(APP_PATH).run()

    def click(self, label, key=None):
        button = self.app.button(key=key) if key else next(b for b in self.app.button if b.label == label)
        button.click().run()
        self.assertFalse(self.app.exception)

    def enter_report(self, link):
        self.app.text_area(key="report_text").set_value("في حريقة وفيه اتنين مصابين جنب المحطة")
        self.app.text_input(key="report_location").set_value("مصر الجديدة")
        self.app.text_input(key="report_maps_link").set_value(link)
        self.click("حلّل البلاغ")

    def test_exact_pin_survives_review_reanalysis_and_replanning(self):
        self.enter_report(REPORT_LINK)
        draft = self.app.session_state.draft
        self.assertEqual((draft["lat"], draft["lon"]), REPORT_PIN)
        self.assertEqual(draft["location"], "مصر الجديدة")
        preview = next(link for link in self.app.get("link_button") if link.proto.label == "راجع النقطة في Google Maps")
        self.assertEqual(parse_qs(urlsplit(preview.proto.url).query)["query"], ["30.119781,31.349229"])

        self.click("سجّل البلاغ وحدّث الخطة")
        incident = self.app.session_state.incidents[-1]
        self.assertEqual(incident["map_pin"], REPORT_PIN)
        self.assertEqual((incident["lat"], incident["lon"]), REPORT_PIN)
        self.assertTrue(any("destination=30.119781%2C31.349229" in el.value for el in self.app.markdown))

        self.click("إعادة تحليل نص البلاغ", key=f"reanalyze_case_{incident['id']}")
        self.assertEqual((self.app.session_state.draft["lat"], self.app.session_state.draft["lon"]), REPORT_PIN)
        self.click("سجّل البلاغ وحدّث الخطة")
        self.click("إعادة التخطيط")
        self.assertEqual(self.app.session_state.incidents[-1]["map_pin"], REPORT_PIN)

    def test_review_can_replace_selected_pin(self):
        self.enter_report(REPORT_LINK)
        edit = next(field for field in self.app.text_input if field.label == "رابط Google Maps للمراجعة")
        edit.set_value("https://www.google.com/maps?q=30.072031,31.213014")
        self.click("سجّل البلاغ وحدّث الخطة")
        case = self.app.session_state.incidents[-1]
        self.assertEqual((case["lat"], case["lon"]), (30.072031, 31.213014))

    def test_out_of_scope_pin_prompts_for_correction_without_saving(self):
        self.enter_report("https://www.google.com/maps?q=31.2082,29.9060")
        self.assertTrue(any("خارج نطاق محاكاة القاهرة" in error.value for error in self.app.error))
        self.assertEqual(len(self.app.session_state.incidents), 3)
        self.assertFalse(any(button.label == "سجّل البلاغ وحدّث الخطة" for button in self.app.button))
