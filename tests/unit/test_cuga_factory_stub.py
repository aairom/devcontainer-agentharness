"""harness_core.cuga_factory with the CUGA SDK replaced by a stub (no 8 s construction)."""
import os
import unittest
from unittest import mock

from harness_core.config import load_settings
from harness_core.cuga_factory import build_agent, build_supervisor, cuga_environment


class StubProvider:
    def env_defaults(self):
        return {"AGENT_SETTING_CONFIG": "settings.stub.toml", "EXTRA_DEFAULT": "1"}

    def check(self, settings):
        return []

    def describe(self):
        return "stub"


def settings_for(base_url="http://127.0.0.1:1/v1", **extra):
    env = {"HARNESS_PROFILE": "local", "OPENAI_BASE_URL": base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "m"}
    env.update(extra)
    return load_settings(env=env)


class StubSDK:
    class CugaAgent:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class CugaSupervisor:
        def __init__(self, **kwargs):
            self.kwargs = kwargs


class FactoryTest(unittest.TestCase):
    def test_environment_explicit_settings_beat_provider_defaults(self):
        s = settings_for(AGENT_SETTING_CONFIG="settings.groq.toml", GROQ_API_KEY="g", UNRELATED="x")
        env = cuga_environment(s, StubProvider())
        self.assertEqual(env["AGENT_SETTING_CONFIG"], "settings.groq.toml")
        self.assertEqual(env["EXTRA_DEFAULT"], "1")
        self.assertEqual(env["GROQ_API_KEY"], "g")
        self.assertEqual(env["MODEL_NAME"], "m")
        self.assertNotIn("UNRELATED", env)

    def test_provider_default_applies_when_setting_unset_and_global_default_otherwise(self):
        s = settings_for()
        self.assertEqual(s.agent_setting_config, "")
        self.assertEqual(cuga_environment(s, StubProvider())["AGENT_SETTING_CONFIG"], "settings.stub.toml")
        self.assertEqual(cuga_environment(s, None)["AGENT_SETTING_CONFIG"], "settings.openai.toml")

    def test_build_agent_exports_env_and_forwards_arguments(self):
        s = settings_for(DYNACONF_ADVANCED_FEATURES__RUN_RECEIPT="true")
        with mock.patch.dict(os.environ, {}, clear=False):
            agent = build_agent(s, tools=["t"], execution_mode="function_calling", provider=StubProvider(),
                                sdk=StubSDK, special_instructions="be brief")
            self.assertEqual(os.environ["MODEL_NAME"], "m")
            self.assertEqual(os.environ["DYNACONF_ADVANCED_FEATURES__RUN_RECEIPT"], "true")
        self.assertEqual(agent.kwargs["tools"], ["t"])
        self.assertEqual(agent.kwargs["execution_mode"], "function_calling")
        self.assertEqual(agent.kwargs["special_instructions"], "be brief")

    def test_default_execution_mode_is_left_to_cuga(self):
        agent = build_agent(settings_for(), provider=StubProvider(), sdk=StubSDK)
        self.assertNotIn("execution_mode", agent.kwargs)

    def test_invalid_execution_mode_rejected(self):
        with self.assertRaises(ValueError):
            build_agent(settings_for(), execution_mode="magic", provider=StubProvider(), sdk=StubSDK)

    def test_build_supervisor(self):
        sup = build_supervisor(settings_for(), {"a": object()}, provider=StubProvider(), sdk=StubSDK)
        self.assertIn("a", sup.kwargs["agents"])
        with self.assertRaises(ValueError):
            build_supervisor(settings_for(), {}, provider=StubProvider(), sdk=StubSDK)


if __name__ == "__main__":
    unittest.main()
