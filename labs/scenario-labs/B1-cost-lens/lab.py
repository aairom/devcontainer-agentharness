"""Scenario lab B1 (profile: hosted) - Cost lens: the same task under two models, compared in tokens and time.

A hosted API bills per token, and a bigger model is not always the better buy. The run receipt reports tokens, model
calls, tool calls and time for one run; this lab runs one task under ``MODEL_NAME`` and a second model and puts the
numbers side by side. The receipt never reports money (CUGA cannot know your price), so an optional estimate takes the
rates *you* pass in (``--price-in`` / ``--price-out``, per million tokens).

One run per model is an anecdote, not a benchmark: token counts are stable, wall time is not. Run it twice.
"""
from __future__ import annotations

import dataclasses
import sys
from typing import Any

from harness_core.cuga_factory import build_agent
from harness_core.demo_tools import get_account_revenue
from harness_core.lab_support import feature_flags, lab_settings, require_profile, run

PROFILE = "hosted"
QUESTION = "What is the annual revenue of the Acme account?"
SECOND_MODEL_VARIABLE = "MODEL_NAME_B"


def pick_models(settings: Any, args: list[str]) -> list[str]:
    """``MODEL_NAME`` plus the second model from ``--model-b NAME`` or the ``MODEL_NAME_B`` variable."""
    second = ""
    if "--model-b" in args and args.index("--model-b") + 1 < len(args):
        second = args[args.index("--model-b") + 1]
    second = second or settings.env.get(SECOND_MODEL_VARIABLE, "")
    if not second or second.startswith("changeme") or second == settings.model_name:
        raise SystemExit(
            f"ERROR: B1 compares two different models. Set {SECOND_MODEL_VARIABLE} in .env (or pass --model-b NAME) "
            f"to a model other than MODEL_NAME={settings.model_name!r}."
        )
    return [settings.model_name, second]


def price_args(args: list[str]) -> tuple[float | None, float | None]:
    """``--price-in`` and ``--price-out`` (currency per million tokens), or ``None`` when not given."""
    def value(flag: str) -> float | None:
        if flag in args and args.index(flag) + 1 < len(args):
            return float(args[args.index(flag) + 1])
        return None

    return value("--price-in"), value("--price-out")


async def measure(settings: Any, model: str, question: str = QUESTION, sdk: Any | None = None) -> dict[str, Any]:
    """One run under ``model`` with the receipt on. Errors become a row, so one bad model does not hide the other."""
    row: dict[str, Any] = {"model": model, "error": None}
    with feature_flags(run_receipt=True):
        try:
            agent = build_agent(
                dataclasses.replace(settings, model_name=model),
                tools=[get_account_revenue],
                execution_mode="function_calling",
                sdk=sdk,
            )
            result = await agent.invoke(question, track_tool_calls=True)
            receipt = result.receipt
            row.update(
                answer=str(result),
                error=result.error,
                used_tool=bool(result.tool_calls),
                llm_calls=getattr(receipt, "llm_calls", None),
                tool_calls=getattr(receipt, "tool_call_count", None),
                input_tokens=getattr(receipt, "input_tokens", None),
                output_tokens=getattr(receipt, "output_tokens", None),
                total_tokens=getattr(receipt, "total_tokens", None),
                wall_time_s=getattr(receipt, "wall_time_s", None),
            )
        except Exception as exc:  # noqa: BLE001 - reported in the table
            row["error"] = f"{type(exc).__name__}: {exc}"
    return row


def estimate(row: dict[str, Any], price_in: float | None, price_out: float | None) -> float | None:
    """Cost at the caller's own rates (per million tokens); ``None`` without rates or tokens."""
    if price_in is None or price_out is None or row.get("input_tokens") is None:
        return None
    return (row["input_tokens"] * price_in + row["output_tokens"] * price_out) / 1_000_000


def _cell(value: Any, fmt: str = "{}") -> str:
    return "-" if value is None else fmt.format(value)


def format_table(rows: list[dict[str, Any]], price_in: float | None = None, price_out: float | None = None) -> str:
    """Fixed-width comparison table plus plain-language notes on what the numbers do and do not say."""
    priced = price_in is not None and price_out is not None
    header = ["model", "llm calls", "tool calls", "in tok", "out tok", "total", "seconds"] + (["est. cost"] if priced else [])
    body = []
    for row in rows:
        line = [
            row["model"], _cell(row.get("llm_calls")), _cell(row.get("tool_calls")), _cell(row.get("input_tokens")),
            _cell(row.get("output_tokens")), _cell(row.get("total_tokens")), _cell(row.get("wall_time_s"), "{:.1f}"),
        ]
        if priced:
            line.append(_cell(estimate(row, price_in, price_out), "{:.6f}"))
        body.append(line)
    widths = [max(len(str(r[i])) for r in [header, *body]) for i in range(len(header))]
    lines = ["  ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(r)) for r in [header, *body]]
    lines.insert(1, "  ".join("-" * w for w in widths))
    for row in rows:
        if row["error"]:
            lines.append(f"! {row['model']}: {row['error']}")
        elif not row.get("used_tool"):
            lines.append(f"! {row['model']}: answered without calling the tool - its numbers are not comparable.")
    lines += [
        "",
        "Reading it: tokens are what you are billed for; llm calls x prompt size drives them. Seconds vary run to run.",
        "The receipt reports tokens, not money" + (": est. cost uses the rates you passed." if priced else
                                                    ": pass --price-in/--price-out (per million tokens) for an estimate."),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    from harness_core.io_utils import write_output

    settings = lab_settings()
    require_profile(settings, PROFILE, allow_other="--any-profile" in args, lab="Lab B1")
    models = pick_models(settings, args)
    price_in, price_out = price_args(args)
    print(f"Profile: {settings.profile}   Models: {', '.join(models)}\nQuestion: {QUESTION}\n")

    async def go() -> list[dict[str, Any]]:
        rows = []
        for model in models:  # one after the other: both runs share one machine and one rate limit
            print(f"Running {model} ...")
            rows.append(await measure(settings, model))
        return rows

    table = format_table(run(go()), price_in, price_out)
    print(f"\n{table}")
    print(f"\nSaved: {write_output('labB1_cost_lens.txt', table)}")


if __name__ == "__main__":
    main()
