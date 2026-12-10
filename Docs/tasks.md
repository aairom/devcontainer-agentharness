# Task: LLM backend selector (llama.cpp / Ollama) in the CUGA web UI

Status: **PAUSED** on 2026-12-10. Code and unit tests are done; wiring is partly done; docs and final verification are open.
Design: Option A (agreed). A wrapper serves CUGA plus `/harness/*` routes and injects a small selector widget into every HTML page.

## Requirements (from the user)
- Select llama.cpp or Ollama in the web UI.
- The choice persists in the saved configuration and is shown again after a restart.
- A switch applies to the next chat call, with no restart.
- Base URL and model change together per backend.
- A failed switch is logged and falls back to the previous backend.
- Document supported backends and their configuration requirements.

## STATE TO FIX FIRST WHEN YOU RESUME (leftovers from my testing)
1. **The saved CUGA config points at a fake test server that no longer exists.**
   `.cuga/dbs/cuga.db`, published version `2` and the `draft` row hold `llm.model = gguf-test-model` and
   `llm.base_url = http://127.0.0.1:51630/v1`. Version `1` is untouched (`llama3.2-cpu:latest`, no base_url).
   Until fixed, chat will fail. Fix: start Ollama, open the app, pick Ollama and `llama3.2-cpu:latest` in the selector
   (or `POST /harness/backend {"backend":"ollama","model":"llama3.2-cpu:latest"}`).
   Offline alternative: `scripts/stop.sh`, then in sqlite set versions `2` and `draft` back with
   `json_set(config_json,'$.llm.model','llama3.2-cpu:latest')` and `json_remove(config_json,'$.llm.base_url')`.
   Backup of the state before the selector work: `.cuga/dbs/cuga.db.bak-selector-20261210_113518`.
2. **The app is stopped** (you stopped it; nothing from this project is running, and `.run/app.pid` is gone). Start it with
   `bash scripts/start.sh`. Ollama and llama.cpp were also stopped by you; I did not restart them.
3. `.env` is correct (llama.cpp URL back to `http://localhost:9931/v1`). Temporary files in `/tmp` were removed.

## Done
- `src/harness_core/llm_backends.py` - backend registry, URL matching, probe, model choice.
- `src/harness_core/backend_switch.py` - transactional switch: validate, snapshot, apply, verify, roll back; logging.
- `src/harness_core/cuga_server.py` - `CugaApi`, `CugaRuntimePort` (incl. `sync_environment` at start-up), `/harness/*` routes,
  `SelectorMiddleware` (HTML injection + start-up hook), loguru bridge, `build_app`, lazy `app`.
- `src/harness_core/cuga_launch.py` - wraps `cuga start demo`, retargets uvicorn to `harness_core.cuga_server:app`.
- `src/harness_core/static/llm_selector.js` - the widget (labels, `aria-live`, no external URLs).
- Tests: `tests/unit/test_llm_backends.py`, `test_backend_switch.py`, `test_cuga_server.py`, `test_cuga_launch.py`;
  `tests/unit/test_scripts.py` gained `StopSelectorWrapperTest` and `StopLauncherTest`.
- Config: `.env`, `.env.example`, `scenarios/shared.env.template` have `LLM_BACKENDS`, `LLM_BACKEND_{OLLAMA,LLAMACPP}_{URL,MODEL}`
  and the new `APP_START_CMD`.
- `scripts/stop.sh` and `.bob/skills/project-lifecycle-scripts/templates/stop.sh` (kept identical) also match
  `uvicorn harness_core.` and `harness_core.cuga_launch`.
- Last verified: 105 unit tests of the four new modules pass, `ruff check src tests` clean, StopScript tests pass (21).

## Verified against the real CUGA (live app, 2026-12-10)
- Page contains the script tag; `/harness/selector.js` serves 200; `GET /harness/backend` shows reachability and models.
- Switch Ollama -> model `granite4.2-cpu:latest`: saved in published v2 and draft, logged, a real chat turn used it with no restart.
- Rejections (unreachable llama.cpp, unknown model) return 400, are logged and change nothing.
- Foreign `Origin` and `X-Forwarded-For` requests are refused (401).
- Restart persistence: the saved backend and model are shown again and used by chat (needed the `sync_environment` fix).
- llama.cpp path exercised only against `harness_core.fake_llm`, not a real llama.cpp.
- Rollback against the real CUGA with an injected rebuild failure: `rolledBack=True`, saved config identical, running agent unchanged.

## Open
1. Fix the leftover state above.
2. Run the whole suite: `bash .bob/skills/test-gate/scripts/run_tests.sh .` (must exit 0; it also needs a `test_<module>.py` per
   `src` module, which exists for the four new ones). Not run on the full project since the work started; only the new and stop tests were.
3. Docs: new `Docs/llm-backends.md` (backends, variables, model per backend, how a switch works, rollback, security gate,
   what is NOT affected: PDF upload and embeddings run on CPU fastembed and never call the chat LLM; llama.cpp notes).
   Update `README.md`, `Docs/Quickstart.md`, `Docs/Architecture.md` (new ADR row after ADR 65 + Mermaid flow), and
   `Docs/troubleshooting.md` (re-read it first; it was changed externally). Mention that `starlette` is used directly and comes with CUGA.
4. `scripts/start.sh` needs no change (`PYTHONPATH=src` is in `APP_START_CMD`). Check `scripts/use-profile.sh` keeps the new keys.
5. Browser check of the widget (chrome-devtools MCP), if available. The widget JS passed `node --check` only.
6. Real llama.cpp test: needs the user to start `llama-server` on 9931 (none is installed on PATH; Llama.app log showed a model load failure).
7. PDF upload after a switch: confirm it still works (use a small PDF; `input/` has none).
8. Final secrets scan: `.bob/skills/secure-config/scripts/scan_secrets.sh`; then `project-audit`.
9. Leave the app running at the end; final report with files changed, measured results, and what was not verified.

## Known caveats to state in the final report
- With `secrets.force_env = true`, CUGA does not copy the saved model into the environment at start-up; `sync_environment` does it.
- A failed CUGA rebuild is only logged by CUGA itself, so the switcher verifies `agent.llm_config` after every switch.
- `running_llm()` reads `agent.llm_config`; `_runtime_llm` is empty under `force_env`.
- Upload speed is independent of the chat backend (see `Docs/incident-report-chat-upload-latency.md`).
