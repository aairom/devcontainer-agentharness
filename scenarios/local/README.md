# Scenario A: local model on the host (llama.cpp or Ollama)

**Story:** offline or privacy-bound training. The harness runs in the dev container; the model runs on your machine.
Nothing leaves the host.

## Setup

1. Start a model server on the host and confirm it answers:
   ```bash
   curl -s localhost:11434/v1/models     # Ollama (default port 11434)
   curl -s localhost:9931/v1/models      # llama.cpp on this project's host (verified port; 8080 was unused)
   lsof -i :11434 -i :9931 -i :8080      # what is actually listening
   ```
2. `scripts/use-profile.sh local --no-smoke`
3. Edit `.env`: set `MODEL_NAME` to an id that `GET /v1/models` lists. For Ollama change both URLs to port 11434.
4. `scripts/smoke_llm.sh` must end with `smoke test passed`.

From inside the dev container the host is `host.containers.internal` (Podman) or `host.docker.internal` (Docker);
`localhost` is the container itself. Both aliases were verified from a Podman container on macOS. On Linux Docker
`devcontainer.json` already adds `--add-host=host.docker.internal:host-gateway`.

The server must listen on an interface the container VM can reach, not only `127.0.0.1`. On this macOS setup the
Podman VM reaches host servers through the host alias; if your server binds elsewhere, the smoke test says so.

## Decisions

| Decision | Why |
|---|---|
| Keep `AGENT_SETTING_CONFIG=settings.openai.toml` | CUGA ships `settings.ollama.toml`, but it hard-codes `http://localhost:11434/v1`, which is the container itself. `settings.openai.toml` reads `OPENAI_BASE_URL` and `MODEL_NAME` from the environment. |
| `OPENAI_BASE_URL` repeats `LLM_BASE_URL` | `--env-file` does not expand `${VAR}`. |
| `check()` makes a real one-token chat call | llama.cpp answered `/v1/models` with 200 while chat returned 500 (its `models.ini` pointed at a missing GGUF file). `/models` alone gives false confidence. |
| Smoke token budget of 512 | Reasoning models (granite4.2, gpt-oss) spend tokens on hidden reasoning first; with 32 tokens `granite4.2` returned an empty answer. An empty answer fails the smoke test. |
| Ollama is a documented variant, not a fourth scenario | Same OpenAI-compatible wire protocol; only the port and model tag differ. |

## CUGA wiring

CUGA is configured entirely through environment variables, so `harness_core.cuga_factory` only exports
`AGENT_SETTING_CONFIG`, `MODEL_NAME`, `OPENAI_BASE_URL` and `OPENAI_API_KEY`. The key is ignored by local servers but
the OpenAI client requires a non-empty value (`local-not-used`).

## Verified and not verified

- Verified live (host, not container): the smoke test against Ollama with `granite4.2:latest` and `llama3.2:latest`;
  the wrong-model-name message; the llama.cpp "model failed to load" message.
- Tool calling through CUGA was verified only with Ollama `granite4.2:latest` (ST-1).
- Not verified: which llama.cpp flags give tool calling (probably `--jinja`; do not assume), and the smoke test from
  inside the running container (ST-8 live matrix).

Scenario lab **A1 Air-gap drill** arrives in ST-8.
