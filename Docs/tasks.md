# Task: LLM backend selector (llama.cpp / Ollama) in the CUGA web UI

Status: **DONE, with one open check** (updated 2026-12-10). The app is running on `http://localhost:7860` with the saved backend
Ollama / `llama3.2-cpu:latest`.
Design: Option A (agreed). A wrapper serves CUGA plus `/harness/*` routes and injects a small selector widget into every HTML page.
Details: [`llm-backends.md`](llm-backends.md), ADR 66 in [`Architecture.md`](Architecture.md).

## Requirements (from the user)
- Select llama.cpp or Ollama in the web UI.
- The choice persists in the saved configuration and is shown again after a restart.
- A switch applies to the next chat call, with no restart.
- Base URL and model change together per backend.
- A failed switch is logged and falls back to the previous backend.
- Document supported backends and their configuration requirements.

## Done
- Code in `src/harness_core/`: `llm_backends.py`, `backend_switch.py`, `cuga_server.py`, `cuga_launch.py`, `static/llm_selector.js`.
- Unit tests: `tests/unit/test_llm_backends.py`, `test_backend_switch.py`, `test_cuga_server.py`, `test_cuga_launch.py`;
  `tests/unit/test_scripts.py` gained `StopSelectorWrapperTest` and `StopLauncherTest`.
- Config keys in `.env`, `.env.example`, `scenarios/shared.env.template`; `scripts/stop.sh` and its template copy match the new processes.
- Docs: `Docs/llm-backends.md`, `README.md`, `Docs/Quickstart.md`, `Docs/Architecture.md` (ADR 66), `Docs/troubleshooting.md`.
- Leftover saved config from my earlier tests fixed: saved config is Ollama `llama3.2-cpu:latest` (published v2 and draft).
- `scripts/use-profile.sh` keeps the new keys across profile switches (checked in a temp copy).

## Verified against the real CUGA (live app)
- Page contains the script tag; status API; switch with a real chat turn and no restart; rejections change nothing and are logged.
- Foreign `Origin` and forwarded requests are refused (401).
- Restart persistence (needed the `sync_environment` fix because `secrets.force_env = true`).
- Rollback with an injected rebuild failure: `rolledBack=True`, saved config identical.
- Browser (Chrome DevTools): the panel mounts, a switch updates label, note and saved config, Escape closes it; a refresh race was found and fixed.
- PDF upload (`rbash.pdf`, 43,885 bytes): 0.55 s on Ollama, 0.31 s after switching to llama.cpp. It never calls the chat model. The test
  document was deleted afterwards.
- Real llama.cpp switch: applied (saved config, running agent, model list). The next chat turn failed with llama.cpp `500 failed to load`
  because its model file `granite-4.2-8b-Q4_K_M.gguf` is missing; a direct `curl` to llama.cpp fails the same way. Switched back to
  Ollama; chat works again.

## Open (needs the user)
1. **Fix the llama.cpp model path** (Llama.app log: `/Users/alainairom/Devs/granite42/granite42/models/granite-4.2-8b-Q4_K_M.gguf` does not
   exist). Then switch to llama.cpp in the panel and run one chat turn. I did not change llama.cpp.
2. A switch while a chat turn is streaming was not tested.

## Known caveats
- With `secrets.force_env = true`, CUGA does not copy the saved model into the environment at start-up; `sync_environment` does it.
- A failed CUGA rebuild is only logged by CUGA itself, so the switcher verifies `agent.llm_config` after every switch.
- `running_llm()` reads `agent.llm_config`; `_runtime_llm` is empty under `force_env`.
- The probe lists models (`GET /models`); it does not load one, so a server with a missing model file still passes the switch.
- Upload speed is independent of the chat backend (see `incident-report-chat-upload-latency.md`).
