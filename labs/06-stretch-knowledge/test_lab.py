"""Lab 6 offline test: real CUGA knowledge engine and agent, scripted fake model; one opt-in live check.

The first run needs the embedding model (downloaded once, then cached); it is the only thing that is not offline.
"""
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_core.config import load_settings
from harness_core.fake_llm import FakeLLM, text, tool_call
from harness_core.lab_support import lab_settings, run

_spec = importlib.util.spec_from_file_location("lab06", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def _settings(fake):
    return load_settings(env={
        "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url, "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
    })


def test_collect_documents_prefers_input_and_reads_it_recursively(tmp_path):
    (tmp_path / "deep" / "er").mkdir(parents=True)
    (tmp_path / "deep" / "er" / "note.md").write_text("hello", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(b"x")
    files, origin = lab.collect_documents(tmp_path)
    assert [f.name for f in files] == ["note.md"]
    assert origin == "input/"


def test_collect_documents_falls_back_to_the_samples(tmp_path):
    files, origin = lab.collect_documents(tmp_path / "missing")
    assert {f.name for f in files} == {"travel_policy.md", "expense_claims.md"}
    assert "sample" in origin


def test_knowledge_settings_are_set_and_restored():
    os.environ.pop("DYNACONF_KNOWLEDGE__ENABLED", None)
    with lab.knowledge_settings("/tmp/some-store"):
        assert os.environ["DYNACONF_KNOWLEDGE__ENABLED"] == "true"
        assert os.environ["DYNACONF_KNOWLEDGE__PERSIST_DIR"] == "/tmp/some-store"
    assert "DYNACONF_KNOWLEDGE__ENABLED" not in os.environ
    assert "DYNACONF_KNOWLEDGE__PERSIST_DIR" not in os.environ


def test_format_report_lists_sources_and_errors():
    source = {"n": 1, "filename": "a.md", "section_path": "Travel", "score": 0.66, "snippet": "meal  is 60"}
    out = lab.format_report("Q?", SimpleNamespace(answer="60 [1]", sources=[source], error=None), "input/", ["a.md"])
    assert "Answer: 60 [1]" in out and "[1] a.md > Travel  (score 0.66)" in out and "meal is 60" in out
    none = lab.format_report("Q?", SimpleNamespace(answer="?", sources=[], error="boom"), "input/", [])
    assert "(none - the answer did not cite a document)" in none and "Error: boom" in none


def test_agent_searches_the_knowledge_and_cites_the_source():
    script = [
        tool_call("knowledge_search_knowledge", query="meal allowance", scope="agent"),
        text("The daily meal allowance is 60 euros [s1]."),
    ]
    with FakeLLM(script) as fake, tempfile.TemporaryDirectory() as store:
        report = run(lab.run_lab(_settings(fake), store, "What is the meal allowance?", input_dir=Path(store) / "none"),
                     timeout=600)
        tool_sets = [sorted(t["function"]["name"] for t in r.get("tools", [])) for r in fake.requests]
    assert "Documents (labs/06-stretch-knowledge/sample/): expense_claims.md, travel_policy.md" in report
    assert "Answer: The daily meal allowance is 60 euros [1]." in report
    assert "[1] travel_policy.md" in report
    assert tool_sets  # the model saw the knowledge tool in at least one request


@pytest.mark.live
def test_live_answer_is_cited():
    with tempfile.TemporaryDirectory() as store:
        report = run(lab.run_lab(lab_settings(), store), timeout=1200)
    # "Sources:" and the file name also appear in the header lines, so check for a real numbered source.
    assert "(none - the answer did not cite a document)" not in report
    assert "[1] travel_policy.md" in report
