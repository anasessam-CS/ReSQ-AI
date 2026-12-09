import os
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
REPORT_PIN = (30.119781, 31.349229)
REVIEW_PIN = (30.072031, 31.213014)


class ReportMapPinTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "GOOGLE_API_KEY": "",
            "GOOGLE_MAPS_EMBED_KEY": "",
            "RESQ_ALLOW_KEY_SAVE": "0",
            "RESQ_PERSIST_STATE": "0",
        }))
        self.pending_pin = None
        self.enterContext(patch("streamlit_folium.st_folium", side_effect=self.emit_map_click))
        self.app = AppTest.from_file(APP_PATH).run()

    def emit_map_click(self, *args, key=None, on_change=None, **kwargs):
        if on_change and self.pending_pin and key.startswith(f"{self.pending_pin[0]}_map_"):
            _, (lat, lon) = self.pending_pin
            self.pending_pin = None
            st.session_state[key] = {"last_clicked": {"lat": lat, "lng": lon}}
            on_change()
        return {}

    def click(self, label, key=None):
        button = self.app.button(key=key) if key else next(b for b in self.app.button if b.label == label)
        button.click().run()
        self.assertFalse(self.app.exception)

    def click_map(self, name, pin):
        self.pending_pin = (name, pin)
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertIsNone(self.pending_pin)

    def enter_report(self, pin):
        self.app.text_area(key="report_text").set_value("في حريقة وفيه اتنين مصابين جنب المحطة")
        self.app.text_input(key="report_location").set_value("مصر الجديدة")
        self.click_map("report", pin)
        self.click("حلّل البلاغ")

    def test_exact_pin_survives_review_reanalysis_and_replanning(self):
        self.enter_report(REPORT_PIN)
        draft = self.app.session_state.draft
        self.assertEqual((draft["lat"], draft["lon"]), REPORT_PIN)
        self.assertEqual(draft["location"], "مصر الجديدة")
        self.assertFalse(any("رابط" in field.label for field in self.app.text_input))

        self.click("سجّل البلاغ وحدّث الخطة")
        incident = self.app.session_state.incidents[-1]
        self.assertEqual(incident["map_pin"], REPORT_PIN)
        self.assertEqual((incident["lat"], incident["lon"]), REPORT_PIN)
        self.assertIsNone(self.app.session_state.report_picker_state["pin"])
        self.assertTrue(any("destination=30.119781%2C31.349229" in el.value for el in self.app.markdown))

        self.click("إعادة تحليل نص البلاغ", key=f"reanalyze_case_{incident['id']}")
        self.assertEqual((self.app.session_state.draft["lat"], self.app.session_state.draft["lon"]), REPORT_PIN)
        self.click("سجّل البلاغ وحدّث الخطة")
        self.click("إعادة التخطيط")
        self.assertEqual(self.app.session_state.incidents[-1]["map_pin"], REPORT_PIN)

    def test_review_can_replace_selected_pin_by_clicking_map(self):
        self.enter_report(REPORT_PIN)
        self.app.toggle(key=f"review_map_open_{self.app.session_state.draft_revision}").set_value(True).run()
        self.click_map("review", REVIEW_PIN)
        self.assertEqual(self.app.session_state.report_picker_state["pin"], REPORT_PIN)
        self.click("سجّل البلاغ وحدّث الخطة")
        case = self.app.session_state.incidents[-1]
        self.assertEqual((case["lat"], case["lon"]), REVIEW_PIN)

    def test_clear_allows_a_new_click_at_same_position(self):
        self.click_map("report", REPORT_PIN)
        self.click("امسح الدبوس", key="report_clear_pin")
        self.assertIsNone(self.app.session_state.report_picker_state["pin"])
        self.assertEqual(self.app.session_state.report_picker_state["reset"], 1)
        self.click_map("report", REPORT_PIN)
        self.assertEqual(self.app.session_state.report_picker_state["pin"], REPORT_PIN)

    def test_out_of_scope_pin_prompts_for_correction_without_saving(self):
        self.enter_report((31.2082, 29.9060))
        self.assertTrue(any("خارج نطاق" in warning.value for warning in self.app.warning))
        self.assertEqual(len(self.app.session_state.incidents), 3)
        self.assertFalse(any(button.label == "سجّل البلاغ وحدّث الخطة" for button in self.app.button))
