"""Minimal OpenAI-compatible chat client (stdlib only) for Lab 0, smoke tests and preflight.

Deliberately tiny: it shows what the harness sends to a model, without any framework in between.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .config import Settings


class LLMError(RuntimeError):
    """Transport or protocol failure while talking to the model endpoint."""


@dataclass
class ChatReply:
    """Parsed first choice of a chat completion."""

    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    reasoning: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def tool_call_args(self, index: int = 0) -> dict[str, Any]:
        """Decoded JSON arguments of one tool call."""
        return json.loads(self.tool_calls[index]["function"]["arguments"] or "{}")


class ChatClient:
    def __init__(self, base_url: str, api_key: str = "", model: str = "", timeout: float = 60.0):
        if not base_url:
            raise LLMError("base_url is empty (OPENAI_BASE_URL). Run scripts/use-profile.sh <profile>.")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_settings(cls, settings: Settings, timeout: float = 60.0) -> ChatClient:
        return cls(settings.base_url, settings.api_key, settings.model_name, timeout)

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:  # nosec B310 - URL comes from .env
                return json.loads(resp.read().decode() or "{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise LLMError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMError(f"{method} {self.base_url}{path} failed: {getattr(exc, 'reason', exc)}") from exc
        except json.JSONDecodeError as exc:
            raise LLMError(f"{method} {path} returned invalid JSON") from exc

    def list_models(self, timeout: float | None = None) -> list[str]:
        """Model ids from ``GET /models``."""
        payload = self._request("GET", "/models", timeout=timeout)
        return [m.get("id", "") for m in payload.get("data", [])]

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
        timeout: float | None = None,
    ) -> ChatReply:
        """One chat completion; ``tools`` uses the OpenAI function-calling schema."""
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature}
        if tools:
            body["tools"] = tools
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        payload = self._request("POST", "/chat/completions", body, timeout=timeout)
        try:
            choice = payload["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"unexpected chat response shape: {str(payload)[:200]}") from exc
        return ChatReply(
            content=message.get("content") or "",
            tool_calls=message.get("tool_calls") or [],
            finish_reason=choice.get("finish_reason"),
            usage=payload.get("usage") or {},
            reasoning=message.get("reasoning") or message.get("reasoning_content") or "",
            raw=payload,
        )

    def ping(self, timeout: float = 30.0) -> ChatReply:
        """Real one-token chat call. ``/models`` alone can be 200 while chat returns 500 (ST-1 finding)."""
        return self.chat([{"role": "user", "content": "ping"}], max_tokens=1, timeout=timeout)
