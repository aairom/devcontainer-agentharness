# Agent Harness Lab

A teaching lab that explains what an **agent harness** is (the code around a model: tool loop, policies, budgets,
observability, multi-agent coordination) by running a real harness, [CUGA](https://github.com/cuga-project/cuga-agent),
inside a **dev container**. The same labs (0-6) run against three interchangeable LLM backends:

| Scenario | Folder | Backend |
|---|---|---|
| A. Local-first | `scenarios/local/` | llama.cpp (or Ollama) on the host, OpenAI-compatible API |
| B. Hosted-first | `scenarios/hosted/` | Any OpenAI-compatible hosted API |
| C. Enterprise | `scenarios/watsonx/` | IBM watsonx.ai |

> **Status:** scaffold only (plan sub-task ST-2 done). Core, scenarios, labs and the dev container are built in
> ST-3 to ST-9. See the [master plan](Docs/agent-harness-devcontainer-plan.md) for the sub-task list and status.

## Architecture

```mermaid
flowchart LR
    L[labs 00-06<br/>educational content] --> C[src/harness_core<br/>shared harness code]
    S[scenarios<br/>local / hosted / watsonx] --> C
    C -->|AGENT_SETTING_CONFIG + env| G[CUGA 0.4.6]
    G --> M{LLM backend}
    M --> A[llama.cpp / Ollama on host]
    M --> B[OpenAI-compatible API]
    M --> W[watsonx.ai]
    D[Dev container<br/>Python 3.12 + uv] -.runs.-> C
    I[input/] --> L
    L --> O[output/ timestamped]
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
    U->>H: run lab (00-06)
    H->>H: preflight (env, reachability)
    H->>G: build agent from active profile
    G->>M: chat + tool calls
    M-->>G: answer / tool call
    G-->>U: answer, trajectory, run receipt
```

## Quick start

See [Docs/Quickstart.md](Docs/Quickstart.md). Short version:

```bash
cp .env.example .env     # then edit values; .env is git-ignored
uv sync                  # CPU-only torch, about 2 GB
scripts/start.sh         # prints the URL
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
| `Docs/` | Quickstart, Architecture, master plan |

## License

Apache-2.0. This is a provisional choice that matches CUGA's own license; confirm before publishing (open item in the
[master plan](Docs/agent-harness-devcontainer-plan.md#12-decisions-taken-assumptions-open-items)).
