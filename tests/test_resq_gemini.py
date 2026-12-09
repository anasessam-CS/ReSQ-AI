import json
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import errors
from httpx import ReadTimeout

from resq_engine import DEFAULT_GEMINI_MODEL, GeminiIntakeError, extract_reports, gemini_extract, make_incident


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.reports = [{"id": "INC-004", "report": "في حريقة في المعادي"}]
        self.incident = {
            "id": "INC-004",
            "type": "Fire",
            "location": "المعادي",
            "injured": 0,
            "trapped": 0,
            "deaths": 0,
            "uncertainties": [],
        }
        self.response = SimpleNamespace(text=json.dumps({"incidents": [self.incident]}))
        self.models = Mock()
        client = SimpleNamespace(models=self.models)
        patcher = patch("google.genai.Client", return_value=nullcontext(client))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_to_supported_model_with_structured_output(self):
        self.models.generate_content.return_value = self.response
        with patch.dict("os.environ", {"GEMINI_MODEL": ""}):
            self.assertEqual(gemini_extract(self.reports, "test-key"), {"INC-004": self.incident})
        request = self.models.generate_content.call_args.kwargs
        self.assertEqual(request["model"], DEFAULT_GEMINI_MODEL)
        self.assertEqual(request["config"].response_mime_type, "application/json")
        self.assertIn("incidents", request["config"].response_schema["properties"])
        self.models.list.assert_not_called()

    def test_discovery_recovers_from_unavailable_configured_model(self):
        self.models.generate_content.side_effect = [
            errors.ClientError(404, {"message": "Model not found"}),
            self.response,
        ]
        self.models.list.return_value = [
            SimpleNamespace(name="models/gemini-3.9-flash-preview", supported_actions=["generateContent"]),
            SimpleNamespace(name="models/gemini-3.8-flash", supported_actions=["generateContent"]),
            SimpleNamespace(name="models/gemini-4.0-flash", supported_actions=["embedContent"]),
        ]
        result = gemini_extract(self.reports, "test-key", model="models/unavailable-model")
        self.assertIn("INC-004", result)
        self.assertEqual(
            [call.kwargs["model"] for call in self.models.generate_content.call_args_list],
            ["unavailable-model", "gemini-3.8-flash"],
        )

    def test_invalid_key_falls_back_without_exposing_api_response(self):
        self.models.generate_content.side_effect = errors.ClientError(
            400, {"message": "API key not valid: do-not-expose"},
        )
        case = make_incident("INC-004", self.reports[0]["report"])
        used_gemini, error = extract_reports([case], "test-key")
        self.assertFalse(used_gemini)
        self.assertIn("مفتاح API", error)
        self.assertNotIn("do-not-expose", str(case))
        self.assertEqual(case["type"], "Fire")
        self.models.list.assert_not_called()

    def test_timeout_and_quota_have_distinct_errors(self):
        for provider_error, message in (
            (ReadTimeout("private network details"), "وقت أطول"),
            (errors.ClientError(429, {"message": "private quota details"}), "المسموح لاستخدام"),
        ):
            with self.subTest(provider_error=type(provider_error)):
                self.models.generate_content.side_effect = provider_error
                with self.assertRaisesRegex(GeminiIntakeError, message):
                    gemini_extract(self.reports, "test-key")

    def test_rejects_result_with_wrong_report_ids(self):
        self.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps({"incidents": [{**self.incident, "id": "UNKNOWN"}]}),
        )
        with self.assertRaisesRegex(GeminiIntakeError, "لا تطابق البلاغات"):
            gemini_extract(self.reports, "test-key")
