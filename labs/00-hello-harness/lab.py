"""Lab 0 - Hello harness: the whole idea of an agent harness in about 40 lines, with no framework.

A harness is the loop around a model: send messages and tool descriptions, run the tool the model asks for,
append the result, ask again, stop when the model answers in plain text.
"""
from __future__ import annotations

import json
from typing import Any

from harness_core.demo_tools import revenue_for
from harness_core.lab_support import lab_settings
from harness_core.llm_client import ChatClient

QUESTION = "What is the annual revenue of the Acme account?"
MAX_STEPS = 5  # a harness always needs a stop condition, or a confused model loops forever

TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_account_revenue",
        "description": "Return the annual revenue in USD of a customer account (Acme, Globex or Initech).",
        "parameters": {
            "type": "object",
            "properties": {"account": {"type": "string", "description": "Account name"}},
            "required": ["account"],
        },
    },
}]
TOOL_FUNCTIONS = {"get_account_revenue": lambda account: revenue_for(account)}


def run_loop(client: ChatClient, question: str, max_steps: int = MAX_STEPS, verbose: bool = True) -> str:
    """The harness loop. Returns the model's final answer, or a message when the step limit is reached."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "You are a sales assistant. Use the tools to look up facts; do not guess."},
        {"role": "user", "content": question},
    ]
    for step in range(1, max_steps + 1):
        reply = client.chat(messages, tools=TOOLS, max_tokens=1024)  # 1. ask the model
        if not reply.tool_calls:  # 2. plain text means: the model is done
            if verbose:
                print(f"[step {step}] model answers: {reply.content}")
            return reply.content
        messages.append({"role": "assistant", "content": reply.content or None, "tool_calls": reply.tool_calls})
        for call in reply.tool_calls:  # 3. run every tool the model asked for
            name = call["function"]["name"]
            args = json.loads(call["function"]["arguments"] or "{}")
            function = TOOL_FUNCTIONS.get(name)
            result = function(**args) if function else f"Unknown tool {name!r}."
            if verbose:
                print(f"[step {step}] model asks for {name}({args}) -> {result}")
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})  # 4. feed it back
    return f"Stopped after {max_steps} steps without a final answer."


def main() -> None:
    settings = lab_settings()
    print(f"Profile: {settings.profile}   Model: {settings.model_name}\nQuestion: {QUESTION}\n")
    answer = run_loop(ChatClient.from_settings(settings, timeout=300), QUESTION)
    print(f"\nFinal answer: {answer}")


if __name__ == "__main__":
    main()
