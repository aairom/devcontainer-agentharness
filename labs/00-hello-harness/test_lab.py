"""Lab 0 offline test (scripted fake model) plus one opt-in live check against the configured backend."""
import importlib.util
from pathlib import Path

import pytest

from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings
from harness_core.llm_client import ChatClient

_spec = importlib.util.spec_from_file_location("lab00", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _client(fake: FakeLLM) -> ChatClient:
    return ChatClient(fake.base_url, "k", "fake-model", timeout=10)


def test_loop_runs_the_tool_then_returns_the_answer(capsys):
    with FakeLLM([tool_call("get_account_revenue", account="Acme"), text("Acme earns 1200000 USD")]) as fake:
        answer = lab.run_loop(_client(fake), lab.QUESTION)
    assert answer == "Acme earns 1200000 USD"
    assert len(fake.requests) == 2
    # the tool result went back to the model as a "tool" message
    tool_messages = [m for m in fake.requests[1]["messages"] if m["role"] == "tool"]
    assert tool_messages[0]["content"] == "Acme: 1200000 USD per year"
    assert "get_account_revenue" in capsys.readouterr().out


def test_loop_answers_directly_when_no_tool_is_needed():
    with FakeLLM([text("Hello")]) as fake:
        assert lab.run_loop(_client(fake), "hi", verbose=False) == "Hello"
    assert len(fake.requests) == 1


def test_unknown_tool_is_reported_back_not_raised():
    with FakeLLM([tool_call("delete_everything"), text("sorry")]) as fake:
        lab.run_loop(_client(fake), "x", verbose=False)
    tool_message = next(m for m in fake.requests[1]["messages"] if m["role"] == "tool")
    assert "Unknown tool" in tool_message["content"]


def test_loop_stops_at_the_step_limit():
    with FakeLLM([tool_call("get_account_revenue", account="Acme")]) as fake:  # the last step repeats forever
        answer = lab.run_loop(_client(fake), "x", max_steps=3, verbose=False)
    assert answer.startswith("Stopped after 3 steps")
    assert len(fake.requests) == 3


@pytest.mark.live
def test_live_backend_answers_with_the_real_revenue():
    settings = lab_settings()
    answer = lab.run_loop(ChatClient.from_settings(settings, timeout=300), lab.QUESTION, verbose=False)
    assert "1200000" in answer.replace(",", "").replace(" ", "") or "1.2" in answer
