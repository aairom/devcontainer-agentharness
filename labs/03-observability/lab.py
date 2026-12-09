"""Lab 3 - Observability: see inside a run instead of trusting the answer.

Two built-in views, both switched on with feature flags:
- run receipt: models, tokens, LLM calls, tool calls and timings of one run (``result.receipt``);
- tracker: a JSON trajectory with every internal step and the prompts behind it.

``cuga viz`` (the official trajectory viewer) needs the ``cuga-viz`` package, which is not published on PyPI, so
this lab prints the same step timeline as text and saves it to ``output/``.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from harness_core.cuga_factory import build_agent
from harness_core.demo_tools import get_account_revenue
from harness_core.io_utils import write_output
from harness_core.lab_support import (
    feature_flags,
    find_trajectory_file,
    format_trajectory,
    lab_settings,
    run,
    summarize_trajectory,
)

QUESTION = "What is the annual revenue of the Acme account?"
EXPERIMENT = "lab3_see_inside"


async def observed_run(settings: Any, trajectory_dir: str | Path, question: str = QUESTION, sdk: Any | None = None) -> dict[str, Any]:
    """Run one question with receipt and tracker on. Returns the result, the receipt and the trajectory file."""
    with feature_flags(run_receipt=True, tracker_enabled=True):
        # Imported late on purpose: the tracker reads the flags above when it is first used.
        from cuga.backend.activity_tracker.tracker import ActivityTracker

        tracker = ActivityTracker()  # a process-wide singleton
        tracker.set_base_dir(str(trajectory_dir))
        # Without a session id the file is literally named ".json" and stays hidden.
        tracker.generate_session_id()
        tracker.start_experiment(task_ids=["lab3"], experiment_name=EXPERIMENT, description="Lab 3")
        # start_experiment does not return the folder; it is <base dir>/<tracker.experiment_folder>.
        experiment_dir = Path(trajectory_dir) / tracker.experiment_folder
        agent = build_agent(settings, tools=[get_account_revenue], execution_mode="function_calling", sdk=sdk)
        result = await agent.invoke(question, track_tool_calls=True)
    return {"result": result, "receipt": result.receipt, "trajectory": find_trajectory_file(experiment_dir)}


def report(outcome: dict[str, Any]) -> str:
    """Text report: answer, receipt, and the step timeline from the trajectory."""
    result, receipt, trajectory = outcome["result"], outcome["receipt"], outcome["trajectory"]
    parts = [f"Answer: {result}", "", "Run receipt:", str(receipt) if receipt else "(no receipt: flag not active)", ""]
    if trajectory is None:
        parts.append("Trajectory: (no file was written)")
    else:
        parts += [f"Trajectory: {trajectory.name}", format_trajectory(summarize_trajectory(trajectory))]
    return "\n".join(parts)


def main() -> None:
    settings = lab_settings()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}\nQuestion: {QUESTION}\n")
    with tempfile.TemporaryDirectory() as scratch:
        outcome = run(observed_run(settings, scratch))
        text_report = report(outcome)
        print(text_report)
        saved = write_output("lab3_report.txt", text_report)
        if outcome["trajectory"] is not None:
            write_output("lab3_trajectory.json", outcome["trajectory"].read_bytes())
    print(f"\nSaved: {saved} (and the raw trajectory next to it)")


if __name__ == "__main__":
    main()
