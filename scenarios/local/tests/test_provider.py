"""Local provider: offline tests against FakeLLM (no real model, no network)."""
import unittest
from unittest import mock

import scenarios.local.provider as provider_module
from harness_core.backend import BackendProvider
from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, failure, text
from scenarios.local.provider import Provider


def settings_for(base_url, model="fake-model"):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": base_url, "OPENAI_API_KEY": "local-not-used", "MODEL_NAME": model,
    })


class LocalProviderTest(unittest.TestCase):
    def test_implements_the_contract(self):
        self.assertIsInstance(Provider(), BackendProvider)
        self.assertEqual(Provider().env_defaults()["AGENT_SETTING_CONFIG"], "settings.openai.toml")
        self.assertIn("host", Provider().describe().lower())

    def test_healthy_server_has_no_problems_and_makes_a_real_chat_call(self):
        with FakeLLM([text("pong")]) as fake:
            self.assertEqual(Provider().check(settings_for(fake.base_url)), [])
            self.assertEqual(fake.requests[-1]["max_tokens"], 1)

    def test_model_not_served_lists_what_is_available(self):
        with FakeLLM(models=["a", "b"]) as fake:
            problems = Provider().check(settings_for(fake.base_url, "zzz"))
        self.assertEqual(len(problems), 1)
        self.assertIn("'zzz' is not served", problems[0])
        self.assertIn("a, b", problems[0])

    def test_models_ok_but_chat_500_is_caught(self):
        # ST-1 finding: llama.cpp answered /models with 200 while chat returned 500 (missing GGUF file).
        with FakeLLM([failure(500)]) as fake:
            problems = Provider().check(settings_for(fake.base_url))
        self.assertEqual(len(problems), 1)
        self.assertIn("chat request failed although /models works", problems[0])

    def test_unreachable_server(self):
        problems = Provider().check(settings_for("http://127.0.0.1:1/v1"))
        self.assertIn("GET /models failed", problems[0])

    def test_localhost_inside_a_container_is_the_container(self):
        with mock.patch.object(provider_module, "in_container", return_value=True):
            problems = Provider().check(settings_for("http://localhost:9931/v1"))
        self.assertIn("host.containers.internal", problems[0])

    def test_localhost_on_the_host_is_fine(self):
        with FakeLLM([text("pong")]) as fake, mock.patch.object(provider_module, "in_container", return_value=False):
            self.assertEqual(Provider().check(settings_for(fake.base_url)), [])

    def test_public_host_gets_a_warning_not_a_failure(self):
        with mock.patch.object(provider_module, "ChatClient") as client:
            client.from_settings.return_value.list_models.return_value = ["m"]
            problems = Provider().check(settings_for("https://api.example.com/v1", "m"))
        self.assertTrue(problems[0].startswith("warning:"))
        self.assertEqual(len(problems), 1)


if __name__ == "__main__":
    unittest.main()
