"""Lab 5 - Two CUGAs over A2A: one agent harness calling another across the network.

Three processes (started by ``scripts/a2a.sh start``):
- registry  :REGISTRY_PORT  tool catalogue server CUGA expects to find (empty here)
- provider  :PROVIDER_PORT  a CUGA that exposes a "sales" specialist over the A2A protocol
- consumer  :CONSUMER_PORT  a CUGA with no tools, whose only agent is the provider

This script is the client: it reads the provider's AgentCard, sends one A2A ``message/send`` request straight to the
provider (steps 1-2), then asks the consumer, which reaches the provider by itself (step 3).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from typing import Any

from harness_core.config import read_env_file
from harness_core.io_utils import project_root

QUESTION = "What is the annual revenue of the Acme account?"
TOKEN_HEADER = "X-Gateway-Token"


class A2AError(RuntimeError):
    """A process is not reachable or answered with an error."""


def lab_ports(env: dict[str, str] | None = None) -> dict[str, int]:
    """Ports from the process environment, then ``.env``, then the defaults used by ``scripts/a2a.sh``."""
    file_env = read_env_file(project_root() / ".env")
    source = {**file_env, **(env if env is not None else os.environ)}
    return {
        "registry": int(source.get("REGISTRY_PORT") or 8001),
        "provider": int(source.get("PROVIDER_PORT") or 8002),
        "consumer": int(source.get("CONSUMER_PORT") or 7860),
    }


def gateway_token(env: dict[str, str] | None = None) -> str:
    file_env = read_env_file(project_root() / ".env")
    return ({**file_env, **(env if env is not None else os.environ)}).get("GATEWAY_TOKEN", "")


def _http(url: str, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: float = 600.0):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET")
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310 - local URL built from .env ports
            return json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raise A2AError(f"{url} -> HTTP {exc.code}: {exc.read().decode(errors='replace')[:300]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise A2AError(f"{url} not reachable ({getattr(exc, 'reason', exc)}). Run: scripts/a2a.sh start") from exc


def agent_card(port: int) -> dict[str, Any]:
    """The provider's public business card: name, protocol version, skills."""
    return _http(f"http://127.0.0.1:{port}/.well-known/agent.json", timeout=15)


def send_message(port: int, text: str, timeout: float = 600.0) -> dict[str, Any]:
    """A2A ``message/send`` (JSON-RPC 2.0). Returns the ``result`` task: ``status.state`` and the answer artifact."""
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {"message": {"role": "user", "parts": [{"kind": "text", "text": text}], "messageId": str(uuid.uuid4())}},
    }
    reply = _http(f"http://127.0.0.1:{port}/a2a", payload, timeout=timeout)
    if "error" in reply:
        raise A2AError(f"A2A error: {reply['error']}")
    return reply["result"]


def task_answer(task: dict[str, Any]) -> str:
    """Text of the first artifact of a finished A2A task."""
    for artifact in task.get("artifacts", []):
        for part in artifact.get("parts", []):
            if part.get("kind") == "text":
                return part["text"]
    return ""


def ask_consumer(port: int, token: str, text: str, timeout: float = 900.0) -> dict[str, Any]:
    """Ask the consumer through its token-protected ``/run`` endpoint (the web chat on the same port uses another path)."""
    if not token:
        raise A2AError("GATEWAY_TOKEN is empty. Run scripts/use-profile.sh <profile> to generate one.")
    return _http(f"http://127.0.0.1:{port}/run", {"query": text}, {TOKEN_HEADER: token}, timeout)


def main() -> None:
    ports = lab_ports()
    try:
        card = agent_card(ports["provider"])
    except A2AError as exc:
        raise SystemExit(f"ERROR: {exc}") from exc
    print(f"1) AgentCard of the provider: name={card.get('name')}  protocol={card.get('protocolVersion')}"
          f"  skills={[s.get('id') for s in card.get('skills', [])]}")
    print(f"2) Direct A2A call to the provider: {QUESTION!r}")
    task = send_message(ports["provider"], QUESTION)
    print(f"   state={task['status']['state']}   answer: {task_answer(task)}")
    print("3) Same question through the consumer, which has no tools and must delegate:")
    reply = ask_consumer(ports["consumer"], gateway_token(), QUESTION)
    print(f"   ok={reply.get('ok')}   answer: {reply.get('answer')}")
    print(f"\nChat UI of the consumer: http://127.0.0.1:{ports['consumer']}/")


if __name__ == "__main__":
    try:
        main()
    except A2AError as exc:
        sys.exit(f"ERROR: {exc}")
