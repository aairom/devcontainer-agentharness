"""Lab 4 offline test: real CUGA supervisor and two real specialists, scripted fake model; one opt-in live check."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core import demo_tools
from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("lab04", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)

SCRIPT = [
    text("```python\nrev = await delegate_to_sales('Get the annual revenue of Acme')\nprint(rev)\n```"),
    tool_call("get_account_revenue", account="Acme"),
    text("Acme: 1200000 USD per year"),
    text("```python\nnote = await delegate_to_ops('Add the note revenue reviewed to Acme')\nprint(note)\n```"),
    tool_call("update_account", account="Acme", note="revenue reviewed"),
    text("Note saved on Acme."),
    text("Acme earns 1.2M USD per year and the note was saved."),
]


@pytest.fixture(autouse=True)
def _clean_demo_data():
    demo_tools.reset_demo_data()
    yield
    demo_tools.reset_demo_data()


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


def test_supervisor_delegates_to_both_specialists_in_order():
    with FakeLLM(SCRIPT) as fake:
        result = run(lab.ask_team(lab.build_team(_settings(fake))), timeout=240)
        # the specialists were given only their own task, and each saw only its own tool
        tool_sets = [sorted(t["function"]["name"] for t in r.get("tools", [])) for r in fake.requests]
    assert result.answer == "Acme earns 1.2M USD per year and the note was saved."
    assert demo_tools.UPDATES == [("Acme", "revenue reviewed")]
    assert ["get_account_revenue"] in tool_sets and ["update_account"] in tool_sets
    assert ["get_account_revenue", "update_account"] not in tool_sets


def test_describe_shows_answer_error_and_proof():
    demo_tools.UPDATES.append(("Acme", "x"))
    out = lab.describe(SimpleNamespace(answer="done", error="boom"))
    assert "Answer: done" in out and "Error: boom" in out and "[('Acme', 'x')]" in out
    assert "Error" not in lab.describe(SimpleNamespace(answer="ok", error=None))


@pytest.mark.live
def test_live_supervisor_completes_the_task():
    result = run(lab.ask_team(lab.build_team(lab_settings())), timeout=1200)
    assert result.error is None
    assert result.answer
