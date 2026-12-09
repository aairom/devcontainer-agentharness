"""a2a_demo builds its agent at import time from the process environment (it is imported by the provider process)."""
import importlib
import sys
import unittest

from harness_core.fake_llm import FakeLLM
from harness_core.lab_support import run


class A2ADemoTest(unittest.TestCase):
    def test_import_builds_a_sales_agent_that_answers_through_the_model(self):
        from harness_core.fake_llm import text, tool_call

        with FakeLLM([tool_call("get_account_revenue", account="Acme"), text("Acme earns 1.2M")]) as fake:
            env = {"HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model"}
            import os

            old = {k: os.environ.get(k) for k in env}
            os.environ.update(env)
            sys.modules.pop("harness_core.a2a_demo", None)
            try:
                module = importlib.import_module("harness_core.a2a_demo")
                result = run(module.sales_agent.invoke("revenue of Acme?", track_tool_calls=True), timeout=120)
            finally:
                sys.modules.pop("harness_core.a2a_demo", None)
                for key, value in old.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
        self.assertIsNone(result.error)
        self.assertEqual(str(result), "Acme earns 1.2M")
        self.assertEqual([c["name"] for c in result.tool_calls], ["get_account_revenue"])


if __name__ == "__main__":
    unittest.main()
