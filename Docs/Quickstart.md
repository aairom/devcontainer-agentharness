# Quickstart

Status: everything is built. Only the `local` profile has been run against a real model; `hosted` and `watsonx` have
offline tests only (see [instructor notes](instructor-notes.md#evidence-what-has-actually-been-run)).

## Prerequisites
- Podman (tested with 6.2.1 on macOS) or Docker, and VS Code with the Dev Containers extension. `uv` on the host is optional.
- Never use port 5000 on macOS (AirDrop).

## Open in the dev container
1. Podman only: set the VS Code user setting `"dev.containers.dockerPath": "podman"` and make sure `podman machine` is running.
2. Open the folder and run **Dev Containers: Reopen in Container**. `.env` is created from `.env.example` automatically.
   First start builds a 291 MB image and installs about 2 GB of Python packages (about 30 s of install on a warm network).
3. Without VS Code, use the CLI: `npx @devcontainers/cli up --docker-path podman --workspace-folder .`
   then `npx @devcontainers/cli exec --docker-path podman --workspace-folder . bash`.

Inside the container the project is `/workspace`, the user is `harness` (not root), and the host LLM is reached through
`host.containers.internal` (Podman) or `host.docker.internal` (Docker); `localhost` is the container itself.

## Set up without a container
1. `cp .env.example .env` and edit it (`.env` is git-ignored; never commit keys). Values must be plain `KEY=value`
   (no quotes, no `${VAR}`), because the container runtime reads the file as is.
2. `uv sync --group dev` (CPU-only torch, about 2 GB). After editing `pyproject.toml`, run `uv lock && uv sync --group dev`.

## Choose a model backend (scenario)
```bash
scripts/use-profile.sh local     # or hosted, watsonx   (--no-smoke to skip the model call, --list to list)
# edit .env: MODEL_NAME for local; also the key for hosted; key, URL and project/space for watsonx
scripts/smoke_llm.sh             # variables -> reachability -> one real model call; exit 0 means ready
```
- `use-profile.sh` keeps what you already typed, saves the old file as `.env.bak`, and saves the profile you leave as
  `.env.saved-<profile>`, so switching back restores your model name and keys.
- Each scenario has its own README and TROUBLESHOOTING: [`local`](../scenarios/local/README.md),
  [`hosted`](../scenarios/hosted/README.md), [`watsonx`](../scenarios/watsonx/README.md). Comparison:
  [`scenarios/README.md`](../scenarios/README.md).
- `local` needs a model server on the host (Ollama on 11434, llama.cpp on 9931) and a `MODEL_NAME` it lists.
- Run on the host, `host.containers.internal` does not resolve; use `localhost` there and the alias in the container.

## Per scenario: first ten minutes
| | `local` | `hosted` | `watsonx` |
|---|---|---|---|
| Before | Start Ollama (11434) or llama.cpp (9931) on the host; `ollama pull granite4.2` | Have an API key and base URL | Have an IBM Cloud API key and a project or space ID |
| Switch | `scripts/use-profile.sh local` | `scripts/use-profile.sh hosted` | `scripts/use-profile.sh watsonx` |
| Edit `.env` | `MODEL_NAME=<a model your server lists>` | `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `MODEL_NAME` | `WATSONX_API_KEY`, `WATSONX_URL`, `WATSONX_PROJECT_ID` or `WATSONX_SPACE_ID`, `MODEL_NAME` |
| Check | `scripts/smoke_llm.sh` | `scripts/smoke_llm.sh` | `scripts/smoke_llm.sh` |
| Scenario lab | `scripts/run-lab.sh A1` | `scripts/run-lab.sh B1` (also set `MODEL_NAME_B`) | `scripts/run-lab.sh C1 --approve` |
| Live check | `scripts/live-matrix.sh` | `scripts/live-matrix.sh` | `scripts/live-matrix.sh` |

## Run the labs
```bash
scripts/smoke_llm.sh        # must exit 0 first
scripts/run-lab.sh 0        # hello harness (no CUGA)
scripts/run-lab.sh 1        # hello agent
scripts/run-lab.sh 2 --deny # policies; omit the flag to be asked, or use --approve
scripts/run-lab.sh 3        # observability; report saved to output/
scripts/run-lab.sh 4        # supervisor with two specialists
scripts/run-lab.sh 6        # knowledge with citations (first run downloads a ~190 MB embedding model)
scripts/a2a.sh start        # Lab 5: registry + provider + consumer, detached (needs GATEWAY_TOKEN in .env)
scripts/run-lab.sh 5
scripts/a2a.sh stop         # always stop the three processes afterwards
scripts/run-lab.sh A1       # scenario lab: A1 (local), B1 (hosted), C1 (watsonx); each refuses other profiles
```
Each lab has a README with expected output and checkpoint questions; see [`labs/README.md`](../labs/README.md).
Agent labs need a model with tool calling (verified: Ollama `granite4.2:latest`); the first agent start takes ~10 s.

## Run the demo app
- Start: `scripts/start.sh` (runs `APP_START_CMD` detached and prints the URL; default is the CUGA demo on port 7860).
- Stop: `scripts/stop.sh`.
- Settings persistence (ADR 65): `start.sh` keeps the web UI settings in `.cuga/dbs/` (git-ignored, survives restarts, `uv sync` and `cleanup.sh`)
  and starts the knowledge engine enabled. In **Manage**, use **Publish** after changing settings: a restart applies the published
  version, not the draft. Override `CUGA_DBS_DIR`, `DYNACONF_STORAGE__PRESERVE_CONFIGS_ON_STARTUP` or `DYNACONF_KNOWLEDGE__ENABLED` in `.env`.
  After switching profile or model, also remove `.cuga/dbs/` (a stored model name can outlive the `.env` change, ADR 65).
  Uploaded documents are not part of this; Lab 6 stays ephemeral. To reset the settings, stop the app and remove `.cuga/dbs/`.

- Switch the chat model between llama.cpp and Ollama from the **LLM** panel (bottom right of every page). Set `LLM_BACKEND_*` in `.env`
  (see `.env.example`); the saved choice survives restarts. Details: [`llm-backends.md`](llm-backends.md). It does not change PDF upload speed.

## Test
- `bash .bob/skills/test-gate/scripts/run_tests.sh .` (live tests are opt-in).
- Offline lab tests need no model: `uv run pytest labs`.
- Against your backend: `scripts/live-matrix.sh` runs the live checks for the active profile and saves the log to `output/`
  (`--all` adds Labs 4 and 6; Lab 5 needs `scripts/a2a.sh start`). Only `local` has been run for real; see
  [`Docs/Architecture.md`](Architecture.md) ADR 58-63.

## Troubleshooting (full list: [`troubleshooting.md`](troubleshooting.md))
- `uv sync` is very slow or fails with "Try again" on Podman: the VM resolver is slow on IPv6 lookups. Rebuild with the
  default image (glibc uv) and, if needed, add `"--dns-opt=no-aaaa"` to `runArgs`, or `--dns=<your resolver>`.
- `.venv` not writable: `podman volume rm agent-harness-venv` and reopen the container.
- Container cannot reach the local LLM: use `host.containers.internal`, not `localhost`; check `lsof -i :9931 -i :11434`.
- `scripts/smoke_llm.sh` says what is wrong and which command fixes it; see the scenario's TROUBLESHOOTING.md.

## Clean up
- `scripts/cleanup.sh` removes `.venv`, `__pycache__`, `.run`.
- `scripts/cleanup-images.sh` removes the container images listed in `PROJECT_IMAGES`.
- Volumes: `podman volume rm agent-harness-venv agent-harness-uv-cache`.
