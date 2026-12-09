"""Lab 2 offline test: real CUGA SDK policies with a scripted fake model, plus one opt-in live check."""
import importlib.util
from pathlib import Path

import pytest

from harness_core import demo_tools
from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("lab02", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


@pytest.fixture(autouse=True)
def _clean_demo_data():
    demo_tools.reset_demo_data()
    yield
    demo_tools.reset_demo_data()


async def _scenario(fake, decide):
    agent = await lab.build_guarded_agent(_settings(fake))
    blocked = await lab.blocked_demo(agent)
    requests_after_block = len(fake.requests)
    shown = await lab.approval_demo(agent, decide, thread_id="w")
    return blocked, requests_after_block, shown


def test_guard_blocks_without_calling_the_model_and_approval_lets_the_write_through():
    script = [tool_call("update_account", account="Acme", note="renewal call booked"), text("done")]
    with FakeLLM(script) as fake:
        blocked, requests_after_block, shown = run(_scenario(fake, lambda _p: True), timeout=150)
    assert requests_after_block == 0
    assert blocked["answer"] == "Deleting accounts is not allowed here."
    assert any("blocked" in o for o in blocked["outcomes"])
    assert shown["paused"] is True
    assert shown["writes_while_paused"] == []
    assert shown["writes_after"] == [("Acme", "renewal call booked")]
    assert any("approved" in o for o in shown["outcomes"])


def test_denied_write_never_happens():
    script = [tool_call("update_account", account="Acme", note="renewal call booked"), text("done")]
    with FakeLLM(script) as fake:
        _, _, shown = run(_scenario(fake, lambda _p: False), timeout=150)
    assert shown["paused"] is True
    assert shown["confirmed"] is False
    assert shown["writes_after"] == []
    assert any("denied" in o for o in shown["outcomes"])


def test_read_only_request_does_not_pause():
    script = [tool_call("get_account_revenue", account="Acme"), text("Acme earns 1.2M")]

    async def go(fake):
        agent = await lab.build_guarded_agent(_settings(fake))
        return await lab.approval_demo(agent, lambda _p: True, thread_id="r", request="Revenue of Acme?")

    with FakeLLM(script) as fake:
        shown = run(go(fake), timeout=150)
    assert shown["paused"] is False
    assert shown["writes_after"] == []


def test_choose_decider_and_prompt(monkeypatch):
    assert lab.choose_decider(["--approve"])("p") is True
    assert lab.choose_decider(["--deny"])("p") is False
    assert lab.choose_decider([]) is lab.ask_human
    monkeypatch.setattr("builtins.input", lambda _prompt: "Y")
    assert lab.ask_human("Approve?") is True
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    assert lab.ask_human("Approve?") is False


@pytest.mark.live
def test_live_denied_write_never_happens():
    settings = lab_settings()

    async def go():
        agent = await lab.build_guarded_agent(settings)
        blocked = await lab.blocked_demo(agent)
        shown = await lab.approval_demo(agent, lambda _p: False, thread_id="live")
        return blocked, shown

    blocked, shown = run(go(), timeout=900)
    assert any("blocked" in o for o in blocked["outcomes"])
    assert shown["writes_after"] == []
