"""LLM backend registry for the web UI selector (llama.cpp and Ollama).

Both servers speak the OpenAI-compatible API, so a "backend" is only a base URL plus the model names the server
offers. Everything environment-specific comes from ``.env`` (see ``.env.example``)::

    LLM_BACKENDS=ollama,llamacpp            # optional; default is both
    LLM_BACKEND_OLLAMA_URL=...              # base URL including /v1
    LLM_BACKEND_OLLAMA_MODEL=...            # optional default model for that backend
    LLM_BACKEND_LLAMACPP_URL=...
    LLM_BACKEND_LLAMACPP_MODEL=...

This module is pure logic with no CUGA import, so it is unit tested against ``fake_llm``.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlparse

from .config import is_placeholder
from .llm_client import ChatClient, LLMError

log = logging.getLogger("harness_core.llm_backends")

# id -> label shown in the UI. Adding a backend that speaks the OpenAI API only needs an entry here and its variables.
KNOWN_BACKENDS: dict[str, str] = {"ollama": "Ollama", "llamacpp": "llama.cpp"}
PROBE_TIMEOUT = 5.0
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


class BackendError(RuntimeError):
    """A backend cannot be used (not configured, unreachable, model not offered)."""


@dataclass(frozen=True)
class Backend:
    id: str
    label: str
    base_url: str  # empty when not configured
    default_model: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.base_url)


def normalize_url(url: str) -> str:
    """Comparable form: lower-case scheme and host, loopback aliases merged, no trailing slash, no credentials."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    if host in _LOOPBACK:
        host = "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme.lower()}://{host}{port}{parsed.path.rstrip('/')}" if host else ""


def public_url(url: str) -> str:
    """The URL without user info, safe to show in the UI and in logs."""
    parsed = urlparse((url or "").strip())
    if not parsed.hostname:
        return ""
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}{parsed.path.rstrip('/')}"


def load_backends(env: Mapping[str, str]) -> list[Backend]:
    """Backends listed in ``LLM_BACKENDS`` (default: all known). A missing or placeholder URL means "not configured"."""
    wanted = [b.strip().lower() for b in (env.get("LLM_BACKENDS") or ",".join(KNOWN_BACKENDS)).split(",") if b.strip()]
    backends: list[Backend] = []
    for backend_id in dict.fromkeys(wanted):
        if backend_id not in KNOWN_BACKENDS:
            log.warning("ignoring unknown backend %r in LLM_BACKENDS (known: %s)", backend_id, ", ".join(KNOWN_BACKENDS))
            continue
        key = backend_id.upper()
        url = (env.get(f"LLM_BACKEND_{key}_URL") or "").strip()
        model = (env.get(f"LLM_BACKEND_{key}_MODEL") or "").strip()
        backends.append(
            Backend(
                id=backend_id,
                label=KNOWN_BACKENDS[backend_id],
                base_url="" if is_placeholder(url) else url,
                default_model="" if is_placeholder(model) else model,
            )
        )
    return backends


def find_backend(backends: list[Backend], backend_id: str) -> Backend:
    for backend in backends:
        if backend.id == backend_id:
            return backend
    known = ", ".join(b.id for b in backends) or "none"
    raise BackendError(f"Unknown backend {backend_id!r}. Available: {known}.")


def match_backend(backends: list[Backend], base_url: str) -> Backend | None:
    """The configured backend whose URL equals ``base_url``; ``None`` for a custom URL set elsewhere (Manage page)."""
    wanted = normalize_url(base_url)
    if not wanted:
        return None
    for backend in backends:
        if backend.configured and normalize_url(backend.base_url) == wanted:
            return backend
    return None


def probe_models(backend: Backend, api_key: str = "", timeout: float = PROBE_TIMEOUT) -> list[str]:
    """Model ids the server offers (``GET /models``). Raises BackendError when it cannot be reached."""
    if not backend.configured:
        raise BackendError(
            f"{backend.label} is not configured. Set LLM_BACKEND_{backend.id.upper()}_URL in .env and restart."
        )
    try:
        models = ChatClient(backend.base_url, "" if is_placeholder(api_key) else api_key).list_models(timeout=timeout)
    except LLMError as exc:
        raise BackendError(f"{backend.label} at {public_url(backend.base_url)} is not reachable: {exc}") from exc
    return [m for m in models if m]


def choose_model(backend: Backend, available: list[str], requested: str = "") -> str:
    """Requested model if the server offers it; else the configured default; else the only model offered.

    llama.cpp usually serves exactly one model, so the single entry is taken. Ollama lists every installed model
    (embedders included), so a choice is required there.
    """
    requested = (requested or "").strip()
    if requested:
        if requested not in available:
            offered = ", ".join(available) or "none"
            raise BackendError(f"{backend.label} does not offer model {requested!r}. It offers: {offered}.")
        return requested
    if backend.default_model and backend.default_model in available:
        return backend.default_model
    if len(available) == 1:
        return available[0]
    if not available:
        raise BackendError(f"{backend.label} reports no models. Load or pull a model first.")
    raise BackendError(f"Choose a model for {backend.label}; it offers {len(available)}.")
