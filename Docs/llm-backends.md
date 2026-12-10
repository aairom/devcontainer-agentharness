# LLM backend selector

The CUGA web UI (`scripts/start.sh`, port 7860) has a small **LLM** panel at the bottom right of every page. It switches the
chat model between **llama.cpp** and **Ollama** without restarting the app. This page lists the supported backends, what each
needs, how a switch works, and what it does **not** change.

```mermaid
flowchart LR
    B[Browser] -->|page request| W[SelectorMiddleware<br/>harness_core.cuga_server]
    W -->|passes through| C[CUGA web app]
    W -->|adds one script tag to HTML pages| B
    B -->|GET / POST /harness/backend| H[harness routes + BackendSwitcher]
    H -->|1 probe GET /models| M{Ollama :11434<br/>llama.cpp :9931}
    H -->|2 write saved config, env, rebuild agent| C
    H -.->|on failure: restore and rebuild| C
    C -->|chat calls| M
```

## Supported backends

| Backend | Id | Typical URL on the host | Typical URL inside the dev container | Notes |
|---|---|---|---|---|
| Ollama | `ollama` | `http://localhost:11434/v1` | `http://host.containers.internal:11434/v1` | Model names are Ollama tags, for example `llama3.2-cpu:latest`. |
| llama.cpp | `llamacpp` | `http://localhost:9931/v1` | `http://host.containers.internal:9931/v1` | `llama-server` with an OpenAI-compatible API. It usually serves one model, so the model is taken from `GET /v1/models`. |

Both must expose the OpenAI-compatible API, including `GET <base>/models` and `POST <base>/chat/completions`. No other backend
ids are accepted; an unknown id in `LLM_BACKENDS` is logged and ignored.

## Configuration (`.env`, listed in `.env.example`)

| Variable | Required | Meaning |
|---|---|---|
| `LLM_BACKENDS` | no | Comma-separated ids shown in the panel. Default: `ollama,llamacpp`. |
| `LLM_BACKEND_OLLAMA_URL` | for Ollama | Base URL **including `/v1`**. Empty or a placeholder (`changeme`, `your-`, `<...>`) means "not configured". |
| `LLM_BACKEND_OLLAMA_MODEL` | no | Default model for Ollama; used when the panel or API gives none. |
| `LLM_BACKEND_LLAMACPP_URL` | for llama.cpp | Base URL including `/v1`. |
| `LLM_BACKEND_LLAMACPP_MODEL` | no | Default model for llama.cpp. If empty and the server offers exactly one model, that one is used. |
| `OPENAI_API_KEY` | no | Sent as the bearer token when probing. Local servers ignore it. It is never logged or returned. |
| `APP_START_CMD` | yes | Must start the selector wrapper: `PYTHONPATH=src uv run python -m harness_core.cuga_launch start demo`. |

Rules for the values:
- Plain `KEY=value`, no quotes and no `${VAR}` (the container runtime's `--env-file` does not expand them).
- On the host use `localhost`; inside the dev container use `host.containers.internal`. `localhost` there is the container itself.
- Each backend must listen on an address the app can reach: Ollama on 11434, llama.cpp on 9931 on this machine. Never port 5000 on macOS.

### Backend-specific requirements
- **Ollama:** the model must already be pulled (`ollama list`). On a CPU-only host use a CPU-pinned model such as `llama3.2-cpu`
  (`PARAMETER num_gpu 0`). The panel offers every model Ollama lists, including embedding models such as `granite-embedding:278m`;
  pick a chat model.
- **llama.cpp:** start `llama-server` with a model **before** switching. `GET /v1/models` can answer 200 while chat fails when the model
  file is missing, so check the server log. Tool calling depends on the model and on the server's chat template (llama.cpp's `--jinja` option enables the model's own template;
  check your build's `llama-server --help`); a weak template gives prose instead of tool calls.
- **Tested against a real llama.cpp (2026-12-10).** The switch itself worked: the saved config and the running agent pointed at
  `http://localhost:9931/v1` with `ibm-granite/granite-4.2-8b-GGUF:Q4_K_M`, and the panel listed the model. The next chat turn then failed
  because llama.cpp answered `500 ... failed to load`: its model file (`granite-4.2-8b-Q4_K_M.gguf`) no longer exists at the path in its own
  log. The same 500 came back from a direct `curl` to `/v1/chat/completions`, so the cause is the llama.cpp install, not the selector.
  Note that `/v1/models` listed the model as `unloaded` and the switch still succeeded, because the probe only lists models and does not load one.
  The error the user sees in CUGA is a generic "Agent request failed (ref ...)"; the reference points to the real error in `.run/app.log`.
  A **successful** chat turn on llama.cpp was therefore not seen. Fix the model path in llama.cpp, then try again.

## How a switch works

1. **Validate:** the backend id must be known and configured. The server is probed with `GET <base>/models` (5 s). The model must be one
   the server offers; with no model given, the backend's default model or its single offered model is used.
2. **Snapshot** the saved published configuration, the draft, and the two environment values `OPENAI_BASE_URL` and `MODEL_NAME`.
3. **Apply**, in this order, under CUGA's draft lock: rewrite the latest published configuration in place (`llm.base_url` and
   `llm.model`; no new version is added to the history), update the draft, set the environment values, rebuild the live agent, then refresh
   the Manage-page draft agent (best effort).
4. **Verify** that the running agent really reports the new URL and model. CUGA itself only logs a failed rebuild and carries on with
   defaults, so this check is what catches a silent failure.
5. **Roll back** on any failure at steps 3 or 4: restore the snapshot, rebuild, log it, and report `failed` to the UI with
   `rolledBack: true`. If the restore also fails the log shows `CRITICAL` and the message tells you to run `scripts/stop.sh` and
   `scripts/start.sh`.

Switches are serialised, so two clicks cannot interleave. A request for the backend and model already in use returns `unchanged` and
touches nothing, unless the running agent differs from the saved setting (then it re-applies).

### What the panel and API return

| Result | HTTP | Meaning |
|---|---|---|
| `ok` | 200 | Switched and verified. New chats use it immediately. |
| `unchanged` | 200 | Already in use; nothing done. |
| `rejected` | 400 | Not applied and nothing changed: unknown backend, not configured, not reachable, model not offered, bad request body. |
| `failed` | 502 | Applying or verifying failed. `rolledBack` tells whether the previous backend was restored. |

### Persistence and restart
The choice is stored in CUGA's own saved configuration (`.cuga/dbs/cuga.db`, `llm.base_url` and `llm.model`), so the panel shows it again
after a restart and chat uses it. At start-up the wrapper also copies the saved URL and model into `OPENAI_BASE_URL` and `MODEL_NAME`,
because with this project's `secrets.force_env = true` CUGA's other agents read those from the environment, not from the saved block.
After a restart the saved choice wins over the `OPENAI_BASE_URL` and `MODEL_NAME` in `.env`. To go back to `.env`, pick that backend
in the panel.

## HTTP API (same machine only)

| Method and path | Purpose |
|---|---|
| `GET /harness/backend` | For each backend: configured, reachable, offered models, default model, error text; the saved selection; the running agent; `inSync`. |
| `POST /harness/backend` | Body `{"backend": "<id>", "model": "<name>"}`; `model` is optional. Returns the result above. |
| `GET /harness/selector.js` | The panel script (the only thing injected into pages is `<script defer src="/harness/selector.js">`). |

```bash
curl -s http://localhost:7860/harness/backend | python3 -m json.tool
curl -s -X POST http://localhost:7860/harness/backend -H 'Content-Type: application/json' \
     -d '{"backend":"ollama","model":"llama3.2-cpu:latest"}'
```

### Access control
`GET` and `POST /harness/backend` use CUGA's own management gate: when authentication is off, only direct loopback callers from
this app's own UI are allowed (no forwarding headers, a loopback `Host`, and a matching `Origin` if the browser sends one). Anything else gets 401. When
`auth.enabled=true`, a manage-role token is required. The script endpoint is public because it holds no data. URLs in responses
never contain credentials, and the API key is never written to the log.

## Logging
Lines are written by logger `harness_core.llm_backends` and appear in `.run/app.log` next to CUGA's own:

```
INFO     switching LLM backend to ollama (http://localhost:11434/v1), model granite4.2-cpu:latest; was ...
INFO     LLM backend is now ollama (http://localhost:11434/v1), model granite4.2-cpu:latest
WARNING  backend switch to 'llamacpp' rejected: llama.cpp at http://localhost:9931/v1 is not reachable: ...
ERROR    backend switch to llamacpp failed: <reason>; restoring the previous settings
WARNING  restored the previous LLM backend after a failed switch to llamacpp
```

## What a switch does not change
- **PDF upload and knowledge indexing.** They do not call the chat model. Embeddings run on the CPU with fastembed
  (`intfloat/multilingual-e5-small`, `DYNACONF_KNOWLEDGE__EMBEDDINGS__USE_GPU=false`). Switching backends neither speeds up nor slows down
  uploads; see [`incident-report-chat-upload-latency.md`](incident-report-chat-upload-latency.md).
- **Turns in progress.** Tested only with no chat turn running. New chats use the new backend; what happens to a turn that is mid-stream was not verified.
- **Other profiles.** `hosted` and `watsonx` are not selectable here. The panel only covers the two local servers.
- **Embedding provider.** Pointing embeddings at Ollama is a separate knowledge setting and triggers a re-index; not done here.

## How it is wired
CUGA 0.4.6 has no plugin hook and ships a precompiled UI, so the selector wraps the app instead of patching it:
`scripts/start.sh` runs `harness_core.cuga_launch`, which behaves like `cuga start demo` but makes the uvicorn child serve
`harness_core.cuga_server:app` (the stock app inside a thin ASGI wrapper). A `uv sync` therefore cannot remove it.
`starlette` is imported directly; it is installed as a CUGA dependency and is not declared separately.

| File | Role |
|---|---|
| `src/harness_core/llm_backends.py` | Backend list from `.env`, URL matching, probe, model choice |
| `src/harness_core/backend_switch.py` | The switch: validate, snapshot, apply, verify, roll back |
| `src/harness_core/cuga_server.py` | CUGA adapter, `/harness/*` routes, HTML injection, log bridge |
| `src/harness_core/cuga_launch.py` | Launcher that retargets the uvicorn child |
| `src/harness_core/static/llm_selector.js` | The panel |

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| No panel on the page | App started with plain `cuga start demo`, or the page is cached | Check `APP_START_CMD`; `pgrep -fl "uvicorn harness_core"` must list the server; hard-reload |
| Backend shows "(not reachable)" | Server not running, wrong port, or `localhost` used inside the container | Start it; `curl <url>/models`; use `host.containers.internal` in the container |
| Backend shows "(not configured)" | `LLM_BACKEND_<ID>_URL` empty or a placeholder | Set it in `.env`, then `scripts/stop.sh && scripts/start.sh` |
| "Choose a model for ..." | Several models offered and no default | Pick one in the panel, or set `LLM_BACKEND_<ID>_MODEL` |
| "does not offer model ..." | The tag is not served | Use a name from the list the message prints |
| Panel says the running agent differs from the saved setting | A rebuild failed earlier | Press **Apply** again, or restart; read `.run/app.log` |
| 401 on `/harness/backend` | Remote or proxied request, or a foreign `Origin` | Call it from this machine's own UI or `curl` on `localhost` |
| Chat fails right after a restart | The saved choice points at a server that is down | Start that server, or pick the other backend |
| `CRITICAL ... also failed` in the log | Restore could not rebuild the agent | `scripts/stop.sh && scripts/start.sh`; the saved config is restored first |
