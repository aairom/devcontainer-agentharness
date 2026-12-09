"""Lab 6 (stretch) - Knowledge: answer questions from your own documents, with citations.

The agent gets one extra tool, ``knowledge_search_knowledge``, backed by CUGA's knowledge engine: documents are split
into chunks, each chunk becomes a vector, and a question retrieves the closest chunks. The answer cites them as
``[1]``, ``[2]`` and ``result.sources`` says which file and section each number points to.

Documents come from ``input/`` (read recursively). When ``input/`` has nothing usable the lab falls back to the two
small files in ``sample/`` so it always runs. The vector store lives in a temporary folder, so each run starts clean
and nothing is written to ``.cuga/``.

The first run downloads a small embedding model (about 190 MB, cached afterwards); see the README.

Retrieve first: before the model is asked anything, the harness itself searches the store (``retrieve_first``) and puts
the best chunks into the prompt. The agent keeps the search tool, so it can look again and CUGA can still number the
sources it cites.

Scope of this lab, on purpose:
- ephemeral: the store is a temporary folder that is deleted when the run ends; nothing persists;
- no upload: documents come only from ``input/`` (recursively) or the bundled ``sample/`` files;
- no quality metrics: checking that a citation supports its claim is a manual checkpoint (see the README);
- fastembed only. CUGA can also embed with huggingface, openai, ollama, openrouter or litellm and can keep its store in
  Postgres in production. None of that is activated or tested here. Those providers would send your text to another
  service, which this lab avoids; the local store is already a SQLite vector file inside the temporary folder.
"""
from __future__ import annotations

import os
import re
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
RETRIEVE_LIMIT = 3  # chunks the harness puts in front of the model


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


async def retrieve_first(agent: Any, question: str, limit: int = RETRIEVE_LIMIT) -> list[dict[str, Any]]:
    """Harness-side retrieval: runs before the model sees the question. Each chunk has filename, section_path, score, text."""
    return await agent.knowledge.search(question, scope="agent", limit=limit)


def context_block(chunks: list[dict[str, Any]]) -> str:
    """The retrieved chunks as numbered prompt text. Empty string when nothing was found."""
    if not chunks:
        return ""
    lines = ["Context retrieved from the documents (answer only from it and cite the bracket number, for example [1]):"]
    for number, chunk in enumerate(chunks, 1):
        where = chunk.get("section_path") or "-"
        lines.append(f"[{number}] {chunk.get('filename', '?')} > {where}: {' '.join(str(chunk.get('text', '')).split())}")
    return "\n".join(lines)


def cited_numbers(answer: str, available: int) -> list[int]:
    """Bracket numbers the answer uses that point at a retrieved chunk (``[1]``..``[available]``), in order, without repeats."""
    seen: list[int] = []
    for match in re.finditer(r"\[(\d+)\]", answer or ""):
        number = int(match.group(1))
        if 1 <= number <= available and number not in seen:
            seen.append(number)
    return seen


async def answer_with_citations(agent: Any, question: str = QUESTION, chunks: list[dict[str, Any]] | None = None) -> Any:
    """Ask one question, with the pre-retrieved context in the prompt; the result carries ``answer`` and ``sources``."""
    context = context_block(chunks or [])
    prompt = f"{question}\n\n{context}" if context else question
    return await agent.invoke(prompt, track_tool_calls=True)


def format_report(question: str, result: Any, origin: str, indexed: list[str], retrieved: list[dict[str, Any]] | None = None) -> str:
    """Question, what the harness retrieved before the model ran, the answer and the numbered source list as text."""
    lines = [f"Documents ({origin}): {', '.join(indexed) or '(none)'}", f"Question: {question}", ""]
    if retrieved is not None:
        lines.append("Retrieved before the model was asked:")
        for number, chunk in enumerate(retrieved, 1):
            lines.append(f"  ({number}) {chunk.get('filename', '?')} > {chunk.get('section_path') or '-'}  (score {chunk.get('score', 0):.2f})")
        if not retrieved:
            lines.append("  (nothing found)")
        lines.append("")
    lines.append(f"Answer: {result.answer}")
    if result.error:
        lines.append(f"Error: {result.error}")
    lines += ["", "Sources:"]
    if not result.sources and retrieved:
        # Pre-retrieved context has no CUGA cite ids, so map the [n] the model wrote back to the chunks it was given.
        for number in cited_numbers(str(result.answer), len(retrieved)):
            chunk = retrieved[number - 1]
            lines.append(f"  [{number}] {chunk.get('filename', '?')} > {chunk.get('section_path') or '-'}  (score {chunk.get('score', 0):.2f})")
            lines.append(f"      {' '.join(str(chunk.get('text', '')).split())[:90]}")
        if not cited_numbers(str(result.answer), len(retrieved)):
            lines.append("  (none - the answer did not cite a retrieved chunk)")
    elif not result.sources:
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
            retrieved = await retrieve_first(agent, question)
            result = await answer_with_citations(agent, question, retrieved)
        finally:
            await agent.aclose()
    return format_report(question, result, origin, indexed, retrieved)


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
