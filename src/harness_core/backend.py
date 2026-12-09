"""BackendProvider contract and registry.

Each scenario folder owns a ``provider.py`` with ``class Provider`` implementing this Protocol.
The core never imports ``scenarios`` statically; it loads the provider by name through importlib.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from .config import KNOWN_PROFILES, Settings


class ProviderNotFound(RuntimeError):
    """The scenario for a profile has no usable provider."""


@runtime_checkable
class BackendProvider(Protocol):
    """What differs per scenario (plan section 5)."""

    def env_defaults(self) -> dict[str, str]:
        """Variables to set when missing, e.g. ``AGENT_SETTING_CONFIG``."""

    def check(self, settings: Settings) -> list[str]:
        """Reachability or credential sanity. Return actionable problems; an empty list means OK.

        Items starting with ``warning:`` are advice, not failures (preflight reports them as notes).
        A provider may also define ``smoke_chat(settings, prompt) -> str`` for backends that are not
        OpenAI-compatible (watsonx); ``harness_core.smoke`` uses it when present.
        """

    def describe(self) -> str:
        """One paragraph shown by ``scripts/smoke_llm.sh``."""


_REGISTRY: dict[str, Callable[[], BackendProvider]] = {}


def register_provider(profile: str, factory: Callable[[], BackendProvider]) -> None:
    """Register a provider factory (used by tests and by embedding applications)."""
    _REGISTRY[profile] = factory


def unregister_provider(profile: str) -> None:
    _REGISTRY.pop(profile, None)


def load_provider(profile: str) -> BackendProvider:
    """Return the provider for ``profile``: registry first, then ``scenarios.<profile>.provider.Provider``."""
    if profile in _REGISTRY:
        return _REGISTRY[profile]()
    if profile not in KNOWN_PROFILES:
        raise ProviderNotFound(f"Unknown profile {profile!r}; expected one of {', '.join(KNOWN_PROFILES)}.")
    module_name = f"scenarios.{profile}.provider"
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        # exc.name is the missing module: the provider itself, or a parent package such as `scenarios`.
        if exc.name and (module_name == exc.name or module_name.startswith(exc.name + ".")):
            raise ProviderNotFound(f"{module_name} does not exist yet (scenario not implemented).") from exc
        raise
    cls = getattr(module, "Provider", None)
    if cls is None:
        raise ProviderNotFound(f"{module_name} defines no class named Provider.")
    provider = cls()
    if not isinstance(provider, BackendProvider):
        raise ProviderNotFound(f"{module_name}.Provider does not implement env_defaults/check/describe.")
    return provider
