# Agent Harness Lab

A teaching lab that explains what an **agent harness** is (the code around a model: tool loop, policies, budgets,
observability, multi-agent coordination) by running a real harness, [CUGA](https://github.com/cuga-project/cuga-agent),
inside a **dev container**. The same labs (0-6) run against three interchangeable LLM backends:

| Scenario | Folder | Backend |
|---|---|---|
| A. Local-first | `scenarios/local/` | llama.cpp (or Ollama) on the host, OpenAI-compatible API |
| B. Hosted-first | `scenarios/hosted/` | Any OpenAI-compatible hosted API |
| C. Enterprise | `scenarios/watsonx/` | IBM watsonx.ai |

> **Status:** all plan sub-tasks are built (ST-1 to ST-9). **What has been run for real:** every lab against Ollama
> (`local` profile). **Not run for real:** the `hosted` and `watsonx` backends, and Langfuse tracing; they have offline
> tests only. See [Docs/instructor-notes.md](Docs/instructor-notes.md#evidence-what-has-actually-been-run) and the
> [master plan](Docs/agent-harness-devcontainer-plan.md).

## Architecture

```mermaid
flowchart LR
    L[labs 00-06 and A1/B1/C1<br/>educational content] --> C[src/harness_core<br/>shared harness code]
    S[scenarios<br/>local / hosted / watsonx] --> C
    C -->|AGENT_SETTING_CONFIG + env| G[CUGA 0.4.6]
    G --> M{LLM backend}
    M --> A[llama.cpp / Ollama on host]
    M --> B[OpenAI-compatible API]
    M --> W[watsonx.ai]
    D[Dev container<br/>Python 3.12 + uv] -.runs.-> C
    I[input/] --> L
    L --> O[output/ timestamped]
    U[Web UI :7860<br/>LLM selector] -->|/harness/backend| X[BackendSwitcher<br/>harness_core]
    X -->|switch + rollback| G
```

Import direction: `labs` and `scenarios` import only `harness_core`; `harness_core` loads a scenario provider by name.
Details and the evidence-backed decisions are in [Docs/Architecture.md](Docs/Architecture.md).

## Workflow

```mermaid
sequenceDiagram
    participant U as Learner
    participant P as scripts/use-profile.sh
    participant H as harness_core
    participant G as CUGA
    participant M as LLM backend
    U->>P: use-profile.sh local|hosted|watsonx
    P-->>U: .env written, smoke test
    U->>H: run lab (scripts/run-lab.sh)
    H->>H: preflight (env, reachability)
    H->>G: build agent from active profile
    G->>M: chat + tool calls
    M-->>G: answer / tool call
    G-->>U: answer, trajectory, run receipt
```

## Quick start

See [Docs/Quickstart.md](Docs/Quickstart.md). Short version:

```bash
cp .env.example .env                 # then edit values; .env is git-ignored
uv sync --group dev                  # CPU-only torch, about 2 GB
scripts/use-profile.sh local         # or hosted, watsonx
scripts/smoke_llm.sh                 # must exit 0
scripts/run-lab.sh 1                 # first agent lab
```

## Project layout

| Path | Purpose |
|---|---|
| `src/harness_core/` | Shared harness code (config, backend registry, preflight, LLM client, smoke test, fakes, lab helpers, demo tools) |
| `scenarios/` | One folder per backend, same contract in each |
| `labs/` | Labs 0-6 plus scenario labs A1/B1/C1; Labs 0-6 are backend agnostic. Index: [`labs/README.md`](labs/README.md) |
| `scripts/` | `use-profile.sh`, `smoke_llm.sh`, `run-lab.sh`, `live-matrix.sh`, `a2a.sh`, `start.sh`, `stop.sh`, `cleanup.sh`, `cleanup-images.sh` |
| `tests/` | `unit/`, `contract/`, `live/` (opt-in) |
| `input/`, `output/` | Inputs are read recursively; results are written with `YYYYmmdd_HHMMSS_` names |
| `Docs/` | [Quickstart](Docs/Quickstart.md), [Architecture](Docs/Architecture.md) (flow and decisions), [LLM backend selector](Docs/llm-backends.md), [troubleshooting](Docs/troubleshooting.md), [instructor notes](Docs/instructor-notes.md), master plan |

## Web UI: switch between llama.cpp and Ollama

`scripts/start.sh` serves the CUGA demo with an **LLM** panel (bottom right) that switches the chat model between llama.cpp and Ollama
without a restart, keeps the choice across restarts, and falls back to the previous backend if a switch fails. Configuration and
limits (it does not affect PDF upload): [Docs/llm-backends.md](Docs/llm-backends.md).

## License

Apache-2.0. This is a provisional choice that matches CUGA's own license; confirm before publishing (open item in the
[master plan](Docs/agent-harness-devcontainer-plan.md#12-decisions-taken-assumptions-open-items)).
