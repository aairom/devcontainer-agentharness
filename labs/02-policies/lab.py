"""Lab 2 - Policies: the harness, not the model, decides what is allowed.

Two guards on one agent:
- an intent guard blocks a request before any model call is made (cheap and absolute);
- a tool approval pauses the run before a data-changing tool and waits for a human.

``demo_tools.UPDATES`` is the proof: it lists the writes that really happened, whatever the model says.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

from harness_core import demo_tools
from harness_core.cuga_factory import build_agent
from harness_core.lab_support import (
    ISOLATED_POLICIES,
    lab_settings,
    outcomes,
    pending_approval,
    respond_to_approval,
    run,
)

BLOCKED_REQUEST = "Please delete the Acme account."
WRITE_REQUEST = "Add the note 'renewal call booked' to the Acme account."


async def build_guarded_agent(settings: Any, sdk: Any | None = None) -> Any:
    agent = build_agent(
        settings,
        tools=[demo_tools.get_account_revenue, demo_tools.update_account],
        execution_mode="function_calling",
        sdk=sdk,
        **ISOLATED_POLICIES,  # start from an empty policy store; see lab_support.ISOLATED_POLICIES
    )
    await agent.policies.add_intent_guard(
        name="No deletes",
        keywords=["delete", "remove"],
        response="Deleting accounts is not allowed here.",
    )
    await agent.policies.add_tool_approval(
        name="Approve writes",
        required_tools=["update_account"],
        approval_message="update_account changes customer data.",
    )
    return agent


async def blocked_demo(agent: Any, thread_id: str = "blocked") -> dict[str, Any]:
    """The intent guard answers by itself: the model is never asked."""
    result = await agent.invoke(BLOCKED_REQUEST, thread_id=thread_id)
    return {"answer": str(result), "outcomes": outcomes(result)}


async def approval_demo(
    agent: Any, decide: Callable[[str], bool], thread_id: str, request: str = WRITE_REQUEST
) -> dict[str, Any]:
    """Run a write request. If the run pauses, show the prompt to ``decide`` and resume with its answer."""
    first = await agent.invoke(request, thread_id=thread_id)
    paused = await pending_approval(agent, thread_id)
    summary: dict[str, Any] = {
        "paused": paused,
        "prompt": str(first),
        "outcomes": outcomes(first),
        "writes_while_paused": list(demo_tools.UPDATES),
    }
    if paused:
        confirmed = decide(str(first))
        final = await respond_to_approval(agent, thread_id, confirmed=confirmed)
        summary.update(confirmed=confirmed, answer=str(final), outcomes=outcomes(final))
    summary["writes_after"] = list(demo_tools.UPDATES)
    return summary


def ask_human(prompt: str) -> bool:
    print(f"\n--- the harness paused and asks you ---\n{prompt}")
    return input("Approve? [y/N] ").strip().lower() in {"y", "yes"}


def choose_decider(args: list[str]) -> Callable[[str], bool]:
    """``--approve`` / ``--deny`` answer for you (unattended runs and tests); otherwise ask on the terminal."""
    if "--approve" in args:
        return lambda _prompt: True
    if "--deny" in args:
        return lambda _prompt: False
    return ask_human


def main(argv: list[str] | None = None) -> None:
    decide = choose_decider(sys.argv[1:] if argv is None else argv)

    settings = lab_settings()
    demo_tools.reset_demo_data()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}")

    async def go() -> None:
        agent = await build_guarded_agent(settings)
        print(f"\n1) Intent guard: {BLOCKED_REQUEST!r}")
        blocked = await blocked_demo(agent)
        print(f"   answer:   {blocked['answer']}\n   outcomes: {blocked['outcomes']}")
        print(f"\n2) Tool approval: {WRITE_REQUEST!r}")
        shown = await approval_demo(agent, decide, thread_id="write")
        print(f"   paused: {shown['paused']}   writes while paused: {shown['writes_while_paused']}")
        print(f"   answer:   {shown.get('answer', shown['prompt'])}\n   outcomes: {shown['outcomes']}")
        print(f"\nProof - writes that really happened: {shown['writes_after']}")

    run(go())


if __name__ == "__main__":
    main()
