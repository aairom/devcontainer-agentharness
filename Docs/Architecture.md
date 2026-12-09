# Architecture

Design is described in [`agent-harness-devcontainer-plan.md`](agent-harness-devcontainer-plan.md). This file holds the
architecture flow and the Architecture Decision Records (ADRs) backed by evidence. Facts below were verified in
ST-1 (2026-12-09) on macOS arm64, Podman 6.2.1 (applehv machine), unless marked **UNVERIFIED**.

## Flow

```mermaid
flowchart LR
    L[labs 00-06] --> C[harness_core]
    S[scenarios local / hosted / watsonx] --> C
    C -->|AGENT_SETTING_CONFIG + env| CUGA[CUGA 0.4.6]
    CUGA --> LLM{LLM backend}
    LLM -->|host.containers.internal| LOCAL[llama.cpp / Ollama on host]
    LLM --> HOSTED[OpenAI-compatible API]
    LLM --> WX[watsonx.ai]
    DC[Dev container: Python 3.12 + uv] -.runs.-> C
```

## ADR table (ST-1 findings)

| # | Topic | Decision / fact | Evidence |
|---|---|---|---|
| 1 | CUGA package | PyPI `cuga==0.4.6` (latest; tags v0.4.2-v0.4.6), Apache-2.0, `Requires-Python >=3.11.5,<3.15`. Pin exactly. | `pypi.org/pypi/cuga/json`, wheel METADATA |
| 2 | Python | 3.12 (`python:3.12-slim`, resolved 3.12.16). `uv sync` works on linux/arm64. | container run |
| 3 | **Install size** | Default resolve pulls CUDA `torch` (nvidia/triton): **6.6 GB** `.venv`. With CPU index: **2.0 GB**, 299 packages. | `du -sh .venv` in both runs |
| 4 | **CPU torch recipe** | `[tool.uv.sources]` is ignored for transitive deps. `torch` and `torchvision` must be listed as **direct** dependencies in our `pyproject.toml`, with `explicit = true` index `https://download.pytorch.org/whl/cpu`. Result `torch 2.15.0+cpu`. | first attempt (transitive only) still gave CUDA wheels |
| 5 | CLI | `cuga start {demo,demo_skills,demo_crm,demo_docs,demo_health,demo_knowledge,demo_supervisor,travel_agent,manager,registry,appworld}`, plus `stop`, `status`, `viz`, `policy`, `knowledge`, `evaluate`, `purge`, `test-sandbox`. | `cuga --help` |
| 6 | `cuga doctor` | Exists but is a **GPU health check**, not an environment check. Do not use it for preflight; `harness_core.preflight` stays our own. | `cuga --help` |
| 7 | Bind address | `cuga start --host` defaults to `127.0.0.1`; A2A example scripts hardcode `uvicorn --host 127.0.0.1`. Fine for VS Code port forwarding; use `--host 0.0.0.0` only if ports are published with `-p`. | `cuga start --help`, `run_provider.sh` |
| 8 | Sandbox | `sandbox_mode='native'` needs macOS; in the Linux container CUGA falls back to `local` automatically. No privileged flags needed for baseline. `--sandbox` (remote, llm-sandbox) is optional and not used. | startup log |
| 9 | Model configs shipped | `settings.{openai,groq,watsonx,wxo,ollama,litellm,azure,...}.toml` all present. `settings.ollama.toml` exists, so Ollama can be a first-class local variant. | package listing |
| 10 | Optional extras | `acp evaluation e2b knowledge health opensandbox evolve wxo observability profiling`. watsonx Orchestrate route needs `cuga[wxo]`; Lab 6 may need `cuga[knowledge]` (verify in ST-7). | METADATA `Provides-Extra` |
| 11 | A2A example | Pin tag `v0.4.6`, path `docs/examples/a2a_two_cuga/` (`run_provider.sh`, `run_consumer.sh`, `*.supervisor.yaml`, `_preflight.py`). Scripts `cd "$(git rev-parse --show-toplevel)"` and use `uv run --no-sync`, so they need a **git checkout** (our `_sources/` clone) and a synced env there. Start order: registry :8001, provider :8002, consumer :7860. | raw files at v0.4.6 |
| 12 | Base image | `docker.io/library/python:3.12-slim`, 149 MB. **Corrected in ST-3 (ADR 21):** `sha256:d85015...` recorded here in ST-1 is the local per-arch image ID, not a pullable digest; the multi-arch index digest to pin is `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. | `podman image inspect`, `podman manifest inspect` |
| 13 | Podman state | Podman 6.2.1, machine `podman-machine-default` (applehv, 7 CPU, 6 GiB RAM, 100 GiB disk). `podman info` reports **Rootless: false** (rootful machine). Docker is **not installed**. | `podman info`, `which docker` |
| 14 | Host reachability (Podman, macOS) | From a container, `host.containers.internal` **and** `host.docker.internal` both reach host services (HTTP 200); `localhost` is refused (container loopback). A host server bound to `127.0.0.1` is still reachable on Podman macOS. | `reach.py`, `reach2.py` |
| 15 | Host reachability (Linux Docker) | **UNVERIFIED** (no Docker/Linux host). Keep `--add-host=host.docker.internal:host-gateway` and document that the server must bind `0.0.0.0` there. | - |
| 16 | Live ports | `9931` llama.cpp router (llama.app) LISTEN 127.0.0.1; `11434` Ollama LISTEN 127.0.0.1; `8080` unused. **Resolve rule conflict: default port 9931**; update `.bob/rules/local-llm.md` to drop the 8080 claim. | `lsof`, `curl` |
| 17 | llama.cpp gotcha | The Llama app serves models via a router with `--sleep-idle-seconds 300`; first request loads the model. Here `GET /v1/models` was 200 but `chat/completions` returned **500 "failed to load"** because `~/Library/Application Support/Llama/models.ini` points at a GGUF path that no longer exists. `provider.check()` must therefore do a real 1-token chat call, not only `/v1/models`. | server log |
| 18 | Tool calling (local) | Ollama `granite4.2:latest` via `/v1/chat/completions` returned `finish_reason=tool_calls` for a `get_account_revenue` tool. Recommended local model for Lab 1: Granite 4.2 on Ollama. The response also carries a `reasoning` field (harmless). | curl probe |
| 19 | llama.cpp tool-calling flags | **UNVERIFIED**: model file missing, so the llama.cpp path could not be exercised. Likely needs `--jinja`; confirm once a GGUF is available. Until then the local scenario documents Ollama as the verified tool-calling path and llama.cpp as supported once flags are confirmed. | - |
| 20 | Non-root user | **VERIFIED in ST-3**: image runs as `harness` (uid/gid 1000). `uv sync --frozen --group dev` and `cuga` work as non-root; the named `.venv` volume is owned by `harness` because the Containerfile pre-creates `/workspace/.venv`. Caveat: the Podman machine itself is rootful (ADR 13), so true rootless Podman remains untested. | ST-3 container run, `devcontainer up` |
| 21 | Pinned base and apt | Base pinned by index digest (ADR 12). apt pins for Debian 13: git 1:2.47.3-0+deb13u1, curl 8.14.1-2+deb13u7, jq 1.7.1-6+deb13u4, ca-certificates 20250419+deb13u1. The SAST scan (kics) requires apt pins and a HEALTHCHECK. Image size 289 MB. | `podman manifest inspect`, `apt-cache policy` |
| 22 | **uv musl vs glibc DNS** | The `ghcr.io/astral-sh/uv` binary is a static **musl** build. On this Podman VM, AAAA lookups take 16 s (timeout) and musl's resolver then fails with "Try again", so `uv sync` hung and failed, while glibc tools (curl, python) were only slowed by 4 s. The PyPI wheel of uv is a glibc build and installs the full lock in 30 s with default DNS. Decision: install uv from PyPI in a build stage and copy only `/install`. Workarounds if DNS is still slow elsewhere: `--dns=<resolver>` or `--dns-opt=no-aaaa`. | `podman run` experiments |
| 23 | `--env-file` semantics | Podman and Docker `--env-file` do **not** expand `${VAR}` and keep quotes literally. `.env.example` therefore repeats the URL for `OPENAI_BASE_URL` instead of `${LLM_BASE_URL}`; values must be unquoted. A missing file is a hard error, hence `initializeCommand: test -f .env \|\| cp .env.example .env`. | `podman run --env-file` test |
| 24 | Dev Containers CLI with Podman | `npx @devcontainers/cli@0.92.0 up --docker-path podman --workspace-folder .` succeeds in about 65 s (build, mounts, postCreate, remoteUser `harness`, ports metadata, host LLM answers HTTP 200). VS Code equivalent: setting `dev.containers.dockerPath = podman`. The VS Code extension itself was not opened (not installed here). | `devcontainer up` log |
| 25 | `HEALTHCHECK` | Added for the SAST policy. Podman builds OCI format by default, which drops HEALTHCHECK; `--format docker` keeps it. Advisory for the Dev Containers flow. | build output |
| 26 | `harness_core` import direction | Core never imports `labs`/`scenarios` statically; `load_provider()` uses `importlib` on `scenarios.<profile>.provider`, so a missing scenario is a clear `ProviderNotFound`. Enforced by an AST contract test (`tests/contract/test_import_direction.py`). | contract test |
| 27 | Offline model double | `fake_llm.FakeLLM` is a real HTTP server on localhost with scripted text/tool-call steps. The same fake drives `llm_client`, `preflight` and a real `CugaAgent` end to end, so tests exercise actual wiring without a model. | `tests/unit/test_cuga_factory.py` |
| 28 | `function_calling` needs tools | With no tools CUGA refuses `execution_mode="function_calling"` ("fails closed", zero model calls). Use `codeact` for tool-less agents; labs that use tools pass them explicitly. Real-SDK result: `function_calling` + one tool = 2 model requests and `tool_calls=[add -> 5]`. | real-SDK test |
| 29 | Secrets in `repr` | `Settings.api_key` is excluded from `repr`, and `redacted()` prints `set/unset`; found by a unit test. | `test_config.py` |
| 30 | pytest import mode | `--import-mode=importlib` avoids module-name clashes between the many `test_lab.py` / `test_provider.py` files planned in labs and scenarios. | `pyproject.toml` |
| 31 | Scenario data vs code | `scenario.toml` is the single source for `required_env`, the smoke prompt and the default settings file. `harness_core` reads scenario *files* (`profile_env.py`) and loads `provider.py` only through `importlib`, so the import-direction rule holds. A contract test checks all three folders have the same shape, placeholder-only templates and a template that covers `required_env`. | `tests/contract/test_scenario_contract.py` |
| 32 | `.env` merge policy | `use-profile.sh` keeps user values, never overwrites a real secret with a placeholder, generates `GATEWAY_TOKEN`, resets only backend-owned keys on a switch, and saves the profile you leave as `.env.saved-<profile>` (mode 600) so switching back restores it. `.env` is mode 600. | `tests/unit/test_profile_env.py` |
| 33 | `.env.*` ignore rule vs templates | `.gitignore` ignores `.env.*`, which also hid `scenarios/*/.env.template`; negation rules were added and checked with `git check-ignore` in a scratch repo. Writes of `.env.template` through the editor tool are blocked by the same pattern, so they are created from the shell. | scratch-repo check |
| 34 | Settings file for `local` | `settings.ollama.toml` hard-codes `http://localhost:11434/v1`, the container itself, so the local scenario keeps `settings.openai.toml` and reads URL and model from the environment. | CUGA `settings.ollama.toml` |
| 35 | Smoke token budget | The smoke call allows 512 tokens and fails on an empty answer. With 32 tokens `granite4.2` (a reasoning model) returned empty content and the test wrongly passed. | live run on Ollama |
| 36 | watsonx key name | `langchain-ibm` deprecates `WATSONX_APIKEY` in favor of `WATSONX_API_KEY`. Canonical name in templates; both accepted (`config.env_value`) and forwarded. watsonx is not OpenAI-compatible, so its provider supplies `smoke_chat()` using `ChatWatsonx`. | `langchain_ibm/chat_models.py` |
| 37 | CLI precedence | `smoke_llm.sh` reads `.env` ahead of the process environment (`prefer_file`), because inside a container the environment still holds values from container creation. Library code keeps "real environment wins". | `config.load_settings` |
| 38 | Feature flags and import order | `cuga.config` reads `advanced_features.*` (run receipt, tracker) when first imported; an environment variable set afterwards is silently ignored. `lab_support.feature_flags` sets the variable and the live setting (`settings.set`) and restores both. |
| 39 | Approval pause and resume | A tool approval stops the run before the tool executes. Detect it with `agent.graph.aget_state(...).next`; resume with `agent.invoke(None, thread_id=, action_response=ActionResponse(action_id="tool_approval", ...))`. `confirmed=False` cancels and the tool never runs. Wrapped by `lab_support.pending_approval` / `respond_to_approval`. |
| 40 | Policies are persisted and reloaded | CUGA writes policies to `.cuga/*.md` and a shared sqlite db and reloads them on the next start, so an earlier run's guard applies silently. Labs build agents with `ISOLATED_POLICIES` (`reset_policy_storage=True`, `filesystem_sync=False`, `auto_load_policies=False`). Found when a rerun answered with an old guard's text. |
| 41 | Tracker call order | The SDK path creates no experiment folder alone. Working order: `ActivityTracker()` (singleton), `set_base_dir`, `generate_session_id` (without it the file is named `.json` and hidden), `start_experiment`, then `invoke`. `start_experiment` returns nothing; the folder is `<base>/<tracker.experiment_folder>`. |
| 42 | `cuga viz` unavailable | `cuga viz` shells out to `cuga-viz`, which is not on PyPI. Lab 3 prints the trajectory steps as text (`lab_support.summarize_trajectory`) and saves them to `output/`. |
| 43 | One event loop per process | CUGA caches its model client, bound to the loop it was created in. `asyncio.run` per call failed with "Event loop is closed" on the second agent (intermittent against a real model). `lab_support.run` keeps one loop. |
| 44 | Demo tools | `demo_tools` is a tiny in-memory CRM (read tool, write tool). The write tool logs real changes in `UPDATES`, so labs and tests prove whether a guarded call ran instead of trusting the model's answer. |
| 45 | Tool-call record key | `result.tool_calls` entries use `arguments` (not `args`) plus `result`, `duration_ms`, `succeeded`. |

## Consequences for the plan

- ST-2: `pyproject.toml` includes `cuga==0.4.6`, direct `torch`/`torchvision`, and the CPU index (ADR 3-4).
- ST-3 (done): see ADR 20-25. The Podman VM DNS quirk (ADR 22) goes into `Docs/troubleshooting.md` in ST-9.
- ST-4 (done): see ADR 26-30.
- ST-5 (done): see ADR 31-37. Original note: `local` provider check does a real chat call (ADR 17); default URL uses port 9931 (ADR 16); Ollama is added as a documented local variant with `settings.ollama.toml` (ADR 9, 18).
- ST-6 (done): see ADR 38-45.
- ST-7: `fetch-cuga-sources.sh` clones tag `v0.4.6` (ADR 11); verify the `knowledge` extra for Lab 6 (ADR 10).
