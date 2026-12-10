"""Transactional LLM backend switch: validate, apply, verify, and roll back on failure.

The CUGA-specific work sits behind ``RuntimePort`` (see ``cuga_server.CugaRuntimePort``), so the rules here are
tested with a fake port. The order is deliberate:

1. Validate before touching anything (backend known and configured, server reachable, model offered).
2. Snapshot the current LLM settings.
3. Apply (save settings and rebuild the running agent), then verify the running agent reports the new target.
4. If step 3 raises or the verification fails: log it, restore the snapshot, and report that the previous backend
   is still in use. If the restore also fails, say so loudly (the operator must restart).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from .llm_backends import (
    Backend,
    BackendError,
    choose_model,
    find_backend,
    match_backend,
    normalize_url,
    probe_models,
    public_url,
)

log = logging.getLogger("harness_core.llm_backends")


class RuntimePort(Protocol):
    """What the switch needs from the running application."""

    async def current(self) -> tuple[str, str]:
        """``(base_url, model)`` the saved settings resolve to (saved value, else the environment default)."""

    async def active(self) -> tuple[str, str]:
        """``(base_url, model)`` the running agent actually uses."""

    async def snapshot(self) -> Any:
        """Opaque copy of everything ``apply`` changes."""

    async def apply(self, base_url: str, model: str) -> None:
        """Persist the new target and rebuild the running agent. Must raise on failure."""

    async def restore(self, snapshot: Any) -> None:
        """Persist the snapshot again and rebuild the running agent."""


@dataclass(frozen=True)
class SwitchResult:
    kind: str  # ok | unchanged | rejected | failed
    message: str
    backend: str = ""
    model: str = ""
    base_url: str = ""
    rolled_back: bool | None = None  # only set for "failed"

    @property
    def ok(self) -> bool:
        return self.kind in ("ok", "unchanged")

    @property
    def http_status(self) -> int:
        return {"ok": 200, "unchanged": 200, "rejected": 400, "failed": 502}[self.kind]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "kind": self.kind,
            "message": self.message,
            "backend": self.backend,
            "model": self.model,
            "baseUrl": public_url(self.base_url),
            "rolledBack": self.rolled_back,
        }


class BackendSwitcher:
    def __init__(
        self,
        backends: list[Backend],
        port: RuntimePort,
        api_key: str = "",
        probe: Callable[..., list[str]] = probe_models,
        status_timeout: float = 2.0,
    ):
        self.backends = backends
        self.port = port
        self.api_key = api_key
        self.probe = probe
        self.status_timeout = status_timeout
        self._lock = asyncio.Lock()

    async def _probe(self, backend: Backend, timeout: float | None = None) -> list[str]:
        kwargs = {} if timeout is None else {"timeout": timeout}
        return await asyncio.to_thread(self.probe, backend, self.api_key, **kwargs)

    async def status(self) -> dict[str, Any]:
        """Backends with reachability and models, plus the selected and running targets."""

        async def one(backend: Backend) -> dict[str, Any]:
            entry: dict[str, Any] = {
                "id": backend.id,
                "label": backend.label,
                "baseUrl": public_url(backend.base_url),
                "configured": backend.configured,
                "reachable": False,
                "models": [],
                "defaultModel": backend.default_model,
                "error": "",
            }
            if not backend.configured:
                entry["error"] = f"Set LLM_BACKEND_{backend.id.upper()}_URL in .env."
                return entry
            try:
                entry["models"] = await self._probe(backend, self.status_timeout)
                entry["reachable"] = True
            except BackendError as exc:
                entry["error"] = str(exc)
            return entry

        entries = await asyncio.gather(*(one(b) for b in self.backends))
        cur_url, cur_model = await self.port.current()
        run_url, run_model = await self.port.active()
        selected = match_backend(self.backends, cur_url)
        return {
            "backends": list(entries),
            "selected": {
                "backend": selected.id if selected else "",
                "model": cur_model,
                "baseUrl": public_url(cur_url),
                "custom": selected is None and bool(cur_url),
            },
            "running": {"model": run_model, "baseUrl": public_url(run_url)},
            "inSync": normalize_url(run_url) == normalize_url(cur_url) and run_model == cur_model,
        }

    async def switch(self, backend_id: str, model: str = "") -> SwitchResult:
        async with self._lock:
            return await self._switch(backend_id, model)

    async def _switch(self, backend_id: str, model: str) -> SwitchResult:
        # 1. validate; nothing has been changed yet
        try:
            backend = find_backend(self.backends, backend_id)
            available = await self._probe(backend)
            target_model = choose_model(backend, available, model)
        except BackendError as exc:
            log.warning("backend switch to %r rejected: %s", backend_id, exc)
            return SwitchResult("rejected", str(exc), backend=backend_id)

        target_url = backend.base_url
        cur_url, cur_model = await self.port.current()
        run_url, run_model = await self.port.active()
        if (
            normalize_url(cur_url) == normalize_url(target_url)
            and cur_model == target_model
            and normalize_url(run_url) == normalize_url(target_url)
            and run_model == target_model
        ):
            return SwitchResult(
                "unchanged", f"{backend.label} with {target_model} is already in use.",
                backend.id, target_model, target_url,
            )

        # 2-3. snapshot, apply, verify
        log.info(
            "switching LLM backend to %s (%s), model %s; was %s, model %s",
            backend.id, public_url(target_url), target_model, public_url(cur_url) or "default", cur_model,
        )
        snapshot = await self.port.snapshot()
        try:
            await self.port.apply(target_url, target_model)
            got_url, got_model = await self.port.active()
            if normalize_url(got_url) != normalize_url(target_url) or got_model != target_model:
                raise BackendError(
                    f"the running agent reports {public_url(got_url) or 'no URL'} / {got_model or 'no model'} "
                    f"instead of {public_url(target_url)} / {target_model}"
                )
        except Exception as exc:  # noqa: BLE001 - any failure must trigger the rollback, whatever its type
            log.error("backend switch to %s failed: %s; restoring the previous settings", backend.id, exc)
            return await self._roll_back(snapshot, backend, target_model, exc)

        log.info("LLM backend is now %s (%s), model %s", backend.id, public_url(target_url), target_model)
        return SwitchResult(
            "ok", f"Now using {backend.label} with {target_model}. New chats use it immediately.",
            backend.id, target_model, target_url,
        )

    async def _roll_back(self, snapshot: Any, backend: Backend, model: str, cause: Exception) -> SwitchResult:
        try:
            await self.port.restore(snapshot)
        except Exception as exc:  # noqa: BLE001 - reported to the caller and logged; nothing more can be done
            log.critical("rollback after a failed switch to %s also failed: %s. Restart the app.", backend.id, exc)
            return SwitchResult(
                "failed",
                f"Switching to {backend.label} failed ({cause}) and the previous settings could not be restored "
                f"({exc}). Restart the app with scripts/stop.sh and scripts/start.sh.",
                backend.id, model, backend.base_url, rolled_back=False,
            )
        log.warning("restored the previous LLM backend after a failed switch to %s", backend.id)
        return SwitchResult(
            "failed",
            f"Switching to {backend.label} failed ({cause}). The previous backend is still in use.",
            backend.id, model, backend.base_url, rolled_back=True,
        )
