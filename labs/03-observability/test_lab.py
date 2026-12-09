"""Lab 3 offline test: real CUGA SDK with a scripted fake model, plus one opt-in live check."""
import importlib.util
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("lab03", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


def test_receipt_and_trajectory_are_produced():
    script = [tool_call("get_account_revenue", account="Acme"), text("Acme revenue is 1.2M")]
    with FakeLLM(script) as fake, tempfile.TemporaryDirectory() as scratch:
        outcome = run(lab.observed_run(_settings(fake), scratch), timeout=150)
        receipt = outcome["receipt"]
        assert receipt is not None
        assert receipt.llm_calls == 2
        assert receipt.tool_call_count == 1
        trajectory = outcome["trajectory"]
        assert trajectory is not None and trajectory.name != ".json"
        text_report = lab.report(outcome)
    assert "Answer: Acme revenue is 1.2M" in text_report
    assert "Assistant_tool_calls" in text_report
    assert "Run receipt:" in text_report


def test_report_when_nothing_was_recorded():
    outcome = {"result": "x", "receipt": None, "trajectory": None}
    out = lab.report(outcome)
    assert "flag not active" in out
    assert "no file was written" in out


def test_flags_are_restored_after_the_run():
    import os

    script = [tool_call("get_account_revenue", account="Acme"), text("ok")]
    with FakeLLM(script) as fake, tempfile.TemporaryDirectory() as scratch:
        run(lab.observed_run(_settings(fake), scratch), timeout=150)
    assert "DYNACONF_ADVANCED_FEATURES__RUN_RECEIPT" not in os.environ
    assert "DYNACONF_ADVANCED_FEATURES__TRACKER_ENABLED" not in os.environ


def test_main_saves_the_report(monkeypatch, tmp_path):
    saved = []
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="local", model_name="m"))
    monkeypatch.setattr(lab, "run", lambda coro: (coro.close(), {"result": "a", "receipt": None, "trajectory": None})[1])
    monkeypatch.setattr(lab, "write_output", lambda name, content: saved.append(name) or tmp_path / name)
    lab.main()
    assert saved == ["lab3_report.txt"]


@pytest.mark.live
def test_live_run_has_a_receipt_and_a_trajectory():
    with tempfile.TemporaryDirectory() as scratch:
        outcome = run(lab.observed_run(lab_settings(), scratch), timeout=900)
    assert outcome["receipt"] is not None and outcome["receipt"].llm_calls >= 1
    assert outcome["trajectory"] is not None
