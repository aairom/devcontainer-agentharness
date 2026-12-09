# Quickstart

Status: dev container (ST-3) and scenario switching (ST-5) ready. Labs arrive in ST-6 and later.

## Prerequisites
- Podman (tested with 6.2.1 on macOS) or Docker, and VS Code with the Dev Containers extension. `uv` on the host is optional.
- Never use port 5000 on macOS (AirDrop).

## Open in the dev container
1. Podman only: set the VS Code user setting `"dev.containers.dockerPath": "podman"` and make sure `podman machine` is running.
2. Open the folder and run **Dev Containers: Reopen in Container**. `.env` is created from `.env.example` automatically.
   First start builds a 289 MB image and installs about 2 GB of Python packages (about 30 s of install on a warm network).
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

## Run
- Start: `scripts/start.sh` (runs `APP_START_CMD` detached and prints the URL; default is the CUGA demo on port 7860).
- Stop: `scripts/stop.sh`.

## Test
- `bash .bob/skills/test-gate/scripts/run_tests.sh .` (live tests are opt-in with `-m live`).

## Troubleshooting (more in ST-9)
- `uv sync` is very slow or fails with "Try again" on Podman: the VM resolver is slow on IPv6 lookups. Rebuild with the
  default image (glibc uv) and, if needed, add `"--dns-opt=no-aaaa"` to `runArgs`, or `--dns=<your resolver>`.
- `.venv` not writable: `podman volume rm agent-harness-venv` and reopen the container.
- Container cannot reach the local LLM: use `host.containers.internal`, not `localhost`; check `lsof -i :9931 -i :11434`.
- `scripts/smoke_llm.sh` says what is wrong and which command fixes it; see the scenario's TROUBLESHOOTING.md.

## Clean up
- `scripts/cleanup.sh` removes `.venv`, `__pycache__`, `.run`.
- `scripts/cleanup-images.sh` removes the container images listed in `PROJECT_IMAGES`.
- Volumes: `podman volume rm agent-harness-venv agent-harness-uv-cache`.
