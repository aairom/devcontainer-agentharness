"""Helpers shared by the labs: settings, CUGA feature flags, human approval, trajectory summaries.

Everything CUGA-specific that is awkward or easy to get wrong lives here once, with the reason in a comment:
- ``cuga.config`` reads feature flags when it is first imported, so setting an environment variable afterwards is
  silently ignored. ``feature_flags`` sets both the variable and the live setting, and restores them afterwards.
- A run that needs human approval stops with ``state.next`` set; ``respond_to_approval`` resumes it.
- ``cuga viz`` needs the ``cuga-viz`` package, which is not on PyPI, so trajectories are summarized here instead.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Coroutine, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ProfileError, Settings, load_settings
from .io_utils import project_root
from .preflight import run_preflight

APPROVAL_ACTION_ID = "tool_approval"
# CUGA persists policies twice (a .cuga/*.md file and a shared sqlite db) and reloads them on the next start, so a
# guard added by an earlier run silently applies to this one. Labs start from an empty policy store and write nothing.
ISOLATED_POLICIES: dict[str, Any] = {
    "reset_policy_storage": True,
    "filesystem_sync": False,
    "auto_load_policies": False,
}
ENV_PREFIX = "DYNACONF_ADVANCED_FEATURES__"


def lab_settings(preflight: bool = True, root: str | Path | None = None) -> Settings:
    """Settings for a lab run from the project's ``.env`` (``.env`` wins over a stale container environment).

    With ``preflight`` (default) a broken setup exits with the same actionable message as ``scripts/smoke_llm.sh``.
    """
    base = Path(root) if root is not None else project_root()
    try:
        settings = load_settings(env_file=base / ".env", prefer_file=True)
    except ProfileError as exc:
        raise SystemExit(f"ERROR: {exc}") from exc
    if preflight:
        report = run_preflight(settings)
        for note in report.notes:
            print(f"[note] {note}", file=sys.stderr)
        if not report.ok:
            raise SystemExit(f"{report.format()}\n\nFix .env or run scripts/smoke_llm.sh for details.")
    return settings


def require_profile(settings: Settings, expected: str, allow_other: bool = False, lab: str = "this lab") -> None:
    """Scenario labs belong to one backend: exit with an explanation under another, unless ``allow_other``.

    ``allow_other`` (the ``--any-profile`` flag of the scenario labs) keeps the lab usable for a dry run on a different
    backend, with a visible note that the result does not show what the lab is about.
    """
    if settings.profile == expected:
        return
    message = f"{lab} is a '{expected}' scenario lab, but the active profile is '{settings.profile}'."
    if not allow_other:
        raise SystemExit(f"ERROR: {message} Run scripts/use-profile.sh {expected}, or add --any-profile for a dry run.")
    print(f"[note] {message} Continuing because of --any-profile.", file=sys.stderr)


_LOOP: asyncio.AbstractEventLoop | None = None


def run(coro: Coroutine[Any, Any, Any], timeout: float = 600.0) -> Any:
    """Run one coroutine to completion with an overall time limit (small local models can be slow).

    One event loop is kept for the whole process: CUGA caches its model client, which stays bound to the loop it
    was created in, so a fresh ``asyncio.run`` per call fails with "Event loop is closed" on the second agent.
    """
    global _LOOP
    if _LOOP is None or _LOOP.is_closed():
        _LOOP = asyncio.new_event_loop()
    return _LOOP.run_until_complete(asyncio.wait_for(coro, timeout))


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


@contextmanager
def feature_flags(**flags: bool) -> Iterator[None]:
    """Temporarily set ``advanced_features.<name>`` (for example ``run_receipt=True, tracker_enabled=True``)."""
    old_env = {name: os.environ.get(ENV_PREFIX + name.upper()) for name in flags}
    old_live: dict[str, Any] = {}
    for name, value in flags.items():
        os.environ[ENV_PREFIX + name.upper()] = _bool_text(value)
    live = "cuga.config" in sys.modules
    if live:
        from cuga.config import settings  # already imported: only the live object is consulted from now on

        for name, value in flags.items():
            old_live[name] = getattr(settings.advanced_features, name, None)
            settings.set(f"advanced_features.{name}", value)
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
                settings.set(f"advanced_features.{name}", previous)


async def pending_approval(agent: Any, thread_id: str) -> bool:
    """True when the thread stopped to ask a human (the graph still has a node to run)."""
    state = await agent.graph.aget_state({"configurable": {"thread_id": thread_id}})
    return bool(state.next)


async def respond_to_approval(agent: Any, thread_id: str, confirmed: bool, **invoke_kwargs: Any) -> Any:
    """Resume a paused run with the human's decision. ``confirmed=False`` cancels the guarded call."""
    from cuga.backend.cuga_graph.nodes.human_in_the_loop.followup_model import ActionResponse, ActionType

    decision = ActionResponse(
        action_id=APPROVAL_ACTION_ID,
        response_type=ActionType.CONFIRMATION,
        confirmed=confirmed,
        timestamp=datetime.now().isoformat(),
    )
    return await agent.invoke(None, thread_id=thread_id, action_response=decision, **invoke_kwargs)


def outcomes(result: Any) -> list[str]:
    """Policy decisions of a result as readable ``stage:outcome`` strings."""
    return [f"{d.stage.value}:{d.outcome.value}" for d in result.policy_decisions]


def find_trajectory_file(experiment_dir: str | Path) -> Path | None:
    """The per-run trajectory JSON inside an experiment folder (not ``results.json`` / ``metadata.json``)."""
    skip = {"results.json", "metadata.json"}
    candidates = sorted(
        p for p in Path(experiment_dir).glob("*.json") if p.name not in skip and not p.name.startswith(".")
    )
    return candidates[0] if candidates else None


def summarize_trajectory(path: str | Path, width: int = 100) -> list[dict[str, Any]]:
    """One row per recorded step: ``{n, name, prompts, preview}`` (what ``cuga viz`` would draw as a timeline)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for index, step in enumerate(data.get("steps", []), start=1):
        preview = " ".join(str(step.get("data") or "").split())
        rows.append({
            "n": index,
            "name": step.get("name", ""),
            "prompts": len(step.get("prompts") or []),
            "preview": preview if len(preview) <= width else preview[: width - 3] + "...",
        })
    return rows


def format_trajectory(rows: list[dict[str, Any]]) -> str:
    """Fixed-width text table of ``summarize_trajectory`` rows."""
    if not rows:
        return "(no steps recorded)"
    name_width = max(len(r["name"]) for r in rows)
    return "\n".join(
        f"{r['n']:>2}  {r['name']:<{name_width}}  prompts={r['prompts']}  {r['preview']}" for r in rows
    )
