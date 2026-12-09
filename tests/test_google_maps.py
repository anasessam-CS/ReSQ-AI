import os
import re
import unittest
from html import unescape
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from streamlit.testing.v1 import AppTest

from google_maps import google_maps_directions, google_maps_embed, google_maps_location


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class GoogleMapsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "GOOGLE_API_KEY": "",
            "GOOGLE_MAPS_EMBED_KEY": "",
            "RESQ_ALLOW_KEY_SAVE": "0",
            "RESQ_PERSIST_STATE": "0",
        }))

    def test_location_and_directions_use_coordinates_without_api_key(self):
        incident = {"lat": 30.1223062, "lon": 31.3439721, "report": "private text"}
        unit = {"lat": 30.062, "lon": 31.33}
        location = urlsplit(google_maps_location(incident))
        self.assertEqual(location.netloc, "www.google.com")
        self.assertEqual(location.path, "/maps/search/")
        self.assertEqual(parse_qs(location.query), {
            "api": ["1"], "query": ["30.1223062,31.3439721"],
        })
        directions = urlsplit(google_maps_directions(unit, incident))
        self.assertEqual(directions.path, "/maps/dir/")
        self.assertEqual(parse_qs(directions.query), {
            "api": ["1"], "origin": ["30.062,31.33"],
            "destination": ["30.1223062,31.3439721"], "travelmode": ["driving"],
        })

    def test_unresolved_and_invalid_locations_do_not_link(self):
        valid = {"lat": 30, "lon": 31}
        for invalid in ({}, {"lat": None, "lon": None}, {"lat": float("nan"), "lon": 31}, {"lat": 30, "lon": 350}):
            with self.subTest(invalid=invalid):
                self.assertIsNone(google_maps_location(invalid))
                self.assertIsNone(google_maps_directions(valid, invalid))
                self.assertIsNone(google_maps_embed("test-key", invalid, 15))
        self.assertIsNone(google_maps_directions(None, valid))

    def test_report_links_are_available_without_embed_configuration(self):
        app = AppTest.from_file(APP_PATH).run()
        self.assertFalse(app.exception)
        self.assertTrue(any(el.proto.url.startswith("https://www.google.com/maps/search/?") for el in app.get("link_button")))
        self.assertEqual(len(app.get("iframe")), 1)
        self.assertIn("tile.openstreetmap.org", app.get("iframe")[0].proto.srcdoc)

    def test_directions_follow_an_edited_unit_assignment(self):
        app = AppTest.from_file(APP_PATH).run()
        plans = app.session_state.result["plan"]
        plan = plans[0]
        first = plan["assignments"][0]
        original = first["unit_id"]
        units = app.session_state.units
        replacement = next(unit for unit in units if unit["kind"] == first["kind"] and unit["id"] != original)
        destination = next(case for case in app.session_state.incidents if case["id"] == plan["incident_id"])
        select = app.selectbox(key=f"edit_{app.session_state.plan_revision}_{plan['incident_id']}_0")
        select.set_value(replacement["id"])
        next(button for button in app.button if button.label == "تطبيق التعديلات وإعادة تدقيق الخطة").click().run()
        self.assertFalse(app.exception)
        route = google_maps_directions(replacement, destination)
        self.assertTrue(any(route in el.value for el in app.markdown))

    def test_configured_embed_centers_on_selected_incident(self):
        with patch.dict(os.environ, {"GOOGLE_MAPS_EMBED_KEY": "test-embed-key"}):
            app = AppTest.from_file(APP_PATH).run()
            next(choice for choice in app.radio if choice.label == "الخريطة").set_value("Google Maps").run()
            next(choice for choice in app.selectbox if choice.label == "موقع العرض").set_value("INC-001").run()
            self.assertFalse(app.exception)
            frame = app.get("iframe")[0].proto.srcdoc
            self.assertIn('referrerpolicy="strict-origin-when-cross-origin"', frame)
            src = unescape(re.search(r' src="([^"]+)"', frame)[1])
            self.assertEqual(
                src,
                google_maps_embed("test-embed-key", app.session_state.incidents[0], zoom=15),
            )
