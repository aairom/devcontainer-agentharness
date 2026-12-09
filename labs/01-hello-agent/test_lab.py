"""Lab 1 offline test with the real CUGA SDK and a scripted fake model, plus one opt-in live check."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("lab01", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


def test_agent_calls_the_tool_and_answers():
    with FakeLLM([tool_call("get_account_revenue", account="Acme"), text("Acme earns 1.2 million USD")]) as fake:
        result = run(lab.ask(_settings(fake)), timeout=120)
    assert result.error is None
    assert str(result) == "Acme earns 1.2 million USD"
    assert [(c["name"], c["result"]) for c in result.tool_calls] == [("get_account_revenue", "Acme: 1200000 USD per year")]
    text_out = lab.describe(result)
    assert "Tool call: get_account_revenue({'account': 'Acme'})" in text_out
    assert text_out.startswith("Answer: Acme earns")


def test_describe_without_tool_calls_or_with_error():
    result = SimpleNamespace(error="boom", tool_calls=[], __str__=lambda self: "x")
    out = lab.describe(result)
    assert "Error: boom" in out
    assert "(none" in out


@pytest.mark.live
def test_live_agent_answers_with_the_real_revenue():
    result = run(lab.ask(lab_settings()), timeout=600)
    assert result.error is None
    assert result.tool_calls and result.tool_calls[0]["name"] == "get_account_revenue"
