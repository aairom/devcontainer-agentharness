"""Lab 5 offline tests: A2A client helpers against a tiny in-process HTTP server, plus the launcher script's checks.

The full three-process run is covered by the opt-in live test (needs `scripts/a2a.sh start` and a real model).
"""
import importlib.util
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

_spec = importlib.util.spec_from_file_location("lab05", Path(__file__).with_name("lab.py"))
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)

ROOT = Path(__file__).resolve().parents[2]
CARD = {"name": "cuga-provider", "protocolVersion": "0.3.0", "skills": [{"id": "sales"}]}
TASK = {"status": {"state": "completed"}, "artifacts": [{"parts": [{"kind": "text", "text": "Acme: 1.2M"}]}]}


class Handler(BaseHTTPRequestHandler):
    seen: ClassVar[list] = []

    def log_message(self, *args):
        pass

    def _send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, CARD) if self.path == "/.well-known/agent.json" else self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.seen.append((self.path, self.headers.get(lab.TOKEN_HEADER), body))
        if self.path == "/a2a":
            if body["params"]["message"]["parts"][0]["text"] == "boom":
                return self._send(200, {"jsonrpc": "2.0", "id": body["id"], "error": {"code": -1, "message": "bad"}})
            return self._send(200, {"jsonrpc": "2.0", "id": body["id"], "result": TASK})
        if self.path == "/run":
            if self.headers.get(lab.TOKEN_HEADER) != "secret":
                return self._send(401, {"error": "bad or missing X-Gateway-Token"})
            return self._send(200, {"ok": True, "answer": "Via A2A: Acme: 1.2M"})
        self._send(404, {})


@pytest.fixture()
def server():
    Handler.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def test_agent_card_and_message_send(server):
    assert lab.agent_card(server)["name"] == "cuga-provider"
    task = lab.send_message(server, "revenue?", timeout=5)
    assert task["status"]["state"] == "completed"
    assert lab.task_answer(task) == "Acme: 1.2M"
    path, _, body = Handler.seen[0]
    assert path == "/a2a" and body["method"] == "message/send" and body["jsonrpc"] == "2.0"


def test_jsonrpc_error_is_raised(server):
    with pytest.raises(lab.A2AError, match="A2A error"):
        lab.send_message(server, "boom", timeout=5)


def test_task_answer_without_artifacts():
    assert lab.task_answer({"status": {}}) == ""


def test_consumer_needs_the_token(server):
    assert lab.ask_consumer(server, "secret", "q", timeout=5)["answer"].startswith("Via A2A")
    assert Handler.seen[-1][1] == "secret"
    with pytest.raises(lab.A2AError, match="HTTP 401"):
        lab.ask_consumer(server, "wrong", "q", timeout=5)
    with pytest.raises(lab.A2AError, match="GATEWAY_TOKEN is empty"):
        lab.ask_consumer(server, "", "q")


def test_unreachable_port_points_at_the_launcher():
    with pytest.raises(lab.A2AError, match="scripts/a2a.sh start"):
        lab.agent_card(9)


def test_ports_and_token_resolution():
    assert lab.lab_ports({"REGISTRY_PORT": "1", "PROVIDER_PORT": "2", "CONSUMER_PORT": "3"}) == {
        "registry": 1, "provider": 2, "consumer": 3}
    assert lab.gateway_token({"GATEWAY_TOKEN": "abc"}) == "abc"


def test_main_reports_a_missing_provider(monkeypatch):
    monkeypatch.setattr(lab, "lab_ports", lambda: {"registry": 9, "provider": 9, "consumer": 9})
    with pytest.raises(SystemExit, match="scripts/a2a.sh start"):
        lab.main()


def test_main_runs_all_three_steps(server, monkeypatch, capsys):
    monkeypatch.setattr(lab, "lab_ports", lambda: {"registry": 9, "provider": server, "consumer": server})
    monkeypatch.setattr(lab, "gateway_token", lambda: "secret")
    lab.main()
    out = capsys.readouterr().out
    assert "name=cuga-provider" in out and "state=completed" in out and "Via A2A" in out


def _script(*args, env=None):
    import os

    return subprocess.run(["bash", str(ROOT / "scripts" / "a2a.sh"), *args], capture_output=True, text=True,
                          timeout=60, check=False, cwd=ROOT, env={**os.environ, **(env or {})})


def test_launcher_usage_and_status_when_down():
    assert _script().returncode == 2
    result = _script("status", env={"REGISTRY_PORT": "18001", "PROVIDER_PORT": "18002", "CONSUMER_PORT": "18003"})
    assert result.returncode == 1
    assert result.stdout.count("down") == 3


def test_launcher_refuses_without_a_token():
    # An empty GATEWAY_TOKEN in the environment wins over .env, so the check fires before any process starts.
    result = _script("start", env={"GATEWAY_TOKEN": ""})
    assert result.returncode == 2
    assert "GATEWAY_TOKEN is empty" in result.stderr


@pytest.mark.live
def test_live_three_process_chain():
    ports = lab.lab_ports()
    task = lab.send_message(ports["provider"], lab.QUESTION)
    assert task["status"]["state"] == "completed"
    reply = lab.ask_consumer(ports["consumer"], lab.gateway_token(), lab.QUESTION)
    assert reply["ok"] is True and "1" in reply["answer"]
