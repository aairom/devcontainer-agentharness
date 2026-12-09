"""harness_core.preflight: variables, TCP and provider checks."""
import socket
import unittest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM
from harness_core.preflight import check_tcp, check_variables, is_placeholder, run_preflight


class StubProvider:
    def __init__(self, problems=None):
        self.problems = problems or []
        self.checked = 0

    def env_defaults(self):
        return {"AGENT_SETTING_CONFIG": "settings.stub.toml", "EXTRA_DEFAULT": "1"}

    def check(self, settings):
        self.checked += 1
        return list(self.problems)

    def describe(self):
        return "stub"


def settings_for(base_url="http://127.0.0.1:1/v1", **extra):
    env = {"HARNESS_PROFILE": "local", "OPENAI_BASE_URL": base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "m"}
    env.update(extra)
    return load_settings(env=env)


class PreflightTest(unittest.TestCase):
    def test_placeholders(self):
        for v in ("", "changeme-model-name", "your-api-key", "generate-with-openssl-rand-hex-32"):
            self.assertTrue(is_placeholder(v), v)
        self.assertFalse(is_placeholder("granite4.2:latest"))

    def test_missing_and_placeholder_variables(self):
        s = load_settings(env={"HARNESS_PROFILE": "hosted", "MODEL_NAME": "changeme-model-name", "OPENAI_API_KEY": "k"})
        problems = check_variables(s)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("OPENAI_BASE_URL is not set" in p for p in problems))
        self.assertTrue(any("MODEL_NAME still holds a placeholder" in p for p in problems))

    def test_watsonx_requires_its_own_key(self):
        s = load_settings(env={"HARNESS_PROFILE": "watsonx", "MODEL_NAME": "m"})
        self.assertIn("WATSONX_API_KEY is not set", check_variables(s)[0])

    def test_watsonx_deprecated_key_spelling_is_accepted(self):
        s = load_settings(env={"HARNESS_PROFILE": "watsonx", "MODEL_NAME": "m", "WATSONX_APIKEY": "k",
                               "WATSONX_URL": "https://us-south.ml.cloud.ibm.com"})
        self.assertEqual(check_variables(s), [])

    def test_tcp_reachable_and_refused(self):
        with FakeLLM() as fake:
            self.assertIsNone(check_tcp(fake.base_url))
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        self.assertIn("cannot connect", check_tcp(f"http://127.0.0.1:{port}/v1"))

    def test_refused_localhost_in_container_hints_at_host_alias(self):
        from unittest import mock

        import harness_core.preflight as pf
        with mock.patch.object(pf, "in_container", return_value=True):
            self.assertIn("host.containers.internal", check_tcp("http://127.0.0.1:1/v1"))
        with mock.patch.object(pf, "in_container", return_value=False):
            self.assertNotIn("host.containers.internal", check_tcp("http://127.0.0.1:1/v1"))

    def test_tcp_unresolvable_host_hints_about_localhost(self):
        problem = check_tcp("http://no-such-host.invalid/v1")
        self.assertIn("cannot resolve", problem)
        self.assertIn("localhost", problem)

    def test_runs_in_order_and_stops_before_provider_on_network_failure(self):
        provider = StubProvider()
        report = run_preflight(settings_for(), provider)  # port 1: nothing listens
        self.assertFalse(report.ok)
        self.assertEqual(provider.checked, 0)

    def test_provider_problems_are_reported(self):
        with FakeLLM() as fake:
            report = run_preflight(settings_for(fake.base_url), StubProvider(["model not listed"]))
        self.assertEqual(report.problems, ["model not listed"])
        self.assertIn("model not listed", report.format())

    def test_ok_when_everything_passes(self):
        with FakeLLM() as fake:
            report = run_preflight(settings_for(fake.base_url), StubProvider())
        self.assertTrue(report.ok)
        self.assertEqual(report.format(), "preflight ok")

    def test_missing_provider_module_is_a_problem_not_a_crash(self):
        with FakeLLM() as fake:
            report = run_preflight(settings_for(fake.base_url).__class__(
                profile="nope", inferred=False, model_name="m", agent_setting_config="x",
                base_url=fake.base_url, api_key="k", env={"OPENAI_BASE_URL": fake.base_url,
                                                          "OPENAI_API_KEY": "k", "MODEL_NAME": "m"}))
        self.assertFalse(report.ok)

    def test_inferred_profile_adds_note(self):
        s = load_settings(env={"OPENAI_BASE_URL": "http://127.0.0.1:1/v1", "OPENAI_API_KEY": "k", "MODEL_NAME": "m"})
        report = run_preflight(s, StubProvider(), check_network=False)
        self.assertTrue(report.ok)
        self.assertIn("inferred", report.notes[0])


if __name__ == "__main__":
    unittest.main()
