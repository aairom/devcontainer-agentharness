# Lab 5 - Agents over A2A

**Level:** advanced  **Time:** 25 min  **Needs:** Lab 4 done.

## Objective
Run two CUGA harnesses as separate network services and let one call the other through the open A2A protocol.

## Run
Three commands, in this order:
```bash
scripts/a2a.sh start     # registry, provider and consumer, detached, with health checks
scripts/run-lab.sh 5     # the client: AgentCard, direct call, call through the consumer
scripts/a2a.sh stop      # always stop them afterwards
```
`scripts/a2a.sh status` shows which of the three is up. Logs and pid files are in `.run/a2a/`.
The launcher refuses to start when `GATEWAY_TOKEN` in `.env` is empty. `scripts/use-profile.sh <profile>` generates
one; the value is never printed or committed.

## What happens
```mermaid
flowchart LR
    C[lab.py client] -->|1 AgentCard + 2 message/send| P
    C -->|3 POST /run + X-Gateway-Token| K
    K[consumer :CONSUMER_PORT<br/>no tools] -->|A2A message/send| P[provider :PROVIDER_PORT<br/>sales specialist]
    R[registry :REGISTRY_PORT<br/>empty catalogue]
    K -.-> R
    P -.-> R
```
| Process | Port variable | Role |
|---|---|---|
| registry | `REGISTRY_PORT` (8001) | tool catalogue CUGA expects to find; empty here |
| provider | `PROVIDER_PORT` (8002) | exposes a `sales` specialist at `/a2a`; AgentCard at `/.well-known/agent.json` |
| consumer | `CONSUMER_PORT` (7860) | has no tools; its only agent is the provider |

`CONSUMER_PORT` and `APP_PORT` (used by `scripts/start.sh`) are both 7860 by default. Do not run both at once, or
change one of them in `.env`.

Try the protocol by hand (replace the port if you changed it):
```bash
curl -s http://127.0.0.1:8002/.well-known/agent.json | head -c 400
curl -s -X POST http://127.0.0.1:8002/a2a -H 'Content-Type: application/json' -d '{
  "jsonrpc":"2.0","id":"1","method":"message/send",
  "params":{"message":{"role":"user","messageId":"m1","parts":[{"kind":"text","text":"Revenue of Acme?"}]}}}'
```
The consumer's `/run` endpoint is protected: send the token in the **`X-Gateway-Token`** header (not
`Authorization`), otherwise it answers 401 `bad or missing X-Gateway-Token`.

## Expected output (wording varies)
```
1) AgentCard of the provider: name=...  protocol=...  skills=['sales']
2) Direct A2A call to the provider: 'What is the annual revenue of the Acme account?'
   state=completed   answer: Acme's annual revenue is 1200000 USD.
3) Same question through the consumer, which has no tools and must delegate:
   ok=True   answer: ...1200000...
```
Startup takes about a minute; the first request takes up to two with a small local model.

## Checkpoint questions
1. What does the consumer know about the provider, and what must it not know (its tools? its model?)?
2. Why is the `X-Gateway-Token` needed on the consumer but not on the AgentCard?
3. The provider's specialist is plain Python (`harness_core.a2a_demo`). What would change if it were a remote agent?

## Common errors
| Message | Cause and fix |
|---|---|
| `GATEWAY_TOKEN is empty` (exit 2) | Run `scripts/use-profile.sh <profile>` or set a token in `.env`. |
| `ERROR: registry exited; see .run/a2a/registry.log` | Port busy. Change `REGISTRY_PORT`; never use 5000 on macOS. |
| `401 bad or missing X-Gateway-Token` | Wrong header name or token. Use `X-Gateway-Token`. |
| `Connection refused` from `run-lab.sh 5` | The processes are not up: `scripts/a2a.sh status`, then `start`. |
| Processes left after a crash | `scripts/a2a.sh stop`; check with `pgrep -fl "uvicorn\|cuga start"`. |

## Why not the upstream example scripts?
They need a git checkout of CUGA and patch its database module at import time. This lab uses the installed package
and our own YAML files, so it runs the same inside the dev container. See `Docs/Architecture.md`.
