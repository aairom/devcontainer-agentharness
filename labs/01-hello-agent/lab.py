"""Lab 1 - Hello agent: the same task as Lab 0, but the loop is now CUGA's job.

What you stop writing: the message list, the tool schema, the tool dispatch and the stop condition.
What you still decide: the tools, the instructions and the execution mode.
"""
from __future__ import annotations

from typing import Any

from harness_core.cuga_factory import build_agent
from harness_core.demo_tools import get_account_revenue
from harness_core.lab_support import lab_settings, run

QUESTION = "What is the annual revenue of the Acme account?"


async def ask(settings: Any, question: str = QUESTION, sdk: Any | None = None) -> Any:
    """Build the agent and run one question. ``track_tool_calls`` records every tool call on the result."""
    agent = build_agent(
        settings,
        tools=[get_account_revenue],
        # function_calling needs at least one tool (it fails closed without); codeact is for tool-less agents.
        execution_mode="function_calling",
        sdk=sdk,
    )
    return await agent.invoke(question, track_tool_calls=True)


def describe(result: Any) -> str:
    """Human-readable summary: the answer, then each tool call the harness executed."""
    lines = [f"Answer: {result}"]
    if result.error:
        lines.append(f"Error: {result.error}")
    for call in result.tool_calls or []:
        lines.append(f"Tool call: {call['name']}({call.get('arguments')}) -> {call['result']}")
    if not result.tool_calls:
        lines.append("Tool call: (none - the model answered without using a tool)")
    return "\n".join(lines)


def main() -> None:
    settings = lab_settings()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}\nQuestion: {QUESTION}\n")
    print("Building the agent (takes about 10 s) and asking ...")
    print(describe(run(ask(settings))))


if __name__ == "__main__":
    main()
