"""Scenario lab A1 (profile: local) - Air-gap drill: prove the harness works with the outside world switched off.

The drill runs the Lab 1 task with the Lab 3 run receipt inside ``harness_core.airgap.air_gap()``. The guard refuses
every connection that leaves this machine or its local network and records the tries, so "it works offline" becomes
evidence (``blocked`` is empty) instead of a feeling.

Two honest limits, repeated in the README:
- the guard only sees this Python process; the real test is unplugging the network cable;
- it cannot tell you what a feature *would* download. ``preload_report`` lists the model downloads seen in this
  project (policy matching and Lab 6) and whether they are already on disk.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from harness_core.airgap import air_gap
from harness_core.cuga_factory import build_agent
from harness_core.demo_tools import get_account_revenue
from harness_core.lab_support import feature_flags, lab_settings, require_profile, run

PROFILE = "local"
QUESTION = "What is the annual revenue of the Acme account?"
EMBEDDING_MODEL_DIR = "models--intfloat--multilingual-e5-small"  # Lab 6 knowledge
POLICY_MODEL_DIR = "models--Qdrant--bge-small-en-v1.5-onnx-Q"  # policy matching (Labs 2, 4, 5, C1) and every agent


def embedding_cache_dir(env: dict[str, str] | None = None) -> Path:
    """Where CUGA keeps the Lab 6 embedding model: ``FASTEMBED_CACHE_PATH`` or ``~/.cache/cuga/fastembed``."""
    source = os.environ if env is None else env
    return Path(source.get("FASTEMBED_CACHE_PATH") or Path.home() / ".cache" / "cuga" / "fastembed")


def _has_model(folder: Path) -> bool:
    return any(folder.glob("snapshots/*/*.onnx")) or any(folder.glob("snapshots/*/onnx/*.onnx"))


def preload_report(cache_dir: Path | None = None) -> list[dict[str, Any]]:
    """What must be on disk before the network goes away. Only items seen being fetched in this project are listed."""
    base = cache_dir or embedding_cache_dir()
    return [
        {
            "item": "Policy-matching embedding model (BAAI/bge-small-en-v1.5, small): loaded by every agent",
            "ready": _has_model(base / POLICY_MODEL_DIR),
            "where": str(base / POLICY_MODEL_DIR),
            "how": "run any lab once while online (an empty cache made the guard record huggingface.co)",
        },
        {
            "item": "Lab 6 embedding model (intfloat/multilingual-e5-small, about 190 MB)",
            "ready": _has_model(base / EMBEDDING_MODEL_DIR),
            "where": str(base / EMBEDDING_MODEL_DIR),
            "how": "run Lab 6 once while online (or copy the folder from another machine)",
        },
    ]


async def drill(settings: Any, question: str = QUESTION, sdk: Any | None = None) -> dict[str, Any]:
    """Run the Lab 1 task with a receipt inside the air gap. A failure is reported, not raised: it is the lesson."""
    outcome: dict[str, Any] = {"answer": None, "error": None, "receipt": None, "tool_calls": []}
    with air_gap() as gate, feature_flags(run_receipt=True):
        try:
            agent = build_agent(settings, tools=[get_account_revenue], execution_mode="function_calling", sdk=sdk)
            result = await agent.invoke(question, track_tool_calls=True)
            outcome.update(answer=str(result), error=result.error, receipt=result.receipt, tool_calls=result.tool_calls or [])
        except Exception as exc:  # noqa: BLE001 - whatever went wrong inside the air gap is the finding
            outcome["error"] = f"{type(exc).__name__}: {exc}"
    outcome["blocked"] = list(gate.blocked)
    return outcome


def report(outcome: dict[str, Any], preload: list[dict[str, Any]]) -> str:
    lines = ["Air-gap drill (in-process guard, local and private-network addresses allowed)", ""]
    lines.append(f"Answer: {outcome['answer']}")
    if outcome["error"]:
        lines.append(f"Error:  {outcome['error']}")
    lines.append(f"Tool calls: {len(outcome['tool_calls'])}")
    lines += ["", "Run receipt:", str(outcome["receipt"]) if outcome["receipt"] else "(no receipt)", ""]
    blocked = outcome["blocked"]
    if blocked:
        lines.append(f"Blocked connection attempts ({len(blocked)}): {', '.join(blocked)}")
        lines.append("=> something in this run wanted the outside world. Find it before you go offline.")
    else:
        lines.append("Blocked connection attempts: none => this run needed nothing from outside the local network.")
    lines += ["", "Preload checklist (needed before the cable is pulled):"]
    for item in preload:
        lines.append(f"  [{'x' if item['ready'] else ' '}] {item['item']}")
        lines.append(f"        {item['where']}")
        if not item["ready"]:
            lines.append(f"        -> {item['how']}")
    lines += ["", "Limit: the guard sees only this process. The real drill is turning Wi-Fi off and running it again."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    from harness_core.io_utils import write_output

    settings = lab_settings()
    require_profile(settings, PROFILE, allow_other="--any-profile" in args, lab="Lab A1")
    print(f"Profile: {settings.profile}   Model: {settings.model_name}\nQuestion: {QUESTION}\n")
    text_report = report(run(drill(settings)), preload_report())
    print(text_report)
    print(f"\nSaved: {write_output('labA1_airgap_report.txt', text_report)}")


if __name__ == "__main__":
    main()
