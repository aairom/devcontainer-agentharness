# Troubleshooting

Start with `scripts/smoke_llm.sh`. It checks variables, then reachability, then one real model call, prints what is
wrong and the command that fixes it, and exits 0 only when the backend is ready. Backend-specific problems are in
`scenarios/<name>/TROUBLESHOOTING.md` ([local](../scenarios/local/TROUBLESHOOTING.md),
[hosted](../scenarios/hosted/TROUBLESHOOTING.md), [watsonx](../scenarios/watsonx/TROUBLESHOOTING.md)). This file holds
the cross-cutting items. Every row below was met while building the lab; the ADR number points to the evidence in
[`Architecture.md`](Architecture.md).

```mermaid
flowchart TD
    S[Something fails] --> Q{smoke_llm.sh exits 0?}
    Q -- no --> SC[Scenario TROUBLESHOOTING.md]
    Q -- yes --> L{Which lab?}
    L -->|0-3, 6| T[Tables below]
    L -->|5| A2[scripts/a2a.sh status, .run/a2a/*.log]
    L -->|scenario lab| SL[labs/scenario-labs README]
```

## Dev container and tools
| Symptom | Cause | Fix |
|---|---|---|
| `uv sync` very slow or "Try again" on Podman | The Podman VM answers IPv6 (AAAA) lookups only after a 16 s timeout; a musl uv binary then fails (ADR 22) | Use the default image (glibc uv); if needed add `"--dns-opt=no-aaaa"` to `runArgs` or `--dns=<your resolver>` |
| Container start fails: `.env` not found | `--env-file` is read before the file exists | The `initializeCommand` copies `.env.example`; or run `cp .env.example .env` yourself |
| Dev Containers extension still calls `docker` | Podman not configured | VS Code setting `"dev.containers.dockerPath": "podman"`; `podman machine` must be running |
| `.venv` not writable | Named volume created as root earlier | `podman volume rm agent-harness-venv`, reopen the container (ADR 20) |
| Value in `.env` ignored or has quotes in it | `--env-file` does not expand `${VAR}` and keeps quotes (ADR 23) | Plain `KEY=value`; repeat the URL instead of referencing another variable |
| Edited `.env` but the container still uses the old value | The container environment was fixed at creation | Labs read `.env` first (`prefer_file`, ADR 37); for other tools rebuild or re-source |
| A change to `pyproject.toml` has no effect | The lock file is stale | `uv lock && uv sync --group dev`; never use `pip` here |
| Port in use | 7860, 8001, 8002 taken; on macOS 5000 belongs to AirDrop | Change `APP_PORT`, `REGISTRY_PORT`, `PROVIDER_PORT`, `CONSUMER_PORT` in `.env`; never 5000 |
| `host.containers.internal` does not resolve | Running on the host, not in the container | On the host use `localhost`; in the container use the alias (ADR 14) |
| Web UI answers `Error: Agent request failed (ref <id>)` | The ref only hides the cause. Find it: `grep <id> .run/app.log` gives `Agent event stream failed (OpenAIConnectionError)`; a few lines up, `nodename nor servname provided` means the app (started on the host by `scripts/start.sh`) uses `OPENAI_BASE_URL=http://host.containers.internal:...`, a name that only resolves inside the container. A placeholder `MODEL_NAME=changeme-model-name` fails the same way at the next step | On the host, set `OPENAI_BASE_URL` and `LLM_BASE_URL` to `http://localhost:11434/v1` (Ollama) or `http://localhost:9931/v1` (llama.cpp) and `MODEL_NAME` to a model the server lists, then `scripts/stop.sh && scripts/start.sh`. Or start the app inside the dev container, where the alias resolves |
| Old behaviour persists after `scripts/stop.sh && scripts/start.sh` (for example uploads still use the GPU) | Before this fix `stop.sh` followed only the launcher's pid; if the launcher had died, the servers survived as orphans and kept serving | `stop.sh` now also finds servers by name (this project's `.venv/bin` running `uvicorn cuga.backend`, `uvicorn harness_core.`, `cuga start` or `harness_core.cuga_launch`). Check with `pgrep -fl "uvicorn (cuga.backend|harness_core)"`: nothing should be listed after a stop |
| Web UI settings (RAG, Knowledge) are gone after a restart | Older start without persistence, or changes were saved as a draft only | Start with `scripts/start.sh` (ADR 65 keeps `.cuga/dbs/`), then **Publish** in Manage; a restart applies the published version, not the draft |
| Model name in the web UI is stale after changing `.env` | The stored config keeps the model name from the first start, and since ADR 66 the saved backend and model win over `.env` at start-up | Pick the backend and model in the **LLM** panel (bottom right), or stop the app, remove `.cuga/dbs/` and start again (this resets all saved UI settings) |
| No **LLM** panel, a backend is greyed out, or a switch fails | See the table in [`llm-backends.md`](llm-backends.md#troubleshooting) (ADR 66) | Check `APP_START_CMD`, the `LLM_BACKEND_*` values and `.run/app.log` |

## Labs
| Symptom | Cause | Fix |
|---|---|---|
| `ERROR: ... is a 'local' scenario lab, but the active profile is ...` | Scenario labs belong to one profile (ADR 58) | `scripts/use-profile.sh <profile>`, or `--any-profile` for a dry run |
| Agent answers in prose, no tool call (Lab 1, 4, 6) | The model is weak at tool calling | Use a tool-capable model (verified: Ollama `granite4.2:latest`); in Lab 6 the knowledge agent also needs `execution_mode="function_calling"` (ADR 57) |
| The answer shows raw `<tool_call>...` text | Same cause as above, in the default execution mode | Use `function_calling` mode with at least one tool (ADR 28, 57) |
| `Code must use at least one variable or tool from context` | The supervisor's model answered instead of delegating (ADR 47) | Better tool-calling model; compare with the trajectory (Lab 3) |
| An old guard answers a new request in Lab 2 | CUGA persists policies in `.cuga/` and a sqlite db and reloads them (ADR 40) | Labs use `ISOLATED_POLICIES`; for your own code pass the same keyword arguments |
| `Event loop is closed` on the second agent | CUGA caches a client bound to the first loop (ADR 43) | Use `lab_support.run`, which keeps one loop |
| Receipt or trajectory missing | Feature flag set after `cuga.config` was imported (ADR 38) | Use `lab_support.feature_flags` |
| Trajectory file named `.json`, hidden | No session id (ADR 41) | Call `tracker.generate_session_id()` before `start_experiment` |
| `cuga viz` fails | It needs the `cuga-viz` package, which is not on PyPI (ADR 42) | Lab 3 prints the steps as text and saves them to `output/` |
| A tool times out | Sandbox runs each block for at most 30 s by default | `DYNACONF_ADVANCED_FEATURES__SANDBOX_EXECUTION_TIMEOUT=<seconds>` |
| Lab 6 fails at ingest | The embedding model or a tokenizer file is not cached and there is no internet (ADR 55, 60) | Run Lab 6 once online; the cache is `~/.cache/cuga/fastembed`, lost when the container is rebuilt |
| Lab 6 answer has no `[1] file` source | Retrieval ran first (ADR 64), so the model ignored the `[1]`-`[3]` context or, with nothing retrieved, did not search or cite `[sN]` ids (ADR 56, 57) | Use a tool-capable model; check the raw answer, not only that the lab exits 0 |
| `chat/completions` returns 500 while `/v1/models` is 200 (llama.cpp) | The router loads the model on the first request and the model path may be stale (ADR 17) | Check the server's model list and path; retry after the model loads |

## Lab 5 (A2A)
| Symptom | Cause | Fix |
|---|---|---|
| `GATEWAY_TOKEN is empty` | No token in `.env` | `scripts/use-profile.sh <profile>` generates one |
| `registry exited; see .run/a2a/registry.log` | Port busy, or the wheel lacks the registry config (ADR 48) | The launcher sets `MCP_SERVERS_FILE`; free the port or change `REGISTRY_PORT` |
| `401 bad or missing X-Gateway-Token` | Wrong header name (ADR 51) | Send `X-Gateway-Token`, not `Authorization` |
| `Connection refused` from the lab | Processes not up, or wrong start order | `scripts/a2a.sh status`, then `start` (registry, provider, consumer) |
| Processes left after a crash | The launcher's sessions outlive the shell (ADR 52) | `scripts/a2a.sh stop`; check with `pgrep -fl "uvicorn\|cuga start"` |
| Chat takes minutes on CPU | The prompt is about 8.6 k tokens and the model reads it on every new turn | Use a small CPU-pinned model (`llama3.2-cpu`, Modelfile with `PARAMETER num_gpu 0`), keep it loaded with `OLLAMA_KEEP_ALIVE=24h`; see `Docs/incident-report-chat-upload-latency.md` |
| Changed `MODEL_NAME` in `.env` but the old model still answers | The model name is also stored in the saved config (`llm.model` in `.cuga/dbs/cuga.db`) | Change it in the Manage page and publish, or update both rows, then restart |

## Scenario labs
| Symptom | Cause | Fix |
|---|---|---|
| A1 lists `huggingface.co` as blocked | An embedding model is not cached (ADR 60) | Run any lab once online, then repeat |
| A1 passes but the lab fails offline on your machine | The guard sees only this Python process, and only the hosts we tried | Also turn the network off for real |
| B1 asks for `MODEL_NAME_B` | Only one model configured | Set it in `.env` or pass `--model-b` |
| B1 row marked "answered without calling the tool" | That model skipped the tool | Its numbers are not comparable; pick another model |
| C1 says `Tracing: off` | Langfuse variables missing or flag not `true` (ADR 62) | Set all three `LANGFUSE_*` and `DYNACONF_ADVANCED_FEATURES__LANGFUSE_TRACING=true`; delivery is not checked |

## Cleaning up
- `scripts/a2a.sh stop` and `scripts/stop.sh` stop what the labs start; `stop.sh` also ends orphaned servers of this project and never touches other projects or unrelated processes.
- `scripts/cleanup.sh` removes `.venv`, `__pycache__`, `.run`; `scripts/cleanup-images.sh` removes pulled images.
- Volumes: `podman volume rm agent-harness-venv agent-harness-uv-cache`.
- Results in `output/` are kept; delete them yourself if you want them gone.
