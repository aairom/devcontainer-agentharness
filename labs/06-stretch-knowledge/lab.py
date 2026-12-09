"""Lab 6 (stretch) - Knowledge: answer questions from your own documents, with citations.

The agent gets one extra tool, ``knowledge_search_knowledge``, backed by CUGA's knowledge engine: documents are split
into chunks, each chunk becomes a vector, and a question retrieves the closest chunks. The answer cites them as
``[1]``, ``[2]`` and ``result.sources`` says which file and section each number points to.

Documents come from ``input/`` (read recursively). When ``input/`` has nothing usable the lab falls back to the two
small files in ``sample/`` so it always runs. The vector store lives in a temporary folder, so each run starts clean
and nothing is written to ``.cuga/``.

The first run downloads a small embedding model (about 190 MB, cached afterwards); see the README.
"""
from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from harness_core.cuga_factory import build_agent
from harness_core.io_utils import iter_input_files, write_output
from harness_core.lab_support import ISOLATED_POLICIES, lab_settings, run

SAMPLE_DIR = Path(__file__).with_name("sample")
# Formats the knowledge engine can read without extra packages.
DOCUMENT_SUFFIXES = {".md", ".txt", ".pdf", ".docx", ".html"}
QUESTION = "What is the daily meal allowance, and who has to approve a business class flight?"
ENV_PREFIX = "DYNACONF_KNOWLEDGE__"


@contextmanager
def knowledge_settings(persist_dir: str | Path) -> Iterator[None]:
    """Switch the knowledge engine on and point its store at ``persist_dir`` (restored afterwards).

    Like the feature flags in Lab 3, CUGA reads these once when ``cuga.config`` is first imported, so the live
    setting is changed as well as the environment variable.
    """
    wanted = {"enabled": "true", "persist_dir": str(persist_dir)}
    old_env = {name: os.environ.get(ENV_PREFIX + name.upper()) for name in wanted}
    for name, value in wanted.items():
        os.environ[ENV_PREFIX + name.upper()] = value
    old_live: dict[str, Any] = {}
    live = "cuga.config" in sys.modules
    if live:
        from cuga.config import settings

        for name, value in wanted.items():
            old_live[name] = settings.get(f"knowledge.{name}", None)
            settings.set(f"knowledge.{name}", True if name == "enabled" else value)
    try:
        yield
    finally:
        for name, previous in old_env.items():
            if previous is None:
                os.environ.pop(ENV_PREFIX + name.upper(), None)
            else:
                os.environ[ENV_PREFIX + name.upper()] = previous
        if live:
            from cuga.config import settings

            for name, previous in old_live.items():
                settings.set(f"knowledge.{name}", previous)


def collect_documents(input_dir: str | Path | None = None, sample_dir: str | Path = SAMPLE_DIR) -> tuple[list[Path], str]:
    """Documents to index and where they came from: ``input/`` if it has any, else the bundled samples."""
    found = iter_input_files(input_dir, DOCUMENT_SUFFIXES)
    if found:
        return found, "input/"
    return iter_input_files(sample_dir, DOCUMENT_SUFFIXES), "labs/06-stretch-knowledge/sample/"


def build_knowledge_agent(settings: Any, sdk: Any | None = None) -> Any:
    """An agent whose only tool is the knowledge search, with numbered citations switched on.

    ``function_calling`` is required: in the default mode a small model (granite4.2) printed the tool call as its
    answer instead of running it, so nothing was searched and nothing was cited.
    """
    return build_agent(
        settings, tools=[], execution_mode="function_calling", enable_knowledge=True, enable_citations=True,
        sdk=sdk, **ISOLATED_POLICIES,
    )


async def ingest_documents(agent: Any, files: list[Path]) -> list[str]:
    """Index each file for the agent. Returns the file names; raises if the engine could not index one."""
    names = []
    for path in files:
        report = await agent.knowledge.ingest(str(path), scope="agent")
        if report.get("failed_files"):
            raise RuntimeError(f"could not index {path.name}: {report}")
        names.append(path.name)
    return names


async def answer_with_citations(agent: Any, question: str = QUESTION) -> Any:
    """Ask one question; the result carries ``answer`` and ``sources``."""
    return await agent.invoke(question, track_tool_calls=True)


def format_report(question: str, result: Any, origin: str, indexed: list[str]) -> str:
    """Question, answer and the numbered source list as text."""
    lines = [f"Documents ({origin}): {', '.join(indexed) or '(none)'}", f"Question: {question}", "", f"Answer: {result.answer}"]
    if result.error:
        lines.append(f"Error: {result.error}")
    lines += ["", "Sources:"]
    if not result.sources:
        lines.append("  (none - the answer did not cite a document)")
    for source in result.sources:
        where = source.get("section_path") or "-"
        snippet = " ".join(str(source.get("snippet", "")).split())[:90]
        lines.append(f"  [{source['n']}] {source['filename']} > {where}  (score {source.get('score', 0):.2f})")
        lines.append(f"      {snippet}")
    return "\n".join(lines)


async def run_lab(settings: Any, store_dir: str | Path, question: str = QUESTION, input_dir: str | Path | None = None,
                  sdk: Any | None = None) -> str:
    """Index the documents into a fresh store, ask the question, return the text report."""
    files, origin = collect_documents(input_dir)
    with knowledge_settings(store_dir):
        agent = build_knowledge_agent(settings, sdk=sdk)
        try:
            indexed = await ingest_documents(agent, files)
            result = await answer_with_citations(agent, question)
        finally:
            await agent.aclose()
    return format_report(question, result, origin, indexed)


def main() -> None:
    settings = lab_settings()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}")
    print("Indexing documents (the first run downloads the embedding model)...\n")
    with tempfile.TemporaryDirectory() as store:
        report = run(run_lab(settings, store), timeout=1200)
    print(report)
    print(f"\nSaved: {write_output('lab6_answer.txt', report)}")


if __name__ == "__main__":
    main()
