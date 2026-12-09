"""Lab 4 - Supervisor: one agent that coordinates specialists instead of doing everything itself.

Two specialists, each with ONE tool:
- ``sales``  reads revenue (``get_account_revenue``)
- ``ops``    writes notes  (``update_account``)

The supervisor has no tools. It writes a small Python snippet that calls ``delegate_to_<name>(task)`` and combines the
answers. The trace printed at the end shows which specialist did what, and ``demo_tools.UPDATES`` proves the writes.
"""
from __future__ import annotations

from typing import Any

from harness_core import demo_tools
from harness_core.cuga_factory import build_agent, build_supervisor
from harness_core.lab_support import ISOLATED_POLICIES, lab_settings, run

QUESTION = (
    "Look up the annual revenue of the Acme account, then add a note to Acme saying "
    "'revenue reviewed' and tell me both results."
)


def build_team(settings: Any, sdk: Any | None = None) -> Any:
    """Supervisor over two specialists. Specialists keep their own tools, policies and state."""
    sales = build_agent(
        settings, tools=[demo_tools.get_account_revenue], execution_mode="function_calling", sdk=sdk,
        special_instructions="You are the sales specialist. Look up revenue figures and answer briefly.",
        **ISOLATED_POLICIES,
    )
    ops = build_agent(
        settings, tools=[demo_tools.update_account], execution_mode="function_calling", sdk=sdk,
        special_instructions="You are the operations specialist. Save notes on accounts and confirm briefly.",
        **ISOLATED_POLICIES,
    )
    return build_supervisor(
        settings,
        {"sales": sales, "ops": ops},
        sdk=sdk,
        special_instructions=(
            "Delegate revenue questions to `sales` and note-taking to `ops`. "
            "Call one specialist at a time, then give the user a single combined answer."
        ),
        **ISOLATED_POLICIES,
    )


async def ask_team(supervisor: Any, question: str = QUESTION, thread_id: str = "lab4") -> Any:
    return await supervisor.invoke(question, thread_id=thread_id)


def describe(result: Any) -> str:
    lines = [f"Answer: {result.answer}"]
    if getattr(result, "error", None):
        lines.append(f"Error: {result.error}")
    lines.append(f"Writes that really happened: {demo_tools.UPDATES}")
    return "\n".join(lines)


def main() -> None:
    settings = lab_settings()
    demo_tools.reset_demo_data()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}\nQuestion: {QUESTION}\n")
    print("Building supervisor and two specialists (takes about 20 s) ...")
    supervisor = build_team(settings)
    print(describe(run(ask_team(supervisor))))


if __name__ == "__main__":
    main()
