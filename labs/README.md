# Labs

Each lab folder holds `README.md` (steps, expected output, checkpoint questions), `lab.py` and an offline `test_lab.py`.
Labs import only `harness_core` and never mention a scenario: they behave the same on `local`, `hosted` and `watsonx`.

| Lab | Folder | Level | Idea | Status |
|---|---|---|---|---|
| 0 | `00-hello-harness` | beginner | The harness is a loop: model, tool, result, answer | ready |
| 1 | `01-hello-agent` | beginner | The same task with CUGA owning the loop | ready |
| 2 | `02-policies` | intermediate | Intent guard and human tool approval | ready |
| 3 | `03-observability` | intermediate | Run receipt and trajectory | ready |
| 4 | `04-supervisor` | advanced | Supervisor with specialist agents | ST-7 |
| 5 | `05-a2a` | advanced | Agents talking over A2A | ST-7 |
| 6 | `06-stretch-knowledge` | stretch | Knowledge from `input/` | ST-7 |
| A1 / B1 / C1 | `scenario-labs` | per scenario | One extra lab per backend | ST-8 |

## Run
```bash
scripts/smoke_llm.sh        # must exit 0 first
scripts/run-lab.sh 0        # or 1, 2, 3
```
Offline tests (no model needed): `uv run pytest labs`. Against your backend: `uv run pytest -m live labs`.

## Checkpoint index
| Lab | Question to be able to answer |
|---|---|
| 0 | Which part of the loop is the harness and which is the model? |
| 1 | What does CUGA own that you wrote by hand in Lab 0? |
| 2 | Why is a guard in the harness safer than an instruction to the model? |
| 3 | What can you learn from a trajectory that the final answer hides? |

## Optional: coding-agent skills
`cuga-harness-kit init --targets bob` can add CUGA skills for Bob. It is optional and not needed for any lab.
