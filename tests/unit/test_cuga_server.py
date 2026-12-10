"""cuga_server: runtime port, HTTP routes, HTML injection middleware and the loguru bridge, all against fakes."""
import asyncio
import copy
import gzip
import logging
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from harness_core import cuga_server
from harness_core.backend_switch import BackendSwitcher
from harness_core.cuga_server import (
    CugaApi,
    CugaRuntimePort,
    LoguruBridge,
    SelectorMiddleware,
    build_app,
    build_harness_app,
    install_log_bridge,
    local_only,
)
from harness_core.llm_backends import Backend, BackendError

OLLAMA = "http://localhost:11434/v1"
LLAMA = "http://localhost:9931/v1"


def run(coro):
    return asyncio.run(coro)


class FakeApi:
    """Stands in for CugaApi: an in-memory store plus a record of what the port did to the runtime."""

    def __init__(self, config=None, draft=None, version="2", running=("", "")):
        self.config = config if config is not None else {"llm": {"model": "m0", "api_key": "db://openai-api-key"}, "tools": []}
        self.version = version
        self.draft = draft
        self.running = running
        self.calls = []
        self.fail_replace = None
        self.fail_refresh = None
        self.write_ok = True
        self.lock = asyncio.Lock()

    async def load_published(self):
        return copy.deepcopy(self.config), self.version

    async def write_published(self, config, version):
        self.calls.append(("write_published", version))
        if not self.write_ok:
            raise BackendError("version not found")
        self.config = copy.deepcopy(config)

    async def load_draft(self):
        return copy.deepcopy(self.draft)

    async def save_draft(self, config):
        self.calls.append(("save_draft",))
        self.draft = copy.deepcopy(config)

    def draft_lock(self):
        return self.lock

    async def replace_runtime(self):
        self.calls.append(("replace_runtime",))
        if self.fail_replace:
            raise self.fail_replace
        llm = self.config.get("llm") or {}
        self.running = (llm.get("base_url", ""), llm.get("model", ""))

    async def refresh_draft(self, draft):
        self.calls.append(("refresh_draft",))
        if self.fail_refresh:
            raise self.fail_refresh

    def running_llm(self):
        return self.running


class RuntimePortTest(unittest.TestCase):
    def setUp(self):
        self.env = {"OPENAI_BASE_URL": OLLAMA, "MODEL_NAME": "env-model"}

    def port(self, api):
        return CugaRuntimePort(api, self.env)

    def test_current_prefers_the_saved_values_then_the_environment(self):
        saved = FakeApi({"llm": {"base_url": LLAMA, "model": "saved"}})
        self.assertEqual(run(self.port(saved).current()), (LLAMA, "saved"))
        bare = FakeApi({"llm": {"model": "only-model"}})
        self.assertEqual(run(self.port(bare).current()), (OLLAMA, "only-model"))
        self.assertEqual(run(self.port(FakeApi({})).current()), (OLLAMA, "env-model"))

    def test_sync_environment_follows_the_saved_backend(self):
        api = FakeApi({"llm": {"base_url": LLAMA, "model": "gguf"}})
        with self.assertLogs("harness_core.llm_backends", "INFO") as logs:
            run(self.port(api).sync_environment())
        self.assertEqual(self.env, {"OPENAI_BASE_URL": LLAMA, "MODEL_NAME": "gguf"})
        self.assertIn(LLAMA, logs.output[0])
        self.assertIn("gguf", logs.output[0])

    def test_sync_environment_only_sets_what_was_saved(self):
        run(self.port(FakeApi({"llm": {"model": "only-model"}})).sync_environment())
        self.assertEqual(self.env, {"OPENAI_BASE_URL": OLLAMA, "MODEL_NAME": "only-model"})
        run(self.port(FakeApi({})).sync_environment())
        self.assertEqual(self.env, {"OPENAI_BASE_URL": OLLAMA, "MODEL_NAME": "only-model"})

    def test_active_reports_the_running_agent(self):
        self.assertEqual(run(self.port(FakeApi(running=(LLAMA, "x"))).active()), (LLAMA, "x"))

    def test_apply_writes_published_in_place_keeps_other_settings_and_rebuilds(self):
        api = FakeApi()
        run(self.port(api).apply(LLAMA, "gguf"))
        self.assertEqual(api.config["llm"], {"model": "gguf", "api_key": "db://openai-api-key", "base_url": LLAMA})
        self.assertEqual(api.config["tools"], [])
        self.assertEqual(api.calls, [("write_published", "2"), ("replace_runtime",)])
        self.assertEqual(self.env, {"OPENAI_BASE_URL": LLAMA, "MODEL_NAME": "gguf"})

    def test_apply_updates_an_existing_draft_and_refreshes_the_draft_agent(self):
        api = FakeApi(draft={"llm": {"model": "m0"}, "knowledge": {"enabled": True}})
        run(self.port(api).apply(LLAMA, "gguf"))
        self.assertEqual(api.draft["llm"], {"model": "gguf", "base_url": LLAMA})
        self.assertEqual(api.draft["knowledge"], {"enabled": True})
        self.assertEqual([c[0] for c in api.calls], ["write_published", "save_draft", "replace_runtime", "refresh_draft"])

    def test_apply_does_not_create_a_draft_when_there_is_none(self):
        api = FakeApi(draft=None)
        run(self.port(api).apply(LLAMA, "gguf"))
        self.assertIsNone(api.draft)
        self.assertNotIn(("refresh_draft",), api.calls)

    def test_a_failing_draft_refresh_is_logged_not_fatal(self):
        api = FakeApi(draft={"llm": {}})
        api.fail_refresh = RuntimeError("draft agent broke")
        with self.assertLogs("harness_core.llm_backends", "WARNING") as logs:
            run(self.port(api).apply(LLAMA, "gguf"))
        self.assertIn("draft agent broke", logs.output[0])
        self.assertEqual(api.running, (LLAMA, "gguf"))

    def test_apply_needs_a_published_configuration(self):
        with self.assertRaisesRegex(BackendError, "no published configuration"):
            run(self.port(FakeApi(config={}, version=None)).apply(LLAMA, "gguf"))

    def test_apply_propagates_a_missing_version_so_the_switch_rolls_back(self):
        api = FakeApi()
        api.write_ok = False
        with self.assertRaisesRegex(BackendError, "version not found"):
            run(self.port(api).apply(LLAMA, "gguf"))
        self.assertEqual(self.env["MODEL_NAME"], "env-model", "the environment must not change when nothing was saved")

    def test_snapshot_then_restore_returns_everything_to_the_start(self):
        api = FakeApi(draft={"llm": {"model": "m0"}})
        port = self.port(api)
        before_config, before_draft = copy.deepcopy(api.config), copy.deepcopy(api.draft)
        snapshot = run(port.snapshot())
        run(port.apply(LLAMA, "gguf"))
        self.assertNotEqual(api.config, before_config)
        run(port.restore(snapshot))
        self.assertEqual((api.config, api.draft), (before_config, before_draft))
        self.assertEqual(self.env, {"OPENAI_BASE_URL": OLLAMA, "MODEL_NAME": "env-model"})
        self.assertEqual(api.running, ("", "m0"))
        self.assertEqual(api.calls[-2:], [("replace_runtime",), ("refresh_draft",)])

    def test_restore_removes_environment_values_that_were_not_set_before(self):
        self.env.clear()
        api = FakeApi()
        port = self.port(api)
        snapshot = run(port.snapshot())
        run(port.apply(LLAMA, "gguf"))
        self.assertIn("MODEL_NAME", self.env)
        run(port.restore(snapshot))
        self.assertEqual(self.env, {})

    def test_snapshot_is_a_deep_copy(self):
        api = FakeApi()
        snapshot = run(self.port(api).snapshot())
        api.config["llm"]["model"] = "changed"
        self.assertEqual(snapshot["config"]["llm"]["model"], "m0")

    def test_restore_without_a_saved_configuration_fails_loudly(self):
        with self.assertRaisesRegex(BackendError, "no saved configuration"):
            run(self.port(FakeApi()).restore({"config": None, "version": None, "draft": None, "env": {}}))

    def test_full_switch_with_the_real_switcher_rolls_back_when_the_rebuild_fails(self):
        api = FakeApi(config={"llm": {"base_url": OLLAMA, "model": "m0"}}, running=(OLLAMA, "m0"))
        port = self.port(api)
        calls = {"n": 0}
        original = api.replace_runtime

        async def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("model build failed")
            await original()

        api.replace_runtime = flaky
        switcher = BackendSwitcher(
            [Backend("llamacpp", "llama.cpp", LLAMA)], port, probe=lambda backend, key="", **kw: ["gguf"]
        )
        with self.assertLogs("harness_core.llm_backends", "WARNING"):
            result = run(switcher.switch("llamacpp"))
        self.assertEqual((result.kind, result.rolled_back), ("failed", True))
        self.assertEqual(api.config["llm"], {"base_url": OLLAMA, "model": "m0"})
        self.assertEqual(self.env["OPENAI_BASE_URL"], OLLAMA)


class CugaApiTest(unittest.TestCase):
    """running_llm and agent_id only read attributes; the store calls are exercised end to end against real CUGA."""

    def api(self, agent):
        return CugaApi(types.SimpleNamespace(agent=agent, agent_id="cuga-default"), types.SimpleNamespace())

    def test_running_llm_reads_the_agent_config(self):
        agent = types.SimpleNamespace(llm_config={"model": "gguf", "base_url": LLAMA}, _runtime_llm=None)
        self.assertEqual(self.api(agent).running_llm(), (LLAMA, "gguf"))

    def test_running_llm_uses_the_environment_url_when_the_config_has_none(self):
        agent = types.SimpleNamespace(llm_config={"model": "m"})
        with mock.patch.dict("os.environ", {"OPENAI_BASE_URL": OLLAMA}):
            self.assertEqual(self.api(agent).running_llm(), (OLLAMA, "m"))

    def test_running_llm_falls_back_to_the_model_object(self):
        llm = types.SimpleNamespace(model_name="from-object", openai_api_base=LLAMA)
        agent = types.SimpleNamespace(llm_config=None, _runtime_llm=llm)
        self.assertEqual(self.api(agent).running_llm(), (LLAMA, "from-object"))

    def test_running_llm_is_empty_when_the_agent_fell_back_to_defaults(self):
        agent = types.SimpleNamespace(llm_config=None, _runtime_llm=None)
        self.assertEqual(self.api(agent).running_llm(), ("", ""))
        self.assertEqual(self.api(None).running_llm(), ("", ""))

    def test_agent_id_defaults(self):
        self.assertEqual(CugaApi(types.SimpleNamespace(), None).agent_id, "cuga-default")
        self.assertEqual(self.api(None).agent_id, "cuga-default")


class HarnessAppTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi(config={"llm": {"base_url": OLLAMA, "model": "llama3"}}, running=(OLLAMA, "llama3"))
        self.env = {"OPENAI_BASE_URL": OLLAMA, "MODEL_NAME": "llama3"}
        backends = [Backend("ollama", "Ollama", OLLAMA, "llama3"), Backend("llamacpp", "llama.cpp", LLAMA)]
        offers = {"ollama": ["llama3", "granite"], "llamacpp": ["gguf"]}
        switcher = BackendSwitcher(
            backends, CugaRuntimePort(self.api, self.env), probe=lambda backend, key="", **kw: offers[backend.id]
        )
        self.allowed = True

        async def gate(request):
            if not self.allowed:
                raise HTTPException(401, "local access only")

        self.script = Path(tempfile.mkdtemp()) / "selector.js"
        self.script.write_text("console.log('widget');")
        self.client = TestClient(build_harness_app(switcher, gate, self.script))

    def test_get_status(self):
        res = self.client.get("/harness/backend")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["cache-control"], "no-store")
        data = res.json()
        self.assertEqual(data["selected"]["backend"], "ollama")
        self.assertEqual([b["id"] for b in data["backends"]], ["ollama", "llamacpp"])

    def test_post_switches_and_returns_the_result(self):
        with self.assertLogs("harness_core.llm_backends", "INFO"):
            res = self.client.post("/harness/backend", json={"backend": " LlamaCpp ", "model": ""})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual((res.json()["kind"], res.json()["model"]), ("ok", "gguf"))
        self.assertEqual(self.api.config["llm"]["base_url"], LLAMA)

    def test_post_rejection_is_a_400_with_the_reason(self):
        with self.assertLogs("harness_core.llm_backends", "WARNING"):
            res = self.client.post("/harness/backend", json={"backend": "ollama", "model": "missing"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("does not offer model 'missing'", res.json()["message"])

    def test_post_failure_is_a_502_with_rollback_information(self):
        self.api.fail_replace = RuntimeError("cannot build")
        with self.assertLogs("harness_core.llm_backends", "WARNING"):
            res = self.client.post("/harness/backend", json={"backend": "llamacpp"})
        self.assertEqual(res.status_code, 502)
        self.assertIs(res.json()["rolledBack"], False)  # the restore rebuild fails too, as the fake keeps failing

    def test_post_validates_the_body(self):
        for body in (b"not json", b"[]", b'{"model": "x"}', b'{"backend": 3}', b'{"backend": "ollama", "model": 4}'):
            res = self.client.post("/harness/backend", content=body)
            self.assertEqual(res.status_code, 400, body)
            self.assertFalse(res.json()["ok"])
        self.assertEqual(self.api.calls, [])

    def test_post_rejects_an_oversized_body(self):
        res = self.client.post("/harness/backend", content=b'{"backend":"' + b"a" * 5000 + b'"}')
        self.assertEqual(res.status_code, 400)
        self.assertIn("too large", res.json()["message"])

    def test_the_gate_protects_every_data_route(self):
        self.allowed = False
        self.assertEqual(self.client.get("/harness/backend").status_code, 401)
        self.assertEqual(self.client.post("/harness/backend", json={"backend": "ollama"}).status_code, 401)
        self.assertEqual(self.api.calls, [])

    def test_script_is_served_without_the_gate_and_not_cached(self):
        self.allowed = False
        res = self.client.get("/harness/selector.js")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["content-type"].split(";")[0], "text/javascript")
        self.assertEqual(res.headers["cache-control"], "no-store")
        self.assertIn("widget", res.text)

    def test_other_methods_are_refused(self):
        self.assertEqual(self.client.delete("/harness/backend").status_code, 405)

    def test_the_shipped_widget_exists_and_calls_only_the_harness_api(self):
        js = (cuga_server.STATIC_DIR / "llm_selector.js").read_text()
        self.assertIn("/harness/backend", js)
        self.assertNotIn("http://", js)
        self.assertNotIn("https://", js)
        self.assertIn("aria-live", js)


class LocalOnlyGateTest(unittest.TestCase):
    """local_only delegates to CUGA's gate and converts its FastAPI exception into a Starlette one."""

    def request(self):
        return Request({"type": "http", "method": "GET", "path": "/", "headers": [], "client": ("127.0.0.1", 1)})

    def with_gate(self, gate):
        deps = types.ModuleType("cuga.backend.server.auth.dependencies")
        deps.require_manage_or_local_access = gate
        names = ["cuga", "cuga.backend", "cuga.backend.server", "cuga.backend.server.auth"]
        modules = {name: types.ModuleType(name) for name in names}
        modules["cuga.backend.server.auth.dependencies"] = deps
        return mock.patch.dict(sys.modules, modules)

    def test_allowed_request_passes(self):
        async def gate(request):
            return None

        with self.with_gate(gate):
            self.assertIsNone(run(local_only(self.request())))

    def test_foreign_exception_becomes_a_starlette_http_exception_with_status_and_detail(self):
        class FastApiLike(Exception):
            status_code = 401
            detail = "not for remote callers"

        async def gate(request):
            raise FastApiLike()

        with self.with_gate(gate), self.assertRaises(HTTPException) as ctx:
            run(local_only(self.request()))
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (401, "not for remote callers"))

    def test_unknown_failure_is_forbidden(self):
        async def gate(request):
            raise RuntimeError("boom")

        with self.with_gate(gate), self.assertRaises(HTTPException) as ctx:
            run(local_only(self.request()))
        self.assertEqual(ctx.exception.status_code, 403)


INDEX = b"<!doctype html><html><head><title>t</title></head><body><div id=root></div></body></html>"


def cuga_like_app():
    async def index(request):
        return HTMLResponse(INDEX)

    async def api(request):
        return JSONResponse({"html": "<body></body>"})

    async def stream(request):
        async def gen():
            yield b"data: <body>one</body>\n\n"
            yield b"data: two\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    async def missing(request):
        return HTMLResponse(INDEX, status_code=404)

    async def text(request):
        return PlainTextResponse("<body></body>")

    async def encoded(request):
        return Response(gzip.compress(INDEX), media_type="text/html", headers={"content-encoding": "gzip"})

    async def post(request):
        return HTMLResponse(INDEX)

    async def chunked(request):
        async def gen():
            yield b"<html><body>a"
            yield b"b</body></html>"

        return StreamingResponse(gen(), media_type="text/html")

    async def bare(request):
        return HTMLResponse(b"<p>no body tag</p>")

    return Starlette(
        routes=[
            Route("/", index),
            Route("/api", api),
            Route("/stream", stream),
            Route("/missing", missing),
            Route("/text", text),
            Route("/encoded", encoded),
            Route("/post", post, methods=["GET", "POST"]),
            Route("/chunked", chunked),
            Route("/bare", bare),
        ]
    )


class MiddlewareTest(unittest.TestCase):
    def setUp(self):
        harness = Starlette(routes=[Route("/harness/x", lambda r: PlainTextResponse("harness"))])
        self.client = TestClient(SelectorMiddleware(cuga_like_app(), harness))

    def test_html_page_gets_the_script_once_before_the_closing_body_tag(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.content.count(cuga_server.SCRIPT_TAG), 1)
        self.assertTrue(res.content.endswith(cuga_server.SCRIPT_TAG + b"</body></html>"))
        self.assertEqual(int(res.headers["content-length"]), len(res.content))
        self.assertEqual(res.headers["content-type"], "text/html; charset=utf-8")

    def test_already_injected_pages_are_left_alone(self):
        once = self.client.get("/").content
        self.assertEqual(SelectorMiddleware._inject(types.SimpleNamespace(tag=cuga_server.SCRIPT_TAG), once), once)

    def test_page_without_a_body_tag_gets_the_script_appended(self):
        self.assertTrue(self.client.get("/bare").content.endswith(cuga_server.SCRIPT_TAG))

    def test_a_chunked_html_body_is_assembled_before_injecting(self):
        res = self.client.get("/chunked")
        self.assertEqual(res.content, b"<html><body>ab" + cuga_server.SCRIPT_TAG + b"</body></html>")
        self.assertEqual(int(res.headers["content-length"]), len(res.content))

    def test_json_text_and_event_streams_are_untouched(self):
        self.assertEqual(self.client.get("/api").json(), {"html": "<body></body>"})
        self.assertEqual(self.client.get("/text").text, "<body></body>")
        self.assertEqual(self.client.get("/stream").content, b"data: <body>one</body>\n\ndata: two\n\n")

    def test_error_pages_and_encoded_pages_are_untouched(self):
        self.assertEqual(self.client.get("/missing").content, INDEX)
        encoded = self.client.get("/encoded")  # the client decodes gzip; a stored tag would show up in the plain text
        self.assertEqual(encoded.content, INDEX)
        self.assertEqual(encoded.headers["content-encoding"], "gzip")

    def test_non_get_requests_are_untouched(self):
        self.assertEqual(self.client.post("/post").content, INDEX)

    def test_harness_paths_go_to_the_harness_app(self):
        self.assertEqual(self.client.get("/harness/x").text, "harness")

    def test_a_harness_prefix_lookalike_is_not_captured(self):
        self.assertEqual(self.client.get("/harnessy").status_code, 404)

    def test_lifespan_messages_pass_through(self):
        seen = []

        async def app(scope, receive, send):
            seen.append(scope["type"])

        middleware = SelectorMiddleware(app, harness_app=None)
        run(middleware({"type": "lifespan"}, None, None))
        self.assertEqual(seen, ["lifespan"])

    def lifespan(self, hook, messages=("lifespan.startup", "lifespan.shutdown")):
        order = []

        async def app(scope, receive, send):
            for _ in messages:
                order.append((await receive())["type"])

        async def receive_factory():
            queue = list(messages)

            async def receive():
                return {"type": queue.pop(0)}

            return receive

        async def go():
            middleware = SelectorMiddleware(app, None, on_startup=hook)
            await middleware({"type": "lifespan"}, await receive_factory(), None)

        run(go())
        return order

    def test_the_startup_hook_runs_before_the_app_sees_startup_and_only_once(self):
        order = []

        async def hook():
            order.append("hook")

        async def app(scope, receive, send):
            for _ in range(2):
                order.append((await receive())["type"])

        async def go():
            queue = ["lifespan.startup", "lifespan.shutdown"]

            async def receive():
                return {"type": queue.pop(0)}

            await SelectorMiddleware(app, None, on_startup=hook)({"type": "lifespan"}, receive, None)

        run(go())
        self.assertEqual(order, ["hook", "lifespan.startup", "lifespan.shutdown"])

    def test_a_failing_startup_hook_is_logged_and_does_not_block_startup(self):
        async def hook():
            raise RuntimeError("store unavailable")

        with self.assertLogs("harness_core.llm_backends", "ERROR") as logs:
            order = self.lifespan(hook)
        self.assertEqual(order, ["lifespan.startup", "lifespan.shutdown"])
        self.assertIn("store unavailable", logs.output[0])

    def test_the_pathsend_shortcut_is_hidden_from_the_app(self):
        seen = {}

        async def app(scope, receive, send):
            seen.update(scope["extensions"])
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        sent = []

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "method": "GET", "path": "/", "extensions": {"http.response.pathsend": {}, "x": {}}}
        run(SelectorMiddleware(app, None)(scope, None, send))
        self.assertEqual(seen, {"x": {}})
        self.assertEqual(sent[0]["status"], 204)


class LoguruBridgeTest(unittest.TestCase):
    def setUp(self):
        from loguru import logger

        self.logger = logger
        self.lines = []
        self.sink = logger.add(lambda message: self.lines.append(message.record["message"]), level="DEBUG")
        self.log = logging.getLogger("harness_core.test_bridge")
        self.saved = (list(logging.getLogger("harness_core").handlers), logging.getLogger("harness_core").propagate)

    def tearDown(self):
        self.logger.remove(self.sink)
        root = logging.getLogger("harness_core")
        root.handlers[:] = self.saved[0]
        root.propagate = self.saved[1]

    def test_records_reach_loguru_with_their_level_and_message(self):
        install_log_bridge()
        self.log.info("switching to %s", "llamacpp")
        self.log.critical("rollback failed")
        self.assertEqual(self.lines, ["switching to llamacpp", "rollback failed"])

    def test_install_is_idempotent_so_a_record_is_written_once(self):
        install_log_bridge()
        install_log_bridge()
        self.assertEqual(sum(isinstance(h, LoguruBridge) for h in logging.getLogger("harness_core").handlers), 1)
        self.log.warning("once")
        self.assertEqual(self.lines, ["once"])

    def test_exceptions_are_attached(self):
        install_log_bridge()
        try:
            raise ValueError("bad")
        except ValueError:
            self.log.exception("failed")
        self.assertEqual(self.lines, ["failed"])


class BuildAppTest(unittest.TestCase):
    def test_build_app_wires_the_wrapped_app_from_the_environment(self):
        cuga = cuga_like_app()
        cuga.state.app_state = types.SimpleNamespace(agent=None, agent_id="cuga-default")
        cuga.state.draft_app_state = types.SimpleNamespace(agent=None)
        env = {"LLM_BACKEND_OLLAMA_URL": OLLAMA, "LLM_BACKENDS": "ollama", "OPENAI_API_KEY": "local-not-used"}
        saved = (list(logging.getLogger("harness_core").handlers), logging.getLogger("harness_core").propagate)
        try:
            app = build_app(cuga, env)
        finally:
            logging.getLogger("harness_core").handlers[:] = saved[0]
            logging.getLogger("harness_core").propagate = saved[1]
        self.assertIsInstance(app, SelectorMiddleware)
        self.assertIs(app.app, cuga)
        self.assertGreaterEqual(len(app.harness_app.routes), 3)
        self.assertTrue(TestClient(app).get("/").content.endswith(b"</body></html>"))

    def test_module_attribute_other_than_app_is_an_attribute_error(self):
        with self.assertRaises(AttributeError):
            cuga_server.__getattr__("nothing")


if __name__ == "__main__":
    unittest.main()
