"""Deterministic test double: an in-process OpenAI-compatible server with scripted replies.

Used by unit tests (and offline labs) so nothing needs a real model. Each ``POST /chat/completions`` pops the next
scripted step; when the script is exhausted the last step repeats unless ``strict=True``.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self


@dataclass
class Step:
    """One scripted assistant turn: plain text, or tool calls as ``(name, arguments)`` pairs."""

    content: str = ""
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    status: int = 200

    def message(self, index: int) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or None}
        if self.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": f"call_{index}_{i}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }
                for i, (name, args) in enumerate(self.tool_calls)
            ]
        return msg


def text(content: str) -> Step:
    return Step(content=content)


def tool_call(name: str, **arguments: Any) -> Step:
    return Step(tool_calls=[(name, arguments)])


def failure(status: int = 500) -> Step:
    return Step(status=status)


class FakeLLM:
    """Context manager running the fake server on a free localhost port."""

    def __init__(self, script: list[Step] | None = None, models: list[str] | None = None, strict: bool = False):
        self.script = list(script or [text("fake reply")])
        self.models = models if models is not None else ["fake-model"]
        self.strict = strict
        self.requests: list[dict[str, Any]] = []
        self._index = 0
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None, "FakeLLM is not started"
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def _next_step(self) -> tuple[int, Step | None]:
        with self._lock:
            i = self._index
            self._index += 1
        if i < len(self.script):
            return i, self.script[i]
        return i, None if self.strict else self.script[-1]

    def start(self) -> FakeLLM:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence test output
                pass

            def _send(self, status: int, body: dict[str, Any]):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.endswith("/models"):
                    self._send(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in fake.models]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                body["_authorization"] = self.headers.get("Authorization")
                fake.requests.append(body)
                if not self.path.endswith("/chat/completions"):
                    return self._send(404, {"error": "not found"})
                i, step = fake._next_step()
                if step is None:
                    return self._send(500, {"error": "fake script exhausted"})
                if step.status != 200:
                    return self._send(step.status, {"error": "scripted failure"})
                reason = "tool_calls" if step.tool_calls else "stop"
                self._send(200, {
                    "id": f"fake-{i}",
                    "object": "chat.completion",
                    "model": body.get("model", "fake-model"),
                    "choices": [{"index": 0, "message": step.message(i), "finish_reason": reason}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
                })

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()
