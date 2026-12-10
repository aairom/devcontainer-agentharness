"""CUGA web server plus the LLM backend selector (``/harness/*`` routes and a widget injected into every page).

CUGA 0.4.6 has no plugin hook and ships a precompiled React bundle, so the selector is added around the stock app:

* ``SelectorMiddleware`` (pure ASGI) answers ``/harness/*`` itself and adds one ``<script>`` tag to HTML pages.
  Chat streams, JSON and every other response pass through untouched.
* ``BackendSwitcher`` (see ``backend_switch``) does the transactional switch; ``CugaRuntimePort`` is its adapter to CUGA.
* The saved choice lives in CUGA's own published configuration (``llm.base_url`` and ``llm.model``), so it is read
  again after a restart with no extra storage.

Run it with ``uvicorn harness_core.cuga_server:app`` (``scripts/start.sh`` does so through ``harness_core.cuga_launch``).
CUGA is imported lazily, on first access to ``app``; the classes here take their CUGA parts as arguments for tests.
"""
from __future__ import annotations

import copy
import json
import logging
import os
from collections.abc import Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from .backend_switch import BackendSwitcher
from .llm_backends import BackendError, load_backends, public_url

log = logging.getLogger("harness_core.llm_backends")

STATIC_DIR = Path(__file__).parent / "static"
SCRIPT_URL = "/harness/selector.js"
SCRIPT_TAG = f'<script defer src="{SCRIPT_URL}"></script>'.encode()
MAX_BODY = 4096
NO_STORE = {"Cache-Control": "no-store"}
ENV_KEYS = ("OPENAI_BASE_URL", "MODEL_NAME")


# --- adapter to CUGA -------------------------------------------------------------------------------------------------
class CugaApi:
    """The few CUGA calls the selector needs. Imports are lazy so this module loads without CUGA."""

    def __init__(self, app_state: Any, draft_state: Any):
        self.app_state = app_state
        self.draft_state = draft_state

    @property
    def agent_id(self) -> str:
        return getattr(self.app_state, "agent_id", None) or "cuga-default"

    async def load_published(self) -> tuple[dict[str, Any] | None, str | None]:
        from cuga.backend.server.config_store import load_config

        return await load_config(None, self.agent_id)

    async def write_published(self, config: dict[str, Any], version: str) -> None:
        """Replace the latest published version in place, so a switch does not add a version to the history."""
        from cuga.backend.server.config_store import update_published_config_at_version

        if not await update_published_config_at_version(config, self.agent_id, str(version)):
            raise BackendError(f"published configuration version {version} was not found in the store")

    async def load_draft(self) -> dict[str, Any] | None:
        from cuga.backend.server.config_store import load_draft

        return await load_draft(self.agent_id)

    async def save_draft(self, config: dict[str, Any]) -> None:
        from cuga.backend.server.config_store import save_draft

        await save_draft(config, self.agent_id)

    def draft_lock(self):
        from cuga.backend.server.manage_routes.helpers import agent_draft_lock

        return agent_draft_lock(self.agent_id)

    async def replace_runtime(self) -> None:
        """Rebuild the live agent from the stored published configuration (picks up the row written just before)."""
        from cuga.backend.server import main

        await main._replace_default_runtime(self.app_state, {}, None, reread=True)

    async def refresh_draft(self, draft: dict[str, Any]) -> None:
        """Bring the Manage-page draft agent in line, as CUGA's own draft save does."""
        from cuga.backend.server.manage_routes.apply import apply_llm_to_draft_state
        from cuga.backend.server.manage_routes.draft_ops import rebuild_agent_from_config

        apply_llm_to_draft_state(self.draft_state, draft.get("llm") or {})
        agent = getattr(self.draft_state, "agent", None)
        if agent is not None:
            await rebuild_agent_from_config(agent, draft, use_draft=True)

    def running_llm(self) -> tuple[str, str]:
        """``(base_url, model)`` the live agent was built with; ``("", "")`` when it fell back to defaults.

        CUGA keeps ``llm_config`` on the agent and clears it when the model cannot be created, so an empty value means
        the rebuild did not take the requested settings. ``_runtime_llm`` is empty when ``secrets.force_env`` is on.
        """
        agent = getattr(self.app_state, "agent", None)
        cfg = getattr(agent, "llm_config", None) or {}
        if cfg.get("model"):
            return str(cfg.get("base_url") or os.environ.get("OPENAI_BASE_URL", "")), str(cfg["model"])
        llm = getattr(agent, "_runtime_llm", None)
        model = getattr(llm, "model_name", None) or getattr(llm, "model", None)
        if model:
            return str(getattr(llm, "openai_api_base", None) or ""), str(model)
        return "", ""


class CugaRuntimePort:
    """``RuntimePort`` for CUGA: writes the saved configuration, the environment, and rebuilds the live agent."""

    def __init__(self, api: CugaApi, environ: MutableMapping[str, str] | None = None):
        self.api = api
        self.environ = os.environ if environ is None else environ

    async def current(self) -> tuple[str, str]:
        config, _ = await self.api.load_published()
        llm = (config or {}).get("llm") or {}
        return (
            str(llm.get("base_url") or self.environ.get("OPENAI_BASE_URL", "")),
            str(llm.get("model") or self.environ.get("MODEL_NAME", "")),
        )

    async def active(self) -> tuple[str, str]:
        return self.api.running_llm()

    async def sync_environment(self) -> None:
        """Make the process environment follow the saved choice (run once at start-up, before CUGA builds its agents).

        Only the cuga-lite agent builds its model from the saved ``llm`` block. CUGA's other nodes read
        ``OPENAI_BASE_URL`` and ``MODEL_NAME`` from the environment, and with ``secrets.force_env`` on (this project's
        setting) CUGA does not copy the saved model into the environment at start-up. Without this, a restart with
        llama.cpp saved would send the llama.cpp model name to the URL, or the model, that ``.env`` names.
        """
        config, _ = await self.api.load_published()
        llm = (config or {}).get("llm") or {}
        for key, saved in (("OPENAI_BASE_URL", llm.get("base_url")), ("MODEL_NAME", llm.get("model"))):
            if saved:
                self.environ[key] = str(saved)
        if llm.get("base_url"):
            log.info(
                "start-up: using the saved LLM backend %s, model %s", public_url(str(llm["base_url"])), llm.get("model", "")
            )

    async def snapshot(self) -> dict[str, Any]:
        config, version = await self.api.load_published()
        return {
            "config": copy.deepcopy(config),
            "version": version,
            "draft": copy.deepcopy(await self.api.load_draft()),
            "env": {key: self.environ.get(key) for key in ENV_KEYS},
        }

    async def apply(self, base_url: str, model: str) -> None:
        config, version = await self.api.load_published()
        if not config or version is None:
            raise BackendError("no published configuration is stored yet")
        target = {"base_url": base_url, "model": model}
        new_config = copy.deepcopy(config)
        new_config["llm"] = {**(new_config.get("llm") or {}), **target}
        draft = await self.api.load_draft()
        new_draft = None
        if draft is not None:  # a draft is only touched when one exists, so restore() can mirror this exactly
            new_draft = copy.deepcopy(draft)
            new_draft["llm"] = {**(new_draft.get("llm") or {}), **target}
        await self._persist(new_config, version, new_draft, {"OPENAI_BASE_URL": base_url, "MODEL_NAME": model})

    async def restore(self, snapshot: dict[str, Any]) -> None:
        if not snapshot.get("config") or snapshot.get("version") is None:
            raise BackendError("there is no saved configuration to restore")
        await self._persist(snapshot["config"], snapshot["version"], snapshot["draft"], snapshot["env"])

    async def _persist(
        self, config: dict[str, Any], version: str, draft: dict[str, Any] | None, env: dict[str, str | None]
    ) -> None:
        async with self.api.draft_lock():
            await self.api.write_published(config, version)
            if draft is not None:
                await self.api.save_draft(draft)
        for key, value in env.items():
            if value is None:
                self.environ.pop(key, None)
            else:
                self.environ[key] = value
        await self.api.replace_runtime()
        if draft is not None:
            try:
                await self.api.refresh_draft(draft)
            except Exception as exc:  # noqa: BLE001 - the published agent already switched; the draft agent is secondary
                log.warning("could not refresh the Manage draft agent: %s", exc)


# --- HTTP surface ------------------------------------------------------------------------------------------------------
Gate = Callable[[Request], Awaitable[None]]


async def local_only(request: Request) -> None:
    """Same access rule as CUGA's management API: this machine's own UI only, or a manage-role token when auth is on."""
    from cuga.backend.server.auth.dependencies import require_manage_or_local_access

    try:
        await require_manage_or_local_access(request)
    except HTTPException:
        raise
    except Exception as exc:  # CUGA raises FastAPI's HTTPException, a different class from Starlette's
        raise HTTPException(int(getattr(exc, "status_code", 403)), str(getattr(exc, "detail", "forbidden"))) from exc


def build_harness_app(switcher: BackendSwitcher, gate: Gate, script: Path = STATIC_DIR / "llm_selector.js") -> Starlette:
    async def read_status(request: Request) -> Response:
        await gate(request)
        return JSONResponse(await switcher.status(), headers=NO_STORE)

    async def post_switch(request: Request) -> Response:
        await gate(request)
        raw = await request.body()
        if len(raw) > MAX_BODY:
            return _bad_request("Request body is too large.")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return _bad_request("Request body must be JSON.")
        if not isinstance(body, dict):
            return _bad_request('Send {"backend": "<id>", "model": "<name>"}; "model" is optional.')
        backend, model = body.get("backend"), body.get("model", "")
        if not isinstance(backend, str) or not backend or not isinstance(model, str):
            return _bad_request('Send {"backend": "<id>", "model": "<name>"}; "model" is optional.')
        result = await switcher.switch(backend.strip().lower(), model)
        return JSONResponse(result.as_dict(), status_code=result.http_status, headers=NO_STORE)

    async def serve_script(request: Request) -> Response:
        return FileResponse(script, media_type="text/javascript", headers=NO_STORE)

    return Starlette(
        routes=[
            Route("/harness/backend", read_status, methods=["GET"]),
            Route("/harness/backend", post_switch, methods=["POST"]),
            Route(SCRIPT_URL, serve_script, methods=["GET"]),
        ]
    )


def _bad_request(message: str) -> Response:
    return JSONResponse({"ok": False, "kind": "rejected", "message": message}, status_code=400, headers=NO_STORE)


class SelectorMiddleware:
    """Pure ASGI wrapper: ``/harness/*`` goes to ``harness_app``; 200 HTML pages get the selector script tag."""

    def __init__(
        self, app: Any, harness_app: Any, tag: bytes = SCRIPT_TAG, on_startup: Callable[[], Awaitable[None]] | None = None
    ):
        self.app = app
        self.harness_app = harness_app
        self.tag = tag
        self.on_startup = on_startup

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] == "lifespan" and self.on_startup is not None:
            await self.app(scope, self._startup_receive(receive), send)
            return
        if scope["type"] != "http":  # other lifespan and websocket messages pass through unchanged
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path == "/harness" or path.startswith("/harness/"):
            await self.harness_app(scope, receive, send)
            return
        if scope.get("method") != "GET":
            await self.app(scope, receive, send)
            return

        # A file sent through the server's "pathsend" shortcut cannot be edited; make the app send the bytes instead.
        extensions = {k: v for k, v in (scope.get("extensions") or {}).items() if k != "http.response.pathsend"}
        scope = {**scope, "extensions": extensions}

        held: list[dict] = []  # [start message] while a body is being buffered
        chunks: list[bytes] = []

        async def wrapper(message: dict) -> None:
            if message["type"] == "http.response.start":
                if self._is_injectable(message):
                    held.append(message)
                    return
                await send(message)
                return
            if message["type"] == "http.response.body" and held:
                chunks.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                start = held.pop()
                body = self._inject(b"".join(chunks))
                headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
                headers.append((b"content-length", str(len(body)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, wrapper)

    def _startup_receive(self, receive: Callable) -> Callable:
        """Run ``on_startup`` just before CUGA's own lifespan start-up sees the message. A failure must not block start-up."""

        async def wrapped() -> dict:
            message = await receive()
            if message["type"] == "lifespan.startup":
                try:
                    await self.on_startup()
                except Exception as exc:  # noqa: BLE001 - the app must still start; the selector then reports the mismatch
                    log.error("start-up synchronisation of the LLM backend failed: %s", exc)
            return message

        return wrapped

    @staticmethod
    def _is_injectable(start: dict) -> bool:
        if start.get("status") != 200:
            return False
        headers = {k.lower(): v for k, v in start.get("headers", [])}
        return headers.get(b"content-type", b"").lower().startswith(b"text/html") and b"content-encoding" not in headers

    def _inject(self, body: bytes) -> bytes:
        if self.tag in body:
            return body
        at = body.lower().rfind(b"</body>")
        return body + self.tag if at < 0 else body[:at] + self.tag + body[at:]


# --- logging ---------------------------------------------------------------------------------------------------------
class LoguruBridge(logging.Handler):
    """Send ``harness_core`` log records to loguru, the logger CUGA writes ``.run/app.log`` with."""

    def emit(self, record: logging.LogRecord) -> None:
        from loguru import logger

        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        logger.opt(exception=record.exc_info).log(level, "{}", record.getMessage())


def install_log_bridge() -> None:
    root = logging.getLogger("harness_core")
    if not any(isinstance(h, LoguruBridge) for h in root.handlers):
        root.addHandler(LoguruBridge())
    root.setLevel(logging.INFO)
    root.propagate = False  # loguru is the only sink, so a record is written once


# --- assembly --------------------------------------------------------------------------------------------------------
def build_app(cuga_app: Any = None, env: MutableMapping[str, str] | None = None) -> SelectorMiddleware:
    """The CUGA app wrapped with the selector. ``cuga_app`` and ``env`` are injectable for tests."""
    env = os.environ if env is None else env
    install_log_bridge()
    if cuga_app is None:
        from cuga.backend.server.main import app as cuga_app
    api = CugaApi(cuga_app.state.app_state, cuga_app.state.draft_app_state)
    port = CugaRuntimePort(api, env)
    switcher = BackendSwitcher(load_backends(env), port, api_key=env.get("OPENAI_API_KEY", ""))
    return SelectorMiddleware(cuga_app, build_harness_app(switcher, local_only), on_startup=port.sync_environment)


def __getattr__(name: str) -> Any:
    """``uvicorn harness_core.cuga_server:app`` builds the wrapped app on first access (importing CUGA then)."""
    if name == "app":
        globals()["app"] = build_app()
        return globals()["app"]
    raise AttributeError(name)
