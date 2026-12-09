"""watsonx provider: offline tests (no network; the model call is covered by the live matrix in ST-8)."""
import sys
import types
import unittest
from unittest import mock

from harness_core.backend import BackendProvider
from harness_core.config import load_settings
from scenarios.watsonx.provider import Provider

GOOD = {
    "HARNESS_PROFILE": "watsonx", "MODEL_NAME": "openai/gpt-oss-120b", "AGENT_SETTING_CONFIG": "settings.watsonx.toml",
    "WATSONX_API_KEY": "real-looking-key", "WATSONX_URL": "https://us-south.ml.cloud.ibm.com",
    "WATSONX_PROJECT_ID": "11111111-2222-3333-4444-555555555555",
}


def settings_for(**overrides):
    env = {**GOOD, **overrides}
    return load_settings(env={k: v for k, v in env.items() if v is not None})


class WatsonxProviderTest(unittest.TestCase):
    def test_implements_the_contract(self):
        self.assertIsInstance(Provider(), BackendProvider)
        self.assertEqual(Provider().env_defaults(), {"AGENT_SETTING_CONFIG": "settings.watsonx.toml"})

    def test_complete_configuration_has_no_problems(self):
        self.assertEqual(Provider().check(settings_for()), [])

    def test_deprecated_key_name_is_accepted(self):
        self.assertEqual(Provider().check(settings_for(WATSONX_API_KEY=None, WATSONX_APIKEY="real-looking-key")), [])  # nosecret: dummy test value

    def test_placeholder_key(self):
        self.assertIn("WATSONX_API_KEY", Provider().check(settings_for(WATSONX_API_KEY="your-watsonx-key"))[0])  # nosecret: template placeholder

    def test_needs_project_or_space(self):
        problems = Provider().check(settings_for(WATSONX_PROJECT_ID="your-project-id"))
        self.assertIn("PROJECT_ID or WATSONX_SPACE_ID", problems[0])

    def test_space_alone_is_fine(self):
        self.assertEqual(Provider().check(settings_for(WATSONX_PROJECT_ID=None, WATSONX_SPACE_ID="abc")), [])

    def test_both_ids_is_a_warning(self):
        problems = Provider().check(settings_for(WATSONX_SPACE_ID="abc"))
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("warning:") and "space" in problems[0])

    def test_url_missing_or_odd(self):
        self.assertIn("WATSONX_URL is not set", Provider().check(settings_for(WATSONX_URL=None))[0])
        odd = Provider().check(settings_for(WATSONX_URL="https://example.com"))
        self.assertTrue(odd[0].startswith("warning:"))

    def test_wrong_settings_file_warns(self):
        problems = Provider().check(settings_for(AGENT_SETTING_CONFIG="settings.openai.toml"))
        self.assertTrue(problems[0].startswith("warning:") and "settings.watsonx.toml" in problems[0])

    def test_smoke_chat_uses_langchain_ibm_with_project_or_space(self):
        calls = []

        class FakeChat:
            def __init__(self, **kwargs):
                calls.append(kwargs)

            def invoke(self, prompt):
                return types.SimpleNamespace(content=f"echo:{prompt}")

        module = types.SimpleNamespace(ChatWatsonx=FakeChat)
        with mock.patch.dict(sys.modules, {"langchain_ibm": module}):
            self.assertEqual(Provider().smoke_chat(settings_for(), "hi"), "echo:hi")
            Provider().smoke_chat(settings_for(WATSONX_PROJECT_ID=None, WATSONX_SPACE_ID="sp"), "hi")
        self.assertEqual(calls[0]["project_id"], GOOD["WATSONX_PROJECT_ID"])
        self.assertNotIn("space_id", calls[0])
        self.assertEqual(calls[1]["space_id"], "sp")
        self.assertEqual(calls[0]["apikey"], "real-looking-key")
        self.assertEqual(calls[0]["model_id"], "openai/gpt-oss-120b")


if __name__ == "__main__":
    unittest.main()
