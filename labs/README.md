# Labs

Each lab folder holds `README.md` (steps, expected output, checkpoint questions), `lab.py` and an offline `test_lab.py`.
Labs import only `harness_core` and never mention a scenario: they behave the same on `local`, `hosted` and `watsonx`.

| Lab | Folder | Level | Idea | Status |
|---|---|---|---|---|
| 0 | `00-hello-harness` | beginner | The harness is a loop: model, tool, result, answer | ready |
| 1 | `01-hello-agent` | beginner | The same task with CUGA owning the loop | ready |
| 2 | `02-policies` | intermediate | Intent guard and human tool approval | ready |
| 3 | `03-observability` | intermediate | Run receipt and trajectory | ready |
| 4 | `04-supervisor` | advanced | Supervisor with specialist agents | ready |
| 5 | `05-a2a` | advanced | Agents talking over A2A (needs `scripts/a2a.sh`) | ready |
| 6 | `06-stretch-knowledge` | stretch | Knowledge from `input/`, with citations | ready |
| A1 | `scenario-labs/A1-airgap-drill` | local | Prove the harness works with the network off | ready |
| B1 | `scenario-labs/B1-cost-lens` | hosted | Same task under two models: tokens and time | ready (dry-run only) |
| C1 | `scenario-labs/C1-governed-agent` | watsonx | Policies plus an audit trail | ready (dry-run only) |

## Run
```bash
scripts/smoke_llm.sh        # must exit 0 first
scripts/run-lab.sh 0        # or 1, 2, 3, 4, 6
scripts/run-lab.sh A1       # scenario lab for your profile: A1 local, B1 hosted, C1 watsonx
scripts/a2a.sh start && scripts/run-lab.sh 5 && scripts/a2a.sh stop   # Lab 5 needs three processes
```
Offline tests (no model needed): `uv run pytest labs`. Against your backend: `scripts/live-matrix.sh` (core labs plus your
scenario lab; `--all` adds Labs 4 and 6) or `uv run pytest -m live labs`. See [`scenario-labs/README.md`](scenario-labs/README.md).

## Checkpoint index
| Lab | Question to be able to answer |
|---|---|
| 0 | Which part of the loop is the harness and which is the model? |
| 1 | What does CUGA own that you wrote by hand in Lab 0? |
| 2 | Why is a guard in the harness safer than an instruction to the model? |
| 3 | What can you learn from a trajectory that the final answer hides? |
| 4 | What proves a specialist did the work, other than the supervisor's answer? |
| 5 | What does one harness need to know about another to call it over A2A? |
| 6 | How does a citation help you catch a wrong answer? |

## Optional: coding-agent skills
`cuga-harness-kit init --targets bob` can add CUGA skills for Bob. It is optional and not needed for any lab.
