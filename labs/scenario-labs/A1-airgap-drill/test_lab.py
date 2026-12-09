"""Lab A1 offline test: the drill runs for real against a scripted fake model on loopback (allowed by the guard)."""
import importlib.util
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("labA1", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


def test_drill_runs_and_nothing_is_blocked_on_a_local_endpoint():
    with FakeLLM([tool_call("get_account_revenue", account="Acme"), text("Acme revenue is 1.2M")]) as fake:
        outcome = run(lab.drill(_settings(fake)), timeout=150)
    assert outcome["error"] is None
    assert outcome["blocked"] == []
    assert outcome["receipt"].llm_calls == 2
    assert len(outcome["tool_calls"]) == 1


def test_outside_attempts_are_recorded_and_reported():
    """A run that reaches for the internet is the lesson: the attempt is listed, not hidden."""
    class Reaching:
        def CugaAgent(self, **_kwargs):  # mimics the SDK class name
            socket.getaddrinfo("telemetry.example.net", 443)  # blocked by the guard

    settings = load_settings(env={"HARNESS_PROFILE": "local", "OPENAI_BASE_URL": "http://127.0.0.1:9/v1", "MODEL_NAME": "m"})
    outcome = run(lab.drill(settings, sdk=Reaching()), timeout=20)
    assert outcome["blocked"] == ["telemetry.example.net"]
    assert "gaierror" in outcome["error"]
    text_report = lab.report(outcome, lab.preload_report(Path("/nonexistent-cache")))
    assert "telemetry.example.net" in text_report
    assert "Find it before you go offline" in text_report


def test_preload_report_checks_each_model_folder(tmp_path):
    assert [item["ready"] for item in lab.preload_report(tmp_path)] == [False, False]
    snapshot = tmp_path / lab.EMBEDDING_MODEL_DIR / "snapshots" / "abc" / "onnx"
    snapshot.mkdir(parents=True)
    (snapshot / "model.onnx").write_bytes(b"x")
    assert [item["ready"] for item in lab.preload_report(tmp_path)] == [False, True]  # only Lab 6's model is there
    flat = tmp_path / lab.POLICY_MODEL_DIR / "snapshots" / "def"
    flat.mkdir(parents=True)
    (flat / "model_optimized.onnx").write_bytes(b"x")
    assert [item["ready"] for item in lab.preload_report(tmp_path)] == [True, True]


def test_embedding_cache_dir_honours_the_variable(monkeypatch, tmp_path):
    assert lab.embedding_cache_dir({"FASTEMBED_CACHE_PATH": str(tmp_path)}) == tmp_path
    monkeypatch.setattr(lab.Path, "home", classmethod(lambda cls: tmp_path))
    assert lab.embedding_cache_dir({}) == tmp_path / ".cache" / "cuga" / "fastembed"


def test_report_for_a_clean_run_states_the_limit():
    outcome = {"answer": "x", "error": None, "receipt": None, "tool_calls": [], "blocked": []}
    out = lab.report(outcome, [{"item": "model", "ready": False, "where": "/w", "how": "do it"}])
    assert "none => this run needed nothing" in out
    assert "[ ] model" in out and "-> do it" in out
    assert "only this process" in out


def test_main_refuses_another_profile_and_saves_the_report(monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="hosted", model_name="m"))
    with pytest.raises(SystemExit) as stop:
        lab.main([])
    assert "scripts/use-profile.sh local" in str(stop.value)

    saved = []
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="local", model_name="m"))
    monkeypatch.setattr(lab, "run", lambda coro: (coro.close(), {
        "answer": "a", "error": None, "receipt": None, "tool_calls": [], "blocked": []})[1])
    monkeypatch.setattr("harness_core.io_utils.write_output", lambda name, content: saved.append(name) or tmp_path / name)
    lab.main([])
    assert saved == ["labA1_airgap_report.txt"]


@pytest.mark.live
def test_live_drill_has_no_outside_connection():
    outcome = run(lab.drill(lab_settings()), timeout=900)
    assert outcome["error"] is None, outcome["error"]
    assert outcome["blocked"] == []
    assert outcome["receipt"] is not None and outcome["receipt"].llm_calls >= 1
    assert outcome["tool_calls"], "the model must have used the tool"
