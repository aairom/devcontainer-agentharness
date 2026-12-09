"""Smoke test behind ``scripts/smoke_llm.sh``: preflight, then one real model call.

Exit codes: 0 ok, 1 preflight or model call failed, 2 no usable profile or scenario.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .backend import ProviderNotFound, load_provider
from .config import ProfileError, Settings, load_settings
from .llm_client import ChatClient
from .preflight import run_preflight
from .profile_env import ScenarioError, load_scenario

# Reasoning models (granite4.2, gpt-oss) spend tokens on hidden reasoning before the visible answer.
SMOKE_MAX_TOKENS = 512


class EmptyAnswer(RuntimeError):
    """The model replied but produced no visible text."""


def model_call(settings: Settings, provider, prompt: str) -> str:
    """Provider-specific call when offered (watsonx), otherwise the OpenAI-compatible client."""
    custom = getattr(provider, "smoke_chat", None)
    if callable(custom):
        answer = custom(settings, prompt)
    else:
        reply = ChatClient.from_settings(settings).chat(
            [{"role": "user", "content": prompt}], max_tokens=SMOKE_MAX_TOKENS, timeout=180
        )
        answer = reply.content
        if not answer.strip() and reply.reasoning:
            raise EmptyAnswer(
                f"the model produced only hidden reasoning (finish_reason={reply.finish_reason}); "
                "it needs a larger token budget or a non-reasoning model"
            )
    if not answer.strip():
        raise EmptyAnswer("the model returned an empty answer")
    return answer


def run_smoke(settings: Settings, root: str | Path | None = None, out=sys.stdout, check_network: bool = True) -> int:
    def say(text: str) -> None:
        print(text, file=out)

    try:
        scenario = load_scenario(settings.profile, root)
        provider = load_provider(settings.profile)
    except (ScenarioError, ProviderNotFound) as exc:
        say(f"ERROR: {exc}")
        return 2

    say(f"profile : {settings.profile} ({scenario.title})")
    say(f"model   : {settings.model_name}")
    say(f"endpoint: {settings.base_url or settings.env.get('WATSONX_URL', '')}")
    say(provider.describe())
    say("")

    report = run_preflight(settings, provider, check_network=check_network)
    for note in report.notes:
        say(f"[note] {note}")
    if not report.ok:
        for problem in report.problems:
            say(f"[problem] {problem}")
        say("")
        say("Fix .env, or switch scenario with: scripts/use-profile.sh <local|hosted|watsonx>")
        return 1

    started = time.monotonic()
    try:
        answer = model_call(settings, provider, scenario.smoke_prompt)
    except Exception as exc:  # noqa: BLE001 - each backend client raises its own exception types
        say(f"[problem] model call failed: {exc}")
        return 1
    say(f"model answered in {time.monotonic() - started:.1f}s: {answer.strip()[:120]!r}")
    say("smoke test passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="harness_core.smoke", description=__doc__.split("\n")[0])
    parser.add_argument("--env-file", default=None, help="env file to read (default: <root>/.env)")
    parser.add_argument("--no-network", action="store_true", help="skip the TCP probe")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    try:
        settings = load_settings(env_file=args.env_file or root / ".env", prefer_file=True)
    except ProfileError as exc:
        print(f"ERROR: {exc}")
        return 2
    return run_smoke(settings, root, check_network=not args.no_network)


if __name__ == "__main__":
    raise SystemExit(main())
