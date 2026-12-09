# Master Implementation Plan - Didactic Agent Harness on Dev Containers (CUGA)

> Status: READY FOR REVIEW. Nothing below is implemented yet. A coding agent executes it sub-task by sub-task (section 11).
> Language: English. Sizing is relative (S / M / L); no calendar estimates.
> Terminology: "CUGA" is used as in the request. The upstream README ([cuga-project/cuga-agent](https://github.com/cuga-project/cuga-agent)) describes it as "the enterprise agent harness" / "Configurable Generalist Agent"; documentation in this project quotes the README wording where it describes upstream behavior.

## Table of Contents
1. [Goal and Scope](#1-goal-and-scope)
2. [Requirement Traceability (10 rules)](#2-requirement-traceability-10-rules)
3. [Architecture and Separation of Concerns](#3-architecture-and-separation-of-concerns)
4. [Target Repository Layout](#4-target-repository-layout)
5. [Profile Mechanism and Auto-Detection](#5-profile-mechanism-and-auto-detection)
6. [The Three Scenarios](#6-the-three-scenarios)
7. [Dev Container Specification](#7-dev-container-specification)
8. [Labs 0-6 (backend agnostic)](#8-labs-0-6-backend-agnostic)
9. [Testing Strategy](#9-testing-strategy)
10. [Troubleshooting Index and Deployment](#10-troubleshooting-index-and-deployment)
11. [Implementation Sub-Tasks](#11-implementation-sub-tasks)
12. [Decisions Taken, Assumptions, Open Items](#12-decisions-taken-assumptions-open-items)
13. [Sources](#13-sources)

---

## 1. Goal and Scope

Build a teaching lab that explains what an **agent harness** is (the code around a model: tool loop, policies,
budgets, observability, multi-agent coordination) by running a real harness, **CUGA**, inside a **dev container**.

The same labs run against three interchangeable LLM backends, each a self-contained scenario folder:

| Scenario | Folder | Backend |
|---|---|---|
| A. Local-first | `scenarios/local/` | llama.cpp on the host, OpenAI-compatible API (Ollama allowed as variant) |
| B. Hosted-first | `scenarios/hosted/` | Any OpenAI-compatible hosted API (OpenAI, LiteLLM/Azure-style base URL; Groq as documented variant) |
| C. Enterprise | `scenarios/watsonx/` | IBM watsonx.ai (optional watsonx Orchestrate route as stretch) |

Non-goals: building a new agent framework; reimplementing CUGA features; cloud-hosted learner environments
(Codespaces/Colab are pointers only, because the UI rule requires local execution with no cloud dependency).

Upstream facts this plan relies on (from the CUGA README and `.env.example`): Python 3.11.5-3.14 supported, 3.12
recommended; `uv sync --python 3.12`; `.env` copied from `.env.example`; provider selected by
`AGENT_SETTING_CONFIG` (`settings.openai.toml`, `settings.groq.toml`, `settings.watsonx.toml`, `settings.wxo.toml`);
OpenAI-compatible endpoints via `OPENAI_BASE_URL`; CLI `uv run cuga start <mode>` (`demo_crm`, `manager --crm`,
`demo_knowledge`, `demo_supervisor`); trajectory viewer `cuga viz`; run receipts via `run_receipt = true`; A2A
two-process example on ports 7860 / 8001 / 8002.

---

## 2. Requirement Traceability (10 rules)

| # | Requirement | Where satisfied |
|---|---|---|
| 1 | Dev containers as primary environment, consistent Dockerfile + devcontainer.json | Section 7; one `.devcontainer/Containerfile` (valid as Dockerfile) and one `devcontainer.json` shared by all scenarios |
| 2 | CUGA as reference integration pattern | `src/harness_core/cuga_factory.py`, Labs 1-6, scenario README "CUGA wiring" sections |
| 3 | Profile switching via `scripts/use-profile.sh`, no code duplication | Section 5; scenarios hold data + one small provider each; core is shared |
| 4 | Markdown docs: pedagogy, architecture decisions, step-by-step setup per scenario | `Docs/`, `scenarios/<name>/README.md`, ADR table in `Docs/Architecture.md` |
| 5 | Identical structure per scenario with own `.env` template, config, code | Section 4 "Scenario folder contract"; enforced by a contract test |
| 6 | Labs 0-6 agnostic to backend | Section 8; labs import only `harness_core`, never `scenarios.*` |
| 7 | Environment-based init, auto-detect backend | Section 5; `harness_core.config.load_profile()` |
| 8 | Separation: harness core / scenario-specific / educational content | `src/harness_core/` vs `scenarios/` vs `labs/` (import-direction rule in section 3) |
| 9 | Troubleshooting + gotchas per backend | `scenarios/<name>/TROUBLESHOOTING.md`; index in section 10 |
| 10 | Master plan with differences, integration points, execution steps | This document |

Project rules also honored (`.bob/rules/*`): uv instead of pip, `.venv`, `.env` + `.env.example`, no hard-coded
secrets/URLs/e-mails, `Docs/` for all docs except `README.md` (with License section), `scripts/` executable,
`input/` read recursively and `output/` timestamped, never port 5000, English only, `.gitignore` via `git-hygiene`,
tests gated by `test-gate`, final `project-audit`.

---

## 3. Architecture and Separation of Concerns

```
                       EDUCATIONAL CONTENT                 (depends on core only)
              labs/00 ... labs/06   +   Docs/   +   scenario READMEs
                              |
                              v
                      HARNESS CORE  (src/harness_core)     (no scenario imports)
   config.load_profile -> BackendProvider (Protocol) -> llm_client / cuga_factory / preflight / fake_llm
                              ^
                              | registry discovers by profile name (plugin pattern)
                       SCENARIO IMPLEMENTATIONS            (depend on core only)
         scenarios/local        scenarios/hosted        scenarios/watsonx
         (scenario.toml, .env.template, provider.py, README, TROUBLESHOOTING, tests)

 DEV CONTAINER (Python 3.12 + uv)  <-- runs everything; .env injected; ports 7860 8001 8002 forwarded
```

Import-direction rules (enforced by a pytest AST check):
1. `labs/*` may import `harness_core` only.
2. `scenarios/*` may import `harness_core` only.
3. `harness_core` imports neither `labs` nor `scenarios` directly; it loads a scenario provider by name through the
   registry (`importlib`, path `scenarios.<profile>.provider`).

Agent lifecycle shown to learners:

```
request -> [Intent Guard] -> plan -> select tools -> [Tool Approval / ToolGuard] -> execute (sandbox)
        -> observe -> loop until done or budget -> answer
        -> trajectory (cuga viz) + run receipt (tokens, model calls, tool calls, time)
```

Reconciling "own implementation per scenario" with "no code duplication": each scenario owns only what truly differs
(variables, defaults, reachability/credential checks, docs). Everything behavioral lives once in the core.

---

## 4. Target Repository Layout

```
.devcontainer/
  Containerfile                 # single image, valid as Dockerfile; lint with container-images skill
  devcontainer.json
  post-create.sh                # uv sync, create .env if missing, run use-profile default
src/harness_core/
  __init__.py
  config.py                     # env loading, profile detection, dataclass Settings
  backend.py                    # BackendProvider Protocol, registry, load_provider(profile)
  llm_client.py                 # minimal OpenAI-compatible chat client (Lab 0, smoke test)
  cuga_factory.py               # build CugaAgent / supervisor from active Settings
  preflight.py                  # shared checks: required vars, DNS/TCP, then provider.check()
  fake_llm.py                   # deterministic test double (scripted tool calls)
  io_utils.py                   # recursive input/ reader, timestamped output/ writer
scenarios/
  README.md                     # comparison table and how to add a scenario
  local/                        # same files in each scenario (contract below)
  hosted/
  watsonx/
labs/
  README.md                     # lab map, levels, checkpoint questions index
  00-hello-harness/ 01-hello-agent/ 02-policies/ 03-observability/
  04-supervisor/ 05-a2a/ 06-stretch-knowledge/      # each: README.md, lab.py (or run scripts), test_lab.py
  scenario-labs/                # A1 air-gap drill, B1 cost lens, C1 governed agent (README + code)
scripts/
  use-profile.sh  smoke_llm.sh  start.sh  stop.sh  cleanup.sh  cleanup-images.sh
  fetch-cuga-sources.sh         # clones cuga-agent at a pinned tag into _sources/ (git-ignored) for example scripts
tests/
  unit/  contract/  live/       # live = marked, opt-in
input/.gitkeep  output/.gitkeep
Docs/
  Quickstart.md  Architecture.md  agent-harness-devcontainer-plan.md  instructor-notes.md  troubleshooting.md
README.md                       # diagrams (architecture + workflow), License section
.env.example  .gitignore  pyproject.toml  uv.lock
```

### Scenario folder contract (identical in all three)
```
scenarios/<name>/
  __init__.py
  scenario.toml          # name, title, required_env[], optional_env[], default_agent_setting, smoke_prompt, notes
  .env.template          # profile block copied into .env by use-profile.sh (placeholders only)
  provider.py            # class Provider(BackendProvider): env_defaults(), check(settings), describe()
  README.md              # pedagogy, decisions, step-by-step setup, CUGA wiring, scenario lab link
  TROUBLESHOOTING.md     # symptoms -> causes -> fixes, gotchas
  tests/test_provider.py # offline unit tests (no network)
```
A contract test (`tests/contract/test_scenario_contract.py`) fails if any scenario deviates from this shape, if a
`.env.template` contains a real-looking secret, or if a variable in `required_env` is missing from the template.

---

## 5. Profile Mechanism and Auto-Detection

**Selecting a profile:** `scripts/use-profile.sh <local|hosted|watsonx>`
1. Validates the argument against folders in `scenarios/`.
2. Backs up an existing `.env` to `.env.bak`, then writes `.env` = shared header + `scenarios/<name>/.env.template`,
   preserving any user-filled values for keys that already exist (never overwrites a real secret with a placeholder).
3. Writes `HARNESS_PROFILE=<name>` into `.env` (single source of truth) and `.active-profile` (git-ignored, for scripts).
4. Runs `scripts/smoke_llm.sh` unless `--no-smoke` is passed; prints next steps.

**Auto-detection at runtime** (`harness_core.config.load_profile()`), precedence:
1. `HARNESS_PROFILE` env var (set by `.env`).
2. Heuristic from variables: `WATSONX_APIKEY` present -> `watsonx`; else `OPENAI_BASE_URL` pointing to a private/host
   address (localhost, `host.*.internal`, RFC1918) -> `local`; else `OPENAI_API_KEY` or `GROQ_API_KEY` -> `hosted`.
3. Otherwise raise a clear error listing available profiles and the exact `use-profile.sh` command to run.

The heuristic only logs "inferred profile X" and never silently overrides an explicit setting.

**What each provider contributes:** `env_defaults()` (e.g. `AGENT_SETTING_CONFIG`), `check(settings)` (reachability or
credential sanity, returns a list of actionable problems), `describe()` (one paragraph shown by `smoke_llm.sh`).
`cuga_factory` and `llm_client` stay provider-agnostic because CUGA is configured entirely through the environment
(`AGENT_SETTING_CONFIG`, keys, `MODEL_NAME`).

---

## 6. The Three Scenarios

### 6.1 Scenario A - `scenarios/local/` (llama.cpp, "Sovereign classroom")
| Item | Specification |
|---|---|
| Story | Offline or privacy-bound training; harness in container, model on host |
| `.env.template` keys | `HARNESS_PROFILE=local`, `AGENT_SETTING_CONFIG=settings.openai.toml`, `OPENAI_BASE_URL=${LLM_BASE_URL}` (e.g. host alias + `/v1`), `OPENAI_API_KEY=local-not-used`, `MODEL_NAME=<served model name>`, `LLM_BASE_URL=<host-reachable URL>` |
| Host reachability | Docker: `host.docker.internal` (Linux needs `--add-host=host.docker.internal:host-gateway` in `runArgs`); Podman: `host.containers.internal`. Documented per engine in README. |
| llama.cpp port | Project rules cite 9931 and 8080 (conflict noted in `.bob/rules/local-llm.md`). Template defaults to 9931 as the rule's base URL `http://localhost:9931/v1`; README shows `lsof -i :8080 -i :9931` to confirm. URL always read from `.env`. |
| Server flags to document | Bind to an interface reachable from the container VM (not only 127.0.0.1); use a model/chat template that supports tool calling (verify exact llama.cpp flags in ST-1; do not assume) |
| `provider.check()` | TCP connect to the base URL; `GET /v1/models`; warn if `MODEL_NAME` not listed; hint about 127.0.0.1 binding |
| Extra lab | **A1 Air-gap drill**: disable network, run Labs 1 and 3, read receipt; list what still needs preloading (embedding model for knowledge features) |
| Gotchas | `localhost` inside container is the container; small models may loop or skip tools; first request slow (model load); Ollama variant uses its own port and `ollama serve` |

### 6.2 Scenario B - `scenarios/hosted/` (OpenAI-compatible hosted API, "Fast start")
| Item | Specification |
|---|---|
| Story | Short workshops; reliable tool calling; learners hold an API key |
| `.env.template` keys | `HARNESS_PROFILE=hosted`, `AGENT_SETTING_CONFIG=settings.openai.toml`, `OPENAI_API_KEY=<your-key>`, `OPENAI_BASE_URL` (optional; LiteLLM/Azure-style gateways), `MODEL_NAME=<model>`; commented Groq variant (`GROQ_API_KEY`, `settings.groq.toml`) |
| `provider.check()` | Key present and not a placeholder; DNS/TCP to base URL host; optional `GET /models`; warns on obviously mistyped base URL (missing `/v1`) |
| Extra lab | **B1 Cost lens**: enable `run_receipt`, run one task under two `MODEL_NAME`s or reasoning settings, tabulate tokens/model calls/tool calls/time |
| Gotchas | Rate limits and quotas; proxy/TLS interception in corporate networks; data leaves machine; never paste keys into chat or commits |

### 6.3 Scenario C - `scenarios/watsonx/` (IBM watsonx.ai, "Enterprise track")
| Item | Specification |
|---|---|
| Story | IBM-aligned enablement; governance and audit-trail discussion |
| `.env.template` keys | `HARNESS_PROFILE=watsonx`, `AGENT_SETTING_CONFIG=settings.watsonx.toml`, `WATSONX_APIKEY`, `WATSONX_PROJECT_ID` (or `WATSONX_SPACE_ID`), `WATSONX_URL` (region endpoint), `MODEL_NAME` |
| Stretch route | watsonx Orchestrate: `settings.wxo.toml`, `WXO_API_KEY`, `WXO_INSTANCE_URL`, requires the `cuga[wxo]` extra; documented but not in baseline tests |
| `provider.check()` | Exactly one of project/space ID set; URL looks like a watsonx endpoint; key present; no network call beyond smoke test |
| Extra lab | **C1 Governed agent**: Tool Approval policy (Lab 2) plus optional Langfuse/OpenLit tracing env vars from CUGA `.env.example`, producing an audit-trail narrative |
| Gotchas | Model availability differs by region; project vs space confusion; entitlement errors surface as auth failures; fallback command to switch to `local` or `hosted` |

### 6.4 Differences and integration points
| Criterion | A local | B hosted | C watsonx |
|---|---|---|---|
| Internet at runtime | No | Yes | Yes |
| Credentials | Dummy key | Provider key | IBM key + project/space |
| `AGENT_SETTING_CONFIG` | `settings.openai.toml` | `settings.openai.toml` (or groq) | `settings.watsonx.toml` |
| Reliability of tool calling | Model dependent | High | High (model dependent) |
| Privacy | Highest | Lowest | Enterprise-governed |
| Integration points shared by all | `HARNESS_PROFILE`, `MODEL_NAME`, `scripts/use-profile.sh`, `scripts/smoke_llm.sh`, `harness_core` API, the three forwarded ports |

Default profile: **A (local)**, matching the project's local-first rules; B is the documented fast fallback.

---

## 7. Dev Container Specification

One image and one `devcontainer.json` for all scenarios (rule 1). Scenario differences are data in `.env`, not container forks.

- **Containerfile:** pinned `python:3.12-slim` tag (move to digest after ST-1); install `git curl jq ca-certificates`;
  copy `uv` from a pinned `ghcr.io/astral-sh/uv` image (multi-stage); create non-root user compatible with rootless
  Podman; no secrets or keys in layers; no `COPY .env`. Must pass `.bob/skills/container-images/scripts/lint_containerfile.sh`.
- **devcontainer.json (fields and rationale):**
  - `build.dockerfile = Containerfile`, `context = ..`
  - `initializeCommand`: create `.env` from `.env.example` if absent so `--env-file` never fails
  - `runArgs`: `--env-file ${localWorkspaceFolder}/.env`, plus `--add-host=host.docker.internal:host-gateway` (harmless on Podman/Mac; needed on Linux Docker)
  - `mounts`: named volumes for `.venv` and uv cache (speed, avoid host/container binary mix)
  - `forwardPorts`: 7860, 8001, 8002 (never 5000); `portsAttributes` labels
  - `postCreateCommand`: `bash .devcontainer/post-create.sh` (uv sync, default profile if none)
  - `customizations.vscode.extensions`: Python, Ruff, YAML, TOML, REST Client
  - `remoteUser`: non-root
- **Podman:** set the Dev Containers extension docker path to `podman`; document socket start; verified in ST-3.
- **Config/secrets:** `.env` git-ignored; `.env.example` lists all variables for all profiles; CUGA `/run` protected by a
  generated `GATEWAY_TOKEN` in Lab 5 (never `CUGA_RUN_ALLOW_UNAUTHENTICATED` except as a documented local-only warning).
- **CUGA install source (assumption, verify in ST-1):** `cuga` pinned from PyPI in `pyproject.toml`; reference example
  scripts (A2A) fetched read-only by `scripts/fetch-cuga-sources.sh` from `cuga-project/cuga-agent` at a pinned tag into `_sources/`.

---

## 8. Labs 0-6 (backend agnostic)

All labs call `harness_core.load_settings()` and `harness_core.cuga_factory`; none mention a scenario. Each lab folder:
`README.md` (objective, prerequisites, steps, expected output, checkpoint questions, common errors), code, `test_lab.py`
(offline test with `fake_llm`, plus one `@pytest.mark.live` check).

| Lab | Level | Title | Outcome | CUGA feature |
|---|---|---|---|---|
| 0 | Beginner | Hello Harness | ~40-line loop: model -> tool call -> result -> answer; learner sees what a harness is | none (uses `llm_client`) |
| 1 | Beginner | Hello Agent | `CugaAgent(tools=[get_account_revenue])`, `agent.invoke`, print `result.answer` | SDK |
| 2 | Intermediate | Guardrails | Tool Approval on an "update account" tool plus an Intent Guard; show blocked vs approved | Policies SDK / `/manage` |
| 3 | Intermediate | See inside | `tracker_enabled`, `cuga viz`; `run_receipt = true`, print `result.receipt` | observability |
| 4 | Intermediate | Supervisor | Two specialists behind `CugaSupervisor`; run `demo_supervisor`, then own code | supervisor |
| 5 | Advanced | Two CUGAs over A2A | registry :8001, provider :8002, consumer :7860; `curl /.well-known/agent.json`; JSON-RPC `message/send` | A2A example |
| 6 | Stretch | Knowledge and beyond | Document Q&A with citations from `input/`; pointers to events service and Evolve memory | `demo_knowledge` |
| A1 / B1 / C1 | Scenario | see 6.1-6.3 | Live in `labs/scenario-labs/`, each runs only under its profile and says so | receipts, policies, tracing |

Real-world use cases mapped to upstream workflows: revenue-operations report with approval gate, knowledge assistant
with citations, supervisor routing between specialists, recurring report via the separate events service (stretch).

Optional add-on documented in `labs/README.md`: `cuga-harness-kit init --targets bob` to give Bob the `using-cuga`,
`build-tool`, `author-policy` skills (writes into git-ignored `.bob/skills` and an `AGENTS.md` managed block).

---

## 9. Testing Strategy

| Level | What | Network/LLM |
|---|---|---|
| Unit | core (`config`, `backend`, `preflight`, `io_utils`), each scenario provider, labs with `fake_llm` | none |
| Contract | scenario folder shape, `.env.template` keys vs `scenario.toml`, no real-looking secrets, import-direction rule, `.env.example` covers all variables read in code | none |
| Shell | `use-profile.sh` (temp dir): switching A->B->C keeps user values, creates backup, rejects unknown profile; Bats or pytest-subprocess | none |
| Container | build image, lint Containerfile, start headless, `uv sync`, run unit suite inside | image build only |
| Live (opt-in, `-m live`) | `smoke_llm.sh`, Lab 1, Lab 3, Lab 5 health check per profile; results written to `output/` as `YYYYmmdd_HHMMSS_<name>` | yes |
| Debugging | `cuga viz`, run receipts, debugpy in container, preflight messages | - |

Checkpoints: (1) image lints and builds, (2) container opens, deps sync, (3) preflight passes, (4) Lab 1 answers,
(5) Lab 2 shows a blocked call, (6) trajectory visible, (7) A2A round trip. `test-gate` must exit 0 before any
sub-task is marked done; `project-audit` runs at the end.

---

## 10. Troubleshooting Index and Deployment

Per-scenario detail lives in `scenarios/<name>/TROUBLESHOOTING.md`; cross-cutting items go to `Docs/troubleshooting.md`:

| Symptom | Likely cause | Where documented |
|---|---|---|
| Container cannot reach local LLM | `localhost` inside container; server bound to 127.0.0.1 | local |
| Agent ignores tools / loops | Model weak at tool calling | local, hosted |
| 401 / 429 from provider | Bad key, quota, rate limit | hosted |
| Auth fails despite valid key | Wrong project/space or region URL, entitlement | watsonx |
| `.env` not found at container start | `--env-file` before file exists | cross-cutting |
| Podman devcontainer fails | Extension still calling `docker` | cross-cutting |
| Port in use | 7860/8001/8002 taken; never 5000 | cross-cutting |
| A2A consumer cannot find provider | Wrong start order (registry -> provider -> consumer) | Lab 5 |
| `/run` answers 401 | `GATEWAY_TOKEN` unset | Lab 5 |
| Slow tools time out | Sandbox timeout 30 s default; `DYNACONF_ADVANCED_FEATURES__SANDBOX_EXECUTION_TIMEOUT` | cross-cutting |

Deployment: local workflow `use-profile.sh` -> `start.sh` (detached, prints URL) -> labs -> `stop.sh`; `cleanup.sh`
and `cleanup-images.sh` for teardown. Production-like: reuse the Containerfile as multi-stage non-root runtime;
point to CUGA's UBI image and Helm chart (`deployment/README.md` in cuga-agent) instead of re-implementing. Scaling:
split registry/provider/consumer into compose services; events storage on PostgreSQL (SQLite is laptop-only per
upstream). Knowledge transfer: README, Quickstart per scenario, Architecture with Mermaid, instructor notes.
License: documented in README (this repo's license to be chosen; CUGA is Apache-2.0).

---

## 11. Implementation Sub-Tasks

Run one at a time; update `Status` and add hand-off notes after each; user reviews before the next.

### ST-1 Discovery spike - Size S
- **Intent:** replace assumptions with verified facts.
- **Outcomes:** recorded in `Docs/Architecture.md` (ADR table): CUGA PyPI package name and pinned version, A2A example tag, base image tag, rootless Podman result, host-LLM reachability recipe per engine, llama.cpp flags for tool calling and bind address, install size.
- **Todo:** read cuga-agent `pyproject.toml`, `docs/readme/configuration-guide.md`, `docs/examples/a2a_two_cuga/*.sh`; try `uv sync` in a throwaway container; check `lsof -i :8080 -i :9931`.
- **Context:** `.bob/rules/local-llm.md`, `macos.md`; upstream README and `.env.example`.
- **Status:** [x] done (2026-12-09). Findings and evidence: `Docs/Architecture.md` ADR table (20 rows).
- **Hand-off notes:**
  - `cuga==0.4.6`, Python 3.12; default install is 6.6 GB (CUDA torch). Use direct `torch`/`torchvision` deps plus the CPU index to get 2.0 GB.
  - `cuga doctor` is a GPU check, not a preflight; `harness_core.preflight` stays our own.
  - Podman macOS: `host.containers.internal` and `host.docker.internal` both work; llama.cpp port is **9931** (8080 unused).
  - llama.cpp `/v1/models` can be 200 while chat returns 500 (model file missing); preflight must do a real 1-token chat call.
  - Tool calling verified with Ollama `granite4.2`; llama.cpp tool flags, Linux Docker reachability and non-root run are **UNVERIFIED** (carried to ST-3 / ST-5).
  - The A2A scripts need a git checkout of tag `v0.4.6` and `uv run --no-sync`.
  - Scratch artifacts reduced to `_scratch/st1/app3/` (pyproject + uv.lock, git-ignored `_` folder); delete when ST-2 copies the recipe.

### ST-2 Repo scaffold and hygiene - Size S
- **Intent:** comply with project rules from the first commit.
- **Outcomes:** directory tree of section 4 (empty modules/placeholders), `.gitignore` (adds `.env`, `.active-profile`, `.env.bak`, `_sources/`), `.env.example`, `pyproject.toml` with uv, `input/` `output/` `.gitkeep`, README/Docs skeletons.
- **Todo:** run skills `git-hygiene`, `project-docs`, `project-lifecycle-scripts`, `io-folders`, `python-env`, `secure-config`.
- **Status:** [x] done (2026-12-09). Gates: `test-gate` exit 0 (10 tests), `scan_secrets.sh` clean, `git-hygiene --check` OK, `project-audit` PASSED.
- **Hand-off notes:**
  - Tree from section 4 exists with `.gitkeep`/`__init__.py` placeholders; `src/harness_core/` is empty except `__init__.py` (ST-4). `.devcontainer/` is empty (ST-3). `tests/contract/` and `tests/live/` are empty.
  - `pyproject.toml`: `cuga==0.4.6`, direct `torch`/`torchvision` on the explicit `pytorch-cpu` index (the ST-1 recipe), `package = false`, dev group (pytest, ruff), pytest `pythonpath = ["src", "."]`, `live` marker excluded by default. `uv.lock` resolves 300 packages; `uv sync` gives a 1.8 GB `.venv`.
  - `.env.example` holds all variables for the three profiles (scenario B/C blocks commented). Lifecycle vars point at `uv run cuga start demo`, port 7860. ST-5 `use-profile.sh` must keep these keys when merging.
  - `.gitignore` = git-hygiene policy plus `.active-profile`. The project is **not a git repo yet**; `git init` is the user's decision.
  - README and `Docs/Quickstart.md` were rewritten for this project (generic templates replaced); License is a provisional Apache-2.0 (open item stays open).
  - `tests/unit/test_scaffold.py` is the only test so far; it guards layout, `.env.example` keys, git policy, script exec bits and the pyproject recipe.
  - `scan_secrets.sh --strict` still flags two `http://$APP_HOST:$APP_PORT` lines in the skill-generated `scripts/start.sh`; they are variable-built, not hard-coded, and the non-strict scan (the required one) is clean.
  - `_scratch/` was deleted (recipe lives in `pyproject.toml`, findings in `Docs/Architecture.md`).

### ST-3 Dev container - Size M
- **Outcomes:** lint-clean `Containerfile`; `devcontainer.json`; `post-create.sh`; container builds and opens under Podman and Docker; ports forward; venv volume works.
- **Context:** section 7; `.bob/skills/container-images/`.
- **Status:** [x] done (2026-12-09). Gates: `test-gate` exit 0 (27 tests), Containerfile lint OK with no warnings, `scan_secrets.sh` clean, `project-audit` PASSED, `ruff check` clean, `devcontainer up` succeeded with Podman.
- **Hand-off notes:**
  - Files: `.devcontainer/Containerfile` (289 MB, digest-pinned base, apt pins, non-root `harness` uid 1000, HEALTHCHECK), `devcontainer.json`, `post-create.sh` (`uv sync --frozen --group dev`, idempotent). Tests: `tests/unit/test_devcontainer.py`.
  - **Changed vs plan:** uv is installed from the PyPI wheel in a build stage, not copied from `ghcr.io/astral-sh/uv` (musl binary failed DNS on this Podman VM; ADR 22). Deps are not baked into the image; they live in the `agent-harness-venv` named volume (2.1 GB, first sync 30 s, re-run 0 s).
  - **Corrected ST-1 finding:** the base digest recorded in ADR 12 was the per-arch image ID; the pullable index digest is in the Containerfile (ADR 12, 21).
  - `.env` must be plain `KEY=value`: `--env-file` does not expand `${VAR}` or strip quotes, so `OPENAI_BASE_URL` repeats the URL (ADR 23). ST-5 `use-profile.sh` must write unquoted values and must not rely on interpolation.
  - `initializeCommand` creates `.env` from `.env.example` when missing; verified through `devcontainer up`.
  - Verified from inside the container: non-root, tests pass, `torch 2.15.0+cpu`, `host.containers.internal:9931` and `host.docker.internal:11434` return HTTP 200.
  - **Not verified:** opening in the VS Code extension (not installed here), Linux Docker (`host-gateway`), true rootless Podman (the VM is rootful), forwarded ports actually serving traffic (nothing listens yet; first test in ST-7), amd64 build.
  - For ST-9 `Docs/troubleshooting.md`: slow or failing `uv sync` on Podman VMs (AAAA timeout, use `--dns-opt=no-aaaa` or `--dns=<resolver>`); `podman volume rm agent-harness-venv` if `.venv` is not writable.
  - `ruff format --check` would reformat 2 files (not enforced; only `ruff check` is part of the gate).

### ST-4 Harness core - Size M
- **Outcomes:** `config`, `backend` (Protocol + registry), `preflight`, `llm_client`, `fake_llm`, `io_utils`, `cuga_factory`, with full offline unit tests and the import-direction test.
- **Status:** [x] done (2026-12-09)
- **Hand-off notes:**
  - Modules in `src/harness_core/`: `config.py` (`Settings`, `load_settings`, `load_profile`, `infer_profile`, `is_private_host`, `read_env_file`), `backend.py` (`BackendProvider` Protocol, `register_provider`, `load_provider`, `ProviderNotFound`), `io_utils.py` (`iter_input_files`, `read_input_texts`, `write_output`, `timestamped_name`), `llm_client.py` (`ChatClient.chat/list_models/ping`, stdlib only), `fake_llm.py` (`FakeLLM`, `text()`, `tool_call()`, `failure()`), `preflight.py` (`run_preflight`, `check_tcp`, `check_variables`), `cuga_factory.py` (`build_agent`, `build_supervisor`, `cuga_environment`).
  - **ST-5 must provide** `scenarios/<name>/provider.py` with `class Provider` having `env_defaults()`, `check(settings)`, `describe()`. `check()` returns a list of problem strings (empty = OK). The local provider must do a real chat call via `ChatClient.from_settings(settings).ping()` (ADR 17). Until it exists, `load_provider` raises `ProviderNotFound`, and `run_preflight` reports it as a problem.
  - Inference only logs a warning; `Settings.inferred` is True then. `Settings.env` holds the merged environment; `api_key` is hidden from `repr`.
  - `build_agent(settings, tools=..., execution_mode="codeact"|"function_calling", sdk=<stub>)`: CUGA is imported lazily; the env is exported to `os.environ` before construction. Labs should use `FakeLLM` for offline tests: `function_calling` needs at least one tool (ADR 28).
  - Real CUGA verified offline against `FakeLLM`: `function_calling` + `add` tool gives 2 model requests and `tool_calls=[add -> 5]`; `codeact` returns plain text. Takes about 8 s per agent construction.
  - Tests: 86 pass (`tests/unit/test_{config,backend,io_utils,llm_client,fake_llm,preflight,cuga_factory,cuga_factory_stub}.py`, `tests/contract/test_import_direction.py`). Test file names must match module names (`test-gate` is name-based). `pyproject.toml` now uses `--import-mode=importlib`.
  - Gates: `test-gate` exit 0, `ruff check` clean, secrets scan clean, `project-audit` passed, gitignore check OK.
  - **Not verified:** `ChatClient` against a real llama.cpp/Ollama/hosted endpoint (ST-5 smoke and ST-8 live matrix); `RunReceipt` env switch with the real agent (ST-6 Lab 3).

### ST-5 Scenario folders and profile switching - Size M
- **Outcomes:** `scenarios/local|hosted|watsonx` per contract (scenario.toml, template, provider, README, TROUBLESHOOTING, tests); `scripts/use-profile.sh` and `scripts/smoke_llm.sh`; contract + shell tests green.
- **Context:** sections 5 and 6.
- **Status:** [x] done (2026-12-09)
- **Hand-off notes:**
  - Scenarios: `scenarios/{local,hosted,watsonx}/` each with `scenario.toml`, `.env.template`, `provider.py`, `README.md`, `TROUBLESHOOTING.md`, `tests/test_provider.py`; plus `scenarios/shared.env.template` and `scenarios/README.md` (comparison, contract, how to add one).
  - New core modules: `profile_env.py` (scenario loading, `.env` merge, CLI `use`/`list`), `smoke.py` (CLI behind `smoke_llm.sh`). `config.py` gained `env_value`/`ENV_ALIASES`, `in_container`, `is_placeholder`, `load_settings(prefer_file=)`; `Settings.agent_setting_config` is now empty when unset so the provider default applies (`cuga_factory`). `preflight.required_variables` now reads `required_env` from `scenario.toml`; provider results starting `warning:` become notes, not failures.
  - Scripts: `scripts/use-profile.sh <profile> [--no-smoke] | --list`, `scripts/smoke_llm.sh` (both executable). `post-create.sh` calls `use-profile.sh --no-smoke` on first creation only.
  - **Live-verified:** smoke test on the host against Ollama (`granite4.2:latest`, `llama3.2:latest`) and **inside the dev container image** via `host.containers.internal:11434` (exit 0, 'ready'); wrong model name; llama.cpp `failed to load` 500; `localhost` inside a container gives the host-alias hint.
  - **Not verified:** hosted (no key) and watsonx (no account); only offline tests. VS Code reopen flow with `post-create.sh`. llama.cpp tool-calling flags.
  - `.env` currently holds the `local` profile with the placeholder model name (`changeme-model-name`), URL on port 9931. Set `MODEL_NAME` before running labs; for Ollama use port 11434 and `granite4.2:latest`.
  - Decisions in `Docs/Architecture.md` ADR 31-37. ADR 34 supersedes the `settings.ollama.toml` idea in ADR 18: it hard-codes localhost.
  - Tests: 156 pass. `test-gate` exit 0, `ruff check` clean, secrets scan clean (two reviewed `nosecret` test fixtures), `project-audit` passed, gitignore check OK.
  - **For ST-6:** labs call plain `load_settings()` (the container already loaded `.env`; run on the host with `load_settings(env_file=".env")`). `prefer_file=True` is only for CLIs such as `smoke.py`. Tests use `FakeLLM` with `build_agent(..., sdk=stub)` or the real SDK (about 8 s, ADR 28).

### ST-6 Labs 0-3 - Size M
- **Outcomes:** Hello Harness, Hello Agent, Guardrails, Observability, each with README, code, offline test.
- **Status:** [x] done (2026-12-09)
- **Hand-off notes:**
  - Labs: `labs/00-hello-harness` (plain loop, no CUGA), `01-hello-agent`, `02-policies` (intent guard + human approval, `--approve`/`--deny`), `03-observability` (receipt + trajectory text report saved to `output/`). Each has `README.md`, `lab.py`, `test_lab.py` (real SDK + `FakeLLM`, plus one `@pytest.mark.live`). `labs/README.md` has the map and checkpoint index.
  - New core: `demo_tools.py`, `lab_support.py` (`lab_settings`, `run`, `feature_flags`, `ISOLATED_POLICIES`, approval helpers, trajectory helpers); `scripts/run-lab.sh <n|name> [args]` (executable, tested).
  - **Live-verified on Ollama `granite4.2:latest`:** all four labs run end to end; the 4 live tests passed twice in a row. Hosted and watsonx still not verified live.
  - Findings (ADR 38-45): flag/import-order trap, approval protocol, policies persist across runs (`.cuga/`), tracker call order, `cuga viz` unavailable, one event loop per process, tool-call key is `arguments`.
  - Tests: 193 offline pass (plus the new script tests). Gates run at the end of ST-6; see the summary given to the user.
  - **For ST-7:** reuse `lab_support.run`, `ISOLATED_POLICIES` (supervisor agents also persist policies) and `demo_tools`; labs 4-6 need `fetch-cuga-sources.sh`, `GATEWAY_TOKEN` and ports 8001/8002/7860.

### ST-7 Labs 4-6 - Size M
- **Outcomes:** Supervisor, A2A (three-process launch, health checks, generated `GATEWAY_TOKEN`), knowledge lab reading `input/` recursively.
- **Status:** [x] done (2026-12-09)
- **Hand-off notes:**
  - Labs: `04-supervisor` (supervisor + two specialists; proof is `demo_tools.UPDATES`), `05-a2a` (client for three processes), `06-stretch-knowledge` (documents from `input/` recursively, bundled `sample/` fallback, citations, answer saved to `output/`). Each has `README.md`, `lab.py`, `test_lab.py`.
  - New: `scripts/a2a.sh start|stop|status` (separate from `start.sh`, own sessions, health checks, refuses without `GATEWAY_TOKEN`), `src/harness_core/a2a_demo.py`, lab YAML files in `labs/05-a2a/`.
  - **Live-verified on Ollama `granite4.2:latest`:** Lab 4 (~80 s), Lab 5 (direct A2A and via the consumer, ~68 s, clean stop), Lab 6 (~50 s). Hosted and watsonx not verified live.
  - Findings: ADR 46-57 (supervisor protocol, registry config missing from the wheel, `CUGA_DBS_DIR`, A2A wiring, `X-Gateway-Token`, setsid launcher, knowledge settings, embedding download, citation ids).
  - **Deviation:** `fetch-cuga-sources.sh` was not created: the upstream examples are not used (ADR 53). Add it only if you want the upstream source for reference.
  - **Correction after re-verification:** the first Lab 6 live pass was vacuous (weak assertions) and the lab needed `execution_mode="function_calling"` (ADR 57). Fixed; the live test now asserts a numbered source. Re-verified: 2 runs cited both sources.
  - **Lab 6 needs internet once** (embedding model, ADR 55). Pointers to the events service and Evolve memory are in its README, not exercised.
  - Not covered by tests: a real `a2a.sh start/stop` cycle (only usage, status-when-down and the no-token refusal); it was exercised by hand and by the live Lab 5 test.
  - `.cuga/` is now git-ignored (CUGA writes policy and knowledge state there when run from the project root; the labs avoid it). No `.cuga/` files are tracked.
  - **For ST-8:** scenario labs reuse the same helpers; keep the live matrix to small prompts (Lab 4 and 5 are the slow ones).

### ST-8 Scenario labs and live matrix - Size M
- **Outcomes:** A1/B1/C1 labs; live test subset per profile; results saved to `output/` timestamped; troubleshooting docs updated with real findings.
- **Status:** [x] done (2026-12-09)
- **Hand-off notes:**
  - Labs in `labs/scenario-labs/`: `A1-airgap-drill` (local), `B1-cost-lens` (hosted), `C1-governed-agent` (watsonx); each has `README.md`, `lab.py`, `test_lab.py` and refuses another profile unless `--any-profile` (`lab_support.require_profile`). `scripts/run-lab.sh A1|B1|C1` resolves them.
  - New: `src/harness_core/airgap.py` (+ `tests/unit/test_airgap.py`), `scripts/live-matrix.sh` (+ tests in `test_scripts.py`), `MODEL_NAME_B` (hosted) and `APPROVER_NAME` (watsonx) as commented placeholders in `.env.example` and the scenario templates.
  - **Verified for real (Ollama `granite4.2:latest`, profile `local`):** `scripts/live-matrix.sh --all` 7 of 7 passed (183 s, log in `output/`); A1 report with an empty blocked list; the empty-cache behavior in ADR 60 was measured, not assumed.
  - **Verified only as dry runs (`--any-profile`, local Ollama):** B1 (granite4.2 vs llama3.2, both used the tool) and C1 (approve and deny: the trail matched `UPDATES`). **No hosted API and no watsonx were called; Langfuse was never connected.** Their live tests exist but have not been run on their own profile.
  - Findings: ADR 58-63. Troubleshooting tables of the three scenarios gained rows for these labs.
  - **For ST-9:** `Docs/troubleshooting.md` and `Docs/instructor-notes.md` still to write; the `.gitignore`-matched template files must be edited from the shell.

### ST-9 Documentation, audit, delivery - Size S
- **Outcomes:** README (architecture + workflow diagrams, License), `Docs/Quickstart.md` (per scenario), `Docs/Architecture.md` (Mermaid flow + ADRs), `Docs/instructor-notes.md`, `Docs/troubleshooting.md`; `test-gate` exit 0; `project-audit` clean; executable bits on scripts.
- **Status:** [x] done (2026-12-09)
- **Hand-off notes:**
  - New: `Docs/troubleshooting.md` (cross-cutting table, every row tied to an ADR or a run), `Docs/instructor-notes.md` (sessions, checkpoint answers, an "Evidence" table of what was and was not run).
  - Updated: `README.md` (status line was stale, quick start, `Docs/` row), `Docs/Quickstart.md` (per-scenario first-ten-minutes table), `Docs/Architecture.md` (flow includes A1/B1/C1), `scenarios/README.md`.
  - **Not done, by design:** no git commit, no license decision (Apache-2.0 stays provisional), no live run of `hosted` or `watsonx`, no run inside the dev container.
  - Open items for the user are listed in section 12.

---

## 12. Decisions Taken, Assumptions, Open Items

Decisions taken (user did not answer the earlier question, so these are my defaults; change before implementing if wrong):
1. Default profile is **local**; hosted is the fast fallback; watsonx optional.
2. CUGA installed from a **pinned PyPI release**; upstream example scripts fetched read-only into `_sources/` at a pinned tag.
3. One shared dev container for all scenarios; scenario differences are data plus a small provider.
4. `cuga-harness-kit`/Bob skills are an optional add-on, not baseline.

Assumptions to verify in ST-1 (not yet evidenced): PyPI package name and Python-version support of `cuga`; behavior under
rootless Podman; sandbox privilege needs; llama.cpp tool-calling flags; whether `cuga doctor` exists (mentioned only in
`cuga-harness-kit` skill list).

Open items: repo license choice (Apache-2.0 provisional); which local model to recommend (granite4.2 verified); llama.cpp tool-calling flags and the stale model path in the user's `models.ini`.
Still unverified (state this when teaching): `hosted` and `watsonx` against real services; Langfuse delivery; labs inside the dev container and the VS Code reopen flow; a host mount for `~/.cache/cuga`; an offline test for `scripts/a2a.sh start/stop`.
Resolved: llama.cpp port is 9931 (ADR 16).

---

## 13. Sources
- https://github.com/cuga-project/cuga-agent (README, `.env.example`, `docs/examples/a2a_two_cuga/README.md`)
- https://github.com/cuga-project/cuga-harness-kit (README)
- https://github.com/cuga-project (organization repositories)
- Project rules in `.bob/rules/*` and skills in `.bob/skills/*`
