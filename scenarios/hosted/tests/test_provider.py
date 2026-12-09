"""Hosted provider: offline tests (FakeLLM stands in for the API)."""
import unittest
from unittest import mock

import scenarios.hosted.provider as provider_module
from harness_core.backend import BackendProvider
from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM
from harness_core.llm_client import LLMError
from scenarios.hosted.provider import Provider


def settings_for(base_url, key="a-real-looking-key", model="fake-model"):
    return load_settings(env={
        "HARNESS_PROFILE": "hosted", "OPENAI_BASE_URL": base_url, "OPENAI_API_KEY": key, "MODEL_NAME": model,
    })


class HostedProviderTest(unittest.TestCase):
    def test_implements_the_contract(self):
        self.assertIsInstance(Provider(), BackendProvider)
        self.assertIn("internet", Provider().describe())

    def test_placeholder_key_is_rejected_first(self):
        problems = Provider().check(settings_for("https://api.example.com/v1", key="your-api-key"))
        self.assertIn("OPENAI_API_KEY", problems[0])
        self.assertEqual(len(problems), 1)

    def test_invalid_url(self):
        self.assertIn("not a valid", Provider().check(settings_for("api.example.com"))[0])

    def test_openai_host_without_v1_is_flagged(self):
        problems = Provider().check(settings_for("https://api.openai.com"))
        self.assertIn("should end with /v1", problems[0])

    def test_plain_http_warns_but_still_checks_models(self):
        with FakeLLM(models=["fake-model"]) as fake:
            problems = Provider().check(settings_for(fake.base_url))
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("warning:") and "plain http" in problems[0])

    def test_model_missing_is_only_a_warning(self):
        with FakeLLM(models=["other"]) as fake:
            problems = Provider().check(settings_for(fake.base_url))
        self.assertTrue(any(p.startswith("warning:") and "MODEL_NAME" in p for p in problems))

    def _check_with_error(self, message):
        with mock.patch.object(provider_module, "ChatClient") as client:
            client.from_settings.return_value.list_models.side_effect = LLMError(message)
            return Provider().check(settings_for("https://api.example.com/v1"))

    def test_auth_failure_is_a_problem(self):
        problems = self._check_with_error("GET /models -> HTTP 401: bad key")
        self.assertIn("rejected the key", problems[0])
        self.assertFalse(problems[0].startswith("warning:"))

    def test_404_hints_at_missing_v1(self):
        self.assertIn("/v1", self._check_with_error("GET /models -> HTTP 404")[0])

    def test_models_endpoint_missing_on_gateway_is_only_a_warning(self):
        problems = self._check_with_error("GET /models failed: timed out")
        self.assertTrue(problems[0].startswith("warning:"))


if __name__ == "__main__":
    unittest.main()
