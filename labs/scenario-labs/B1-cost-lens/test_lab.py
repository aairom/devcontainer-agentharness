"""Lab B1 offline test: two scripted fake 'models' on one server, compared through the real run receipt."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("labB1", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _settings(fake, **extra):
    return load_settings(env={
        "HARNESS_PROFILE": "hosted", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "model-a", **extra,
    })


def test_measure_two_models_gives_two_comparable_rows():
    script = [tool_call("get_account_revenue", account="Acme"), text("1.2M"),
              tool_call("get_account_revenue", account="Acme"), text("1.2M")]
    with FakeLLM(script, models=["model-a", "model-b"]) as fake:
        settings = _settings(fake)

        async def go():
            return [await lab.measure(settings, "model-a"), await lab.measure(settings, "model-b")]

        rows = run(go(), timeout=300)
    assert [r["model"] for r in rows] == ["model-a", "model-b"]
    for row in rows:
        assert row["error"] is None and row["used_tool"] is True
        assert row["llm_calls"] == 2 and row["tool_calls"] == 1
        assert row["total_tokens"] is not None
    table = lab.format_table(rows)
    assert "model-a" in table and "model-b" in table
    assert "not money" in table


def test_a_failing_model_becomes_a_row_not_a_crash():
    with FakeLLM([]) as fake:
        row = run(lab.measure(_settings(fake), "model-a", sdk=SimpleNamespace(CugaAgent=_boom)), timeout=30)
    assert "boom" in row["error"]
    assert "boom" in lab.format_table([row])


def _boom(**_kwargs):
    raise RuntimeError("boom")


def test_pick_models_needs_a_distinct_second_model():
    settings = SimpleNamespace(model_name="a", env={})
    assert lab.pick_models(settings, ["--model-b", "b"]) == ["a", "b"]
    assert lab.pick_models(SimpleNamespace(model_name="a", env={"MODEL_NAME_B": "c"}), []) == ["a", "c"]
    for bad in ([], ["--model-b", "a"], ["--model-b"]):
        with pytest.raises(SystemExit) as stop:
            lab.pick_models(settings, bad)
        assert "MODEL_NAME_B" in str(stop.value)
    with pytest.raises(SystemExit):
        lab.pick_models(SimpleNamespace(model_name="a", env={"MODEL_NAME_B": "changeme-model-name"}), [])


def test_price_arguments_and_estimate():
    assert lab.price_args(["--price-in", "2", "--price-out", "8"]) == (2.0, 8.0)
    assert lab.price_args([]) == (None, None)
    row = {"model": "m", "input_tokens": 1_000_000, "output_tokens": 500_000}
    assert lab.estimate(row, 2.0, 8.0) == pytest.approx(6.0)
    assert lab.estimate(row, None, 8.0) is None
    assert lab.estimate({"model": "m", "input_tokens": None}, 2.0, 8.0) is None


def test_table_flags_a_model_that_skipped_the_tool_and_shows_estimates():
    rows = [{"model": "lazy", "error": None, "used_tool": False, "llm_calls": 1, "tool_calls": 0, "input_tokens": 10,
             "output_tokens": 5, "total_tokens": 15, "wall_time_s": 1.25}]
    table = lab.format_table(rows, 1.0, 1.0)
    assert "answered without calling the tool" in table
    assert "est. cost" in table and "0.000015" in table
    assert "1.2" in table


def test_main_refuses_another_profile(monkeypatch):
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="local", model_name="m", env={}))
    with pytest.raises(SystemExit) as stop:
        lab.main([])
    assert "scripts/use-profile.sh hosted" in str(stop.value)


def test_main_runs_and_saves(monkeypatch, tmp_path):
    saved = []
    monkeypatch.setattr(lab, "lab_settings", lambda: SimpleNamespace(profile="local", model_name="a", env={}))
    monkeypatch.setattr(lab, "run", lambda coro: (coro.close(), [{"model": "a", "error": None, "used_tool": True}])[1])
    monkeypatch.setattr("harness_core.io_utils.write_output", lambda name, content: saved.append(name) or tmp_path / name)
    lab.main(["--any-profile", "--model-b", "b"])
    assert saved == ["labB1_cost_lens.txt"]


@pytest.mark.live
def test_live_two_models_both_use_the_tool(monkeypatch):
    settings = lab_settings()
    models = lab.pick_models(settings, [])

    async def go():
        return [await lab.measure(settings, model) for model in models]

    rows = run(go(), timeout=1200)
    for row in rows:
        assert row["error"] is None, row
        assert row["used_tool"] is True, row
        assert row["total_tokens"] and row["llm_calls"] >= 2
