"""cuga_factory against the real CUGA SDK, with the fake LLM as the model (offline, about 10 s).

Proves the harness wiring (env export, tool binding, tool execution, final answer) rather than a stub's behavior.
"""
import asyncio
import unittest

from harness_core.config import load_settings
from harness_core.cuga_factory import build_agent
from harness_core.fake_llm import FakeLLM, text, tool_call


def _add_tool():
    from langchain_core.tools import tool

    @tool
    def add(a: int, b: int) -> int:
        """Add two integers."""
        return a + b

    return add


def _settings(base_url: str):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


class RealCugaTest(unittest.TestCase):
    def test_function_calling_runs_a_tool_and_returns_the_answer(self):
        with FakeLLM([tool_call("add", a=2, b=3), text("The sum is 5")]) as fake:
            agent = build_agent(_settings(fake.base_url), tools=[_add_tool()], execution_mode="function_calling")
            result = asyncio.run(asyncio.wait_for(agent.invoke("add 2 and 3", track_tool_calls=True), 90))
            self.assertIsNone(result.error)
            self.assertEqual(str(result), "The sum is 5")
            self.assertEqual([(c["name"], c["result"]) for c in result.tool_calls], [("add", 5)])
            self.assertEqual(len(fake.requests), 2)
            self.assertEqual(fake.requests[0]["model"], "fake-model")

    def test_codeact_answers_without_tools(self):
        with FakeLLM([text("plain answer")]) as fake:
            agent = build_agent(_settings(fake.base_url), execution_mode="codeact")
            result = asyncio.run(asyncio.wait_for(agent.invoke("say something"), 90))
            self.assertIsNone(result.error)
            self.assertEqual(str(result), "plain answer")


if __name__ == "__main__":
    unittest.main()
