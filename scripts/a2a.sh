#!/usr/bin/env bash
# Lab 5: start, stop or check the three CUGA processes (registry, provider, consumer), detached.
# Usage: scripts/a2a.sh start | stop | status
# Ports and the token come from .env (REGISTRY_PORT, PROVIDER_PORT, CONSUMER_PORT, GATEWAY_TOKEN); the model comes
# from the active profile. Pid files and logs are in .run/a2a/.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# Variables already exported by the caller (tests, CI) win over .env.
if [ -f .env ]; then
  while IFS='=' read -r key value; do
    case "$key" in ''|\#*) continue;; esac
    if [ -z "${!key+x}" ]; then export "$key=$value"; fi
  done < .env
fi

REGISTRY_PORT="${REGISTRY_PORT:-8001}"; PROVIDER_PORT="${PROVIDER_PORT:-8002}"; CONSUMER_PORT="${CONSUMER_PORT:-7860}"
RUN="$ROOT/.run/a2a"; PY=".venv/bin"
for port in "$REGISTRY_PORT" "$PROVIDER_PORT" "$CONSUMER_PORT"; do
  if [ "$port" = "5000" ] && [ "$(uname -s)" = "Darwin" ]; then echo "ERROR: port 5000 is reserved for AirDrop" >&2; exit 1; fi
done

alive() { [ -f "$RUN/$1.pid" ] && kill -0 "$(cat "$RUN/$1.pid")" 2>/dev/null; }

wait_http() { # name url seconds
  for _ in $(seq 1 "$3"); do
    curl -fs -m 2 -o /dev/null "$2" && return 0
    alive "$1" || { echo "ERROR: $1 exited; see $RUN/$1.log" >&2; return 1; }
    sleep 1
  done
  echo "ERROR: $1 did not answer on $2 within $3 s; see $RUN/$1.log" >&2; return 1
}

launch() { # name, then the command; runs detached with the environment of this script
  local name="$1"; shift
  if alive "$name"; then echo "$name already running (pid $(cat "$RUN/$name.pid"))"; return 0; fi
  # A new session, so the process is not killed when the shell that started it (a terminal, a tool call) ends.
  python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' "$@" >"$RUN/$name.log" 2>&1 &
  echo $! >"$RUN/$name.pid"
}

start() {
  [ -x "$PY/python" ] || { echo "ERROR: .venv is missing. Run: uv sync --frozen --group dev" >&2; exit 2; }
  [ -n "${GATEWAY_TOKEN:-}" ] || { echo "ERROR: GATEWAY_TOKEN is empty. Run scripts/use-profile.sh <profile>." >&2; exit 2; }
  mkdir -p "$RUN"
  export PYTHONPATH="src:."
  # Own database folder: CUGA otherwise writes its sqlite state into site-packages (.venv).
  export CUGA_DBS_DIR="$RUN/dbs"; mkdir -p "$CUGA_DBS_DIR"
  sed "s|__PROVIDER_PORT__|$PROVIDER_PORT|g" labs/05-a2a/consumer.supervisor.yaml >"$RUN/consumer.yaml"
  cp labs/05-a2a/provider.supervisor.yaml "$RUN/provider.yaml"

  MCP_SERVERS_FILE="$ROOT/labs/05-a2a/registry.yaml" DYNACONF_SERVER_PORTS__REGISTRY="$REGISTRY_PORT" \
    launch registry "$PY/cuga" start registry
  wait_http registry "http://127.0.0.1:$REGISTRY_PORT/applications" 90

  # Provider: inbound A2A on, supervisor routes it to the in-process specialist.
  DYNACONF_A2A__ENABLED=true DYNACONF_A2A__AGENT_NAME=cuga-provider \
  DYNACONF_A2A__AGENT_URL="http://127.0.0.1:$PROVIDER_PORT" DYNACONF_A2A__SUPERVISOR_CONFIG_PATH="$RUN/provider.yaml" \
  DYNACONF_A2A__SKILL_IDS='["sales"]' DYNACONF_SUPERVISOR__ENABLED=true DYNACONF_SUPERVISOR__CONFIG_PATH="$RUN/provider.yaml" \
  DYNACONF_SERVER_PORTS__REGISTRY="$REGISTRY_PORT" DYNACONF_SERVER_PORTS__DEMO="$PROVIDER_PORT" \
    launch provider "$PY/uvicorn" cuga.backend.server.main:app --host 127.0.0.1 --port "$PROVIDER_PORT"
  wait_http provider "http://127.0.0.1:$PROVIDER_PORT/.well-known/agent.json" 120

  # Consumer: A2A client only; /run (protected by GATEWAY_TOKEN) is the scriptable way in, the UI is on the same port.
  DYNACONF_A2A__ENABLED=false DYNACONF_SUPERVISOR__ENABLED=true DYNACONF_SUPERVISOR__CONFIG_PATH="$RUN/consumer.yaml" \
  DYNACONF_SERVER_PORTS__REGISTRY="$REGISTRY_PORT" DYNACONF_SERVER_PORTS__DEMO="$CONSUMER_PORT" \
  CUGA_EVENTS_ENABLED=true GATEWAY_TOKEN="$GATEWAY_TOKEN" \
    launch consumer "$PY/uvicorn" cuga.backend.server.main:app --host 127.0.0.1 --port "$CONSUMER_PORT"
  wait_http consumer "http://127.0.0.1:$CONSUMER_PORT/health" 120
  status
}

stop() {
  for name in consumer provider registry; do
    if alive "$name"; then
      pid="$(cat "$RUN/$name.pid")"
      # Each process leads its own session (see launch), so a negative pid reaches its children too
      # (`cuga start registry` runs the real registry server as a child).
      kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
      for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
      echo "stopped $name"
    fi
    rm -f "$RUN/$name.pid"
  done
}

status() {
  local rc=0
  for entry in "registry:$REGISTRY_PORT" "provider:$PROVIDER_PORT" "consumer:$CONSUMER_PORT"; do
    name="${entry%%:*}"; port="${entry##*:}"
    if alive "$name"; then echo "$name  up    http://127.0.0.1:$port  (pid $(cat "$RUN/$name.pid"))"
    else echo "$name  down  http://127.0.0.1:$port"; rc=1; fi
  done
  return $rc
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *) echo "Usage: scripts/a2a.sh start | stop | status" >&2; exit 2 ;;
esac
