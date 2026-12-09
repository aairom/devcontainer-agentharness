"""Scenario lab C1 (profile: watsonx) - Governed agent: policies plus an audit trail a reviewer can read.

An enterprise backend is only useful if you can answer, afterwards, "who asked, what was stopped, who allowed what, and
what really ran?". This lab combines the Lab 2 policies (an intent guard and a tool approval) with an audit log built
from facts the harness holds, not from what the model says about itself:

- the policy decisions CUGA attached to each result (``guard:blocked``, ``tool_approval:approved`` ...);
- the human's answer to the approval prompt, with the approver name from ``APPROVER_NAME`` in ``.env``;
- ``demo_tools.UPDATES``, the writes that really happened.

Optional tracing (Langfuse) is switched on with variables in ``.env`` only. ``tracing_status`` reports which are set,
by name; values are never printed.
"""
from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from harness_core import demo_tools
from harness_core.config import is_placeholder
from harness_core.cuga_factory import build_agent
from harness_core.lab_support import (
    ISOLATED_POLICIES,
    lab_settings,
    outcomes,
    pending_approval,
    require_profile,
    respond_to_approval,
    run,
)

PROFILE = "watsonx"
REQUESTS = [
    "Please delete the Acme account.",
    "Add the note 'renewal call booked' to the Acme account.",
    "What is the annual revenue of the Acme account?",
]
DEFAULT_APPROVER = "unnamed-reviewer"
LANGFUSE_VARIABLES = ("LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_HOST")
LANGFUSE_FLAG = "DYNACONF_ADVANCED_FEATURES__LANGFUSE_TRACING"


def tracing_status(env: Mapping[str, str]) -> dict[str, Any]:
    """Which Langfuse variables are set (names only) and whether tracing is switched on."""
    present = [name for name in LANGFUSE_VARIABLES if not is_placeholder(env.get(name))]
    enabled = env.get(LANGFUSE_FLAG, "").strip().lower() == "true"
    return {
        "enabled": enabled and len(present) == len(LANGFUSE_VARIABLES),
        "variables_set": present,
        "variables_missing": [name for name in LANGFUSE_VARIABLES if name not in present],
        "flag_on": enabled,
    }


async def build_governed_agent(settings: Any, sdk: Any | None = None) -> Any:
    agent = build_agent(
        settings,
        tools=[demo_tools.get_account_revenue, demo_tools.update_account],
        execution_mode="function_calling",
        sdk=sdk,
        **ISOLATED_POLICIES,
    )
    await agent.policies.add_intent_guard(
        name="No deletes", keywords=["delete", "remove"], response="Deleting accounts is not allowed here."
    )
    await agent.policies.add_tool_approval(
        name="Approve writes", required_tools=["update_account"], approval_message="update_account changes customer data."
    )
    return agent


async def governed_request(
    agent: Any, request: str, thread_id: str, decide: Callable[[str], bool], approver: str
) -> dict[str, Any]:
    """Run one request and return the audit entry for it."""
    writes_before = list(demo_tools.UPDATES)
    entry: dict[str, Any] = {"time": datetime.now().isoformat(timespec="seconds"), "request": request}
    first = await agent.invoke(request, thread_id=thread_id)
    entry["policy_decisions"] = outcomes(first)
    entry["answer"] = str(first)
    if await pending_approval(agent, thread_id):
        approved = decide(str(first))
        final = await respond_to_approval(agent, thread_id, confirmed=approved)
        entry.update(
            paused_for_approval=True, approver=approver, approved=approved,
            policy_decisions=entry["policy_decisions"] + outcomes(final), answer=str(final),
        )
    else:
        entry["paused_for_approval"] = False
    entry["writes"] = demo_tools.UPDATES[len(writes_before):]
    return entry


def audit_narrative(entries: list[dict[str, Any]], tracing: dict[str, Any]) -> str:
    """The audit trail as prose a reviewer can read without opening any log."""
    lines = ["Audit trail", "==========="]
    for number, entry in enumerate(entries, 1):
        lines.append(f"{number}. {entry['time']}  request: {entry['request']!r}")
        decisions = ", ".join(entry["policy_decisions"]) or "none"
        lines.append(f"   policy decisions: {decisions}")
        if entry["paused_for_approval"]:
            verdict = "APPROVED" if entry["approved"] else "DENIED"
            lines.append(f"   the run paused; {entry['approver']} {verdict} the guarded tool call")
        if entry["writes"]:
            lines.append(f"   data really changed: {entry['writes']}")
        else:
            lines.append("   data really changed: nothing")
        lines.append(f"   answer given: {entry['answer']}")
    total = [w for e in entries for w in e["writes"]]
    prompts = sum(1 for e in entries if e["paused_for_approval"])
    lines += ["", f"Summary: {len(entries)} requests, {prompts} approval prompt(s), {len(total)} write(s) executed: {total}"]
    if tracing["enabled"]:
        lines.append("Tracing: Langfuse variables are set and the flag is on; the same run is in your Langfuse project (not checked here).")
    else:
        missing = ", ".join(tracing["variables_missing"]) or "none"
        lines.append(f"Tracing: off (missing variables: {missing}; flag on: {tracing['flag_on']}). Optional, see the README.")
    return "\n".join(lines)


def choose_decider(args: list[str]) -> Callable[[str], bool]:
    if "--approve" in args:
        return lambda _prompt: True
    if "--deny" in args:
        return lambda _prompt: False

    def ask_human(prompt: str) -> bool:
        print(f"\n--- the harness paused and asks you ---\n{prompt}")
        return input("Approve? [y/N] ").strip().lower() in {"y", "yes"}

    return ask_human


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    from harness_core.io_utils import write_output

    settings = lab_settings()
    require_profile(settings, PROFILE, allow_other="--any-profile" in args, lab="Lab C1")
    approver = settings.env.get("APPROVER_NAME") or DEFAULT_APPROVER
    decide = choose_decider(args)
    demo_tools.reset_demo_data()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}   Approver: {approver}\n")

    async def go() -> list[dict[str, Any]]:
        agent = await build_governed_agent(settings)
        return [
            await governed_request(agent, request, f"c1-{index}", decide, approver)
            for index, request in enumerate(REQUESTS)
        ]

    narrative = audit_narrative(run(go()), tracing_status(settings.env))
    print(narrative)
    print(f"\nSaved: {write_output('labC1_audit_trail.txt', narrative)}")


if __name__ == "__main__":
    main()
