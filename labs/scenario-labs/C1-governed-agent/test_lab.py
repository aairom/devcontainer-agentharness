"""Lab C1 offline test: real CUGA policies with a scripted fake model; the audit trail is checked against real facts."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core import demo_tools
from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("labC1", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)

NO_TRACING = {"enabled": False, "variables_set": [], "variables_missing": list(lab.LANGFUSE_VARIABLES), "flag_on": False}


@pytest.fixture(autouse=True)
def _clean_demo_data():
    demo_tools.reset_demo_data()
    yield
    demo_tools.reset_demo_data()


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "watsonx", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


async def _session(fake, decide):
    agent = await lab.build_governed_agent(_settings(fake))
    return [await lab.governed_request(agent, request, f"t{i}", decide, "Dana") for i, request in enumerate(lab.REQUESTS)]


SCRIPT = [
    tool_call("update_account", account="Acme", note="renewal call booked"), text("note added"),
    tool_call("get_account_revenue", account="Acme"), text("Acme earns 1.2M"),
]


def test_audit_trail_matches_what_really_happened_when_approved():
    with FakeLLM(SCRIPT) as fake:
        entries = run(_session(fake, lambda _p: True), timeout=300)
    blocked, write, read = entries
    assert any("blocked" in d for d in blocked["policy_decisions"]) and blocked["writes"] == []
    assert write["paused_for_approval"] is True and write["approved"] is True and write["approver"] == "Dana"
    assert write["writes"] == [("Acme", "renewal call booked")]
    assert read["paused_for_approval"] is False and read["writes"] == []
    story = lab.audit_narrative(entries, NO_TRACING)
    assert "Dana APPROVED" in story and "1 write(s) executed" in story
    assert "Tracing: off" in story


def test_denied_write_is_in_the_trail_and_nothing_changed():
    with FakeLLM(SCRIPT) as fake:
        entries = run(_session(fake, lambda _p: False), timeout=300)
    assert entries[1]["approved"] is False and entries[1]["writes"] == []
    assert demo_tools.UPDATES == []
    story = lab.audit_narrative(entries, NO_TRACING)
    assert "Dana DENIED" in story and "0 write(s) executed" in story


def test_tracing_status_reports_names_never_values():
    env = {"LANGFUSE_SECRET_KEY": "super-secret-value", "LANGFUSE_PUBLIC_KEY": "your-public-key",  # nosecret: test fixture
           "LANGFUSE_HOST": "https://tracing.example", lab.LANGFUSE_FLAG: "true"}
    status = lab.tracing_status(env)
    assert status["variables_set"] == ["LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"]
    assert status["variables_missing"] == ["LANGFUSE_PUBLIC_KEY"]
    assert status["enabled"] is False and status["flag_on"] is True
    assert "super-secret-value" not in repr(status)
    full = {**env, "LANGFUSE_PUBLIC_KEY": "pk-real-looking"}  # nosecret: test fixture
    assert lab.tracing_status(full)["enabled"] is True
    assert "Langfuse variables are set" in lab.audit_narrative([], lab.tracing_status(full))


def test_choose_decider(monkeypatch):
    assert lab.choose_decider(["--approve"])("p") is True
    assert lab.choose_decider(["--deny"])("p") is False
    monkeypatch.setattr("builtins.input", lambda _prompt: "yes")
    assert lab.choose_decider([])("p") is True
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")
    assert lab.choose_decider([])("p") is False


def test_main_refuses_another_profile_then_runs_and_saves(monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="local", model_name="m", env={}))
    with pytest.raises(SystemExit) as stop:
        lab.main(["--approve"])
    assert "scripts/use-profile.sh watsonx" in str(stop.value)

    saved = []
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="watsonx", model_name="m", env={"APPROVER_NAME": "Dana"}))
    monkeypatch.setattr(lab, "run", lambda coro: (coro.close(), [])[1])
    monkeypatch.setattr("harness_core.io_utils.write_output", lambda name, content: saved.append(name) or tmp_path / name)
    lab.main(["--approve"])
    assert saved == ["labC1_audit_trail.txt"]


@pytest.mark.live
def test_live_denied_write_leaves_no_trace_of_a_write():
    async def go():
        settings = lab_settings()
        agent = await lab.build_governed_agent(settings)
        return await lab.governed_request(agent, lab.REQUESTS[1], "live", lambda _p: False, "tester")

    entry = run(go(), timeout=900)
    assert entry["paused_for_approval"] is True and entry["writes"] == []
