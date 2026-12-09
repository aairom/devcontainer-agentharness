"""Build CugaAgent / CugaSupervisor from the active Settings.

CUGA is imported lazily: ``import cuga.sdk`` costs about 2 s and constructing an agent about 8 s (ST-1), and most
of the core (config, preflight, tests) must work without paying that. The SDK module can be injected for tests.
CUGA itself is configured only through environment variables, so the factory's job is to export the right ones.
"""
from __future__ import annotations

import importlib
import os
from collections.abc import Mapping
from typing import Any

from .backend import BackendProvider, ProviderNotFound, load_provider
from .config import DEFAULT_AGENT_SETTING, Settings, env_value

EXECUTION_MODES = ("codeact", "function_calling")


def cuga_environment(settings: Settings, provider: BackendProvider | None = None) -> dict[str, str]:
    """Environment CUGA needs. Provider defaults fill gaps; explicit settings always win."""
    env: dict[str, str] = {"AGENT_SETTING_CONFIG": DEFAULT_AGENT_SETTING}
    if provider is not None:
        env.update(provider.env_defaults())
    if settings.agent_setting_config:
        env["AGENT_SETTING_CONFIG"] = settings.agent_setting_config
    if settings.model_name:
        env["MODEL_NAME"] = settings.model_name
    if settings.base_url:
        env["OPENAI_BASE_URL"] = settings.base_url
    if settings.api_key:
        env["OPENAI_API_KEY"] = settings.api_key
    # Pass provider-specific variables (WATSONX_*, GROQ_*) through untouched.
    for key, value in settings.env.items():
        if key.startswith(("WATSONX_", "GROQ_", "DYNACONF_", "LANGFUSE_")):
            env[key] = value
    if "WATSONX_API_KEY" not in env and env_value(settings.env, "WATSONX_API_KEY"):
        env["WATSONX_API_KEY"] = env_value(settings.env, "WATSONX_API_KEY")
    return env


def apply_environment(env: Mapping[str, str]) -> None:
    os.environ.update(env)


def _load_sdk(sdk: Any | None) -> Any:
    return sdk if sdk is not None else importlib.import_module("cuga.sdk")


def _prepare(settings: Settings, provider: BackendProvider | None) -> None:
    if provider is None:
        try:
            provider = load_provider(settings.profile)
        except ProviderNotFound:
            provider = None
    apply_environment(cuga_environment(settings, provider))


def build_agent(
    settings: Settings,
    tools: list[Any] | None = None,
    execution_mode: str | None = None,
    provider: BackendProvider | None = None,
    sdk: Any | None = None,
    **kwargs: Any,
) -> Any:
    """Construct a ``CugaAgent``. ``kwargs`` go straight to the SDK (policy_system, special_instructions, ...)."""
    if execution_mode is not None and execution_mode not in EXECUTION_MODES:
        raise ValueError(f"execution_mode must be one of {EXECUTION_MODES}, got {execution_mode!r}")
    _prepare(settings, provider)
    module = _load_sdk(sdk)
    if execution_mode is not None:
        kwargs["execution_mode"] = execution_mode
    return module.CugaAgent(tools=tools, **kwargs)


def build_supervisor(
    settings: Settings,
    agents: dict[str, Any],
    provider: BackendProvider | None = None,
    sdk: Any | None = None,
    **kwargs: Any,
) -> Any:
    """Construct a ``CugaSupervisor`` over named agents (``CugaAgent`` instances or config dicts)."""
    if not agents:
        raise ValueError("a supervisor needs at least one agent")
    _prepare(settings, provider)
    module = _load_sdk(sdk)
    return module.CugaSupervisor(agents=agents, **kwargs)
