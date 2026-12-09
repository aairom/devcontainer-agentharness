"""harness_core.smoke: preflight then one model call, against FakeLLM (offline)."""
import io
import unittest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, failure, text
from harness_core.smoke import EmptyAnswer, model_call, run_smoke

ENV = {"HARNESS_PROFILE": "local", "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model"}


class Provider:
    def __init__(self, problems=()):
        self.problems = list(problems)

    def env_defaults(self):
        return {}

    def check(self, settings):
        return list(self.problems)

    def describe(self):
        return "stub provider"


class CustomChatProvider(Provider):
    def smoke_chat(self, settings, prompt):
        return f"custom:{prompt}"


def settings_for(base_url):
    return load_settings(env={**ENV, "OPENAI_BASE_URL": base_url})


class ModelCallTest(unittest.TestCase):
    def test_returns_visible_answer(self):
        with FakeLLM([text("ready")]) as fake:
            self.assertEqual(model_call(settings_for(fake.base_url), Provider(), "hi"), "ready")

    def test_empty_answer_is_an_error(self):
        with FakeLLM([text("")]) as fake, self.assertRaises(EmptyAnswer):
            model_call(settings_for(fake.base_url), Provider(), "hi")

    def test_provider_smoke_chat_overrides_client(self):
        self.assertEqual(model_call(settings_for("http://x/v1"), CustomChatProvider(), "p"), "custom:p")

    def test_blank_custom_answer_is_an_error(self):
        class Blank(Provider):
            def smoke_chat(self, settings, prompt):
                return "  "
        with self.assertRaises(EmptyAnswer):
            model_call(settings_for("http://x/v1"), Blank(), "p")


class RunSmokeTest(unittest.TestCase):
    def run_it(self, settings, provider=None):
        from harness_core import smoke
        original = smoke.load_provider
        smoke.load_provider = lambda profile: provider or Provider()
        out = io.StringIO()
        try:
            code = run_smoke(settings, out=out)
        finally:
            smoke.load_provider = original
        return code, out.getvalue()

    def test_pass(self):
        with FakeLLM([text("ready")]) as fake:
            code, out = self.run_it(settings_for(fake.base_url))
        self.assertEqual(code, 0)
        self.assertIn("smoke test passed", out)
        self.assertIn("stub provider", out)

    def test_preflight_problem_stops_before_model_call(self):
        with FakeLLM([text("ready")]) as fake:
            code, out = self.run_it(settings_for(fake.base_url), Provider(["server says no"]))
            self.assertEqual(len(fake.requests), 0)
        self.assertEqual(code, 1)
        self.assertIn("[problem] server says no", out)
        self.assertIn("use-profile.sh", out)

    def test_model_failure_is_reported_not_raised(self):
        with FakeLLM([failure(500)]) as fake:
            code, out = self.run_it(settings_for(fake.base_url))
        self.assertEqual(code, 1)
        self.assertIn("model call failed", out)

    def test_warnings_do_not_fail(self):
        with FakeLLM([text("ready")]) as fake:
            code, out = self.run_it(settings_for(fake.base_url), Provider(["warning: just advice"]))
        self.assertEqual(code, 0)
        self.assertIn("[note] warning: just advice", out)

    def test_unknown_scenario_exits_2(self):
        s = load_settings(env={"HARNESS_PROFILE": "local", "OPENAI_BASE_URL": "http://x/v1"})
        out = io.StringIO()
        self.assertEqual(run_smoke(s, root="/nonexistent", out=out), 2)


if __name__ == "__main__":
    unittest.main()
