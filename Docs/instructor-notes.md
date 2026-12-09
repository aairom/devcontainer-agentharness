# Instructor notes

How to teach this lab. The learner-facing steps are in each lab's README; this page is about running a session.

## What the course teaches
An **agent harness** is the code around a model: the tool loop, the rules about what may run, the record of what did
run, and the coordination between agents. Lab 0 shows the loop in about 40 lines with no framework. Every later lab
takes one piece away from the learner's hands and gives it to CUGA, then shows what that piece makes possible.

```mermaid
flowchart LR
    L0[Lab 0<br/>loop by hand] --> L1[Lab 1<br/>CUGA owns the loop]
    L1 --> L2[Lab 2<br/>policies]
    L1 --> L3[Lab 3<br/>observability]
    L2 --> L4[Lab 4<br/>supervisor]
    L4 --> L5[Lab 5<br/>A2A]
    L1 --> L6[Lab 6<br/>knowledge]
    L3 --> S[Scenario lab<br/>A1 / B1 / C1]
    L2 --> S
```

## Choosing a backend
| Room situation | Use | Why |
|---|---|---|
| No internet, or data must stay on the machine | `local` | Nothing leaves the host. Needs a tool-capable model and a machine that can run it |
| Fast start, mixed laptops | `hosted` | Smallest setup; prompts leave the machine |
| IBM enterprise audience | `watsonx` | Needs an IBM Cloud key and a project or space ID |

State plainly to the class what has and has not been checked (see "Evidence" below).

## Suggested sessions
| Session | Labs | Time | Aim |
|---|---|---|---|
| 1 | 0, 1 | 30 min | See the loop, then see who owns it |
| 2 | 2, 3 | 40 min | Rules and records |
| 3 | 4, 5 | 50 min | More than one agent. Lab 5 starts three processes: do it as a demo if the room is large |
| 4 | 6, then your profile's scenario lab | 40 min | Knowledge with citations; backend-specific lesson |

Times are the labs' stated times plus a margin; the first agent start takes about 10 s, and slow local models take
longer (the Lab 4 live run took about 80 s, Lab 5 about 68 s, Lab 6 about 50 s on Ollama `granite4.2`).

## Before the session
1. Run `scripts/smoke_llm.sh` on a learner-like machine; it must exit 0.
2. Run `scripts/live-matrix.sh` for your profile once (add `--all` for Labs 4 and 6). It writes the log to `output/`.
3. Lab 6 and the first agent run download embedding models once (`~/.cache/cuga/fastembed`). Do it on the class
   network or before the room goes offline; the cache is lost when the dev container is rebuilt.
4. For Lab 5, check that ports 7860, 8001 and 8002 are free. Never use 5000 on macOS.
5. Small local models vary run to run. Keep one that you have seen call tools correctly.

## Checkpoint answers (for you, not for the handout)
| Lab | Question | What a good answer contains |
|---|---|---|
| 0 | Which part of the loop is the harness and which is the model? | The model only proposes text or a tool call; the harness runs the tool, appends the result, repeats and decides when to stop |
| 1 | What does CUGA own that you wrote by hand in Lab 0? | Message list, tool schema, dispatch, stop condition; the learner still chooses tools, instructions and mode |
| 2 | Why is a guard in the harness safer than an instruction to the model? | It runs before the model or the tool, cannot be talked out of it, and `demo_tools.UPDATES` proves what ran |
| 3 | What can you learn from a trajectory that the final answer hides? | Which steps ran, how many model calls, what each tool returned, where time went |
| 4 | What proves a specialist did the work? | Its tool's real effect (`UPDATES`), not the supervisor's wording |
| 5 | What does one harness need to know about another over A2A? | The agent card URL, the protocol, and the token header (`X-Gateway-Token`) |
| 6 | How does a citation help catch a wrong answer? | The learner can open the cited file and section and compare. The report lists the chunks the harness retrieved before the model ran, so also ask whether the cited chunk is the one that supports the claim; nothing scores that automatically |
| A1 | Which preload items would you miss testing only on a machine that was online before? | The policy-matching model and Lab 6's embedding model are cached from earlier runs, so the failure only shows on a clean machine |
| B1 | Where do the tokens go? | Prompt and tool description are re-sent on every model call; fewer calls or a shorter prompt help without changing the model |
| C1 | Which line proves a denied write did not happen? | `data really changed: nothing`, taken from the tool's own log rather than the model's answer |

## Things that go wrong in class
- A model that prints `<tool_call>` text instead of calling the tool. Switch model; do not blame the learner's code.
- A lab "passes" but shows nothing useful. Read the raw output. An earlier version of Lab 6 exited 0 while no search
  had happened; its live test now asserts a numbered source.
- The learner's model skips the write step in Lab 4. Open the trajectory (Lab 3) and look for where it stopped.
- More cross-cutting items: [`troubleshooting.md`](troubleshooting.md).

## Evidence: what has actually been run
| Item | Status |
|---|---|
| Labs 0-6 live on Ollama `granite4.2:latest` (profile `local`) | Passed; `scripts/live-matrix.sh --all` 7 of 7 in 183 s; Lab 5 passed separately with `a2a.sh` |
| Labs 0-6 offline (scripted fake model) | Pass in the test suite |
| Hosted backend | Offline tests only. **Never run against a real API** |
| watsonx backend | Offline tests only. **Never run against watsonx** |
| A1 | Real run on `local` |
| B1, C1 | Dry runs on Ollama with `--any-profile`; their own profiles untested |
| Langfuse tracing | Never connected |
| llama.cpp path | Failure mode reproduced; a working tool-calling setup not verified (ADR 17, 19) |
| Dev container | Built and exercised with the Dev Containers CLI; labs were not run inside it, and the VS Code reopen flow was not exercised |

Do not tell a class that the hosted or watsonx labs are proven. Run `scripts/live-matrix.sh` on that profile first and
note the result.

## Extending the course
- A new lab: add `labs/<NN>-<name>/` with `README.md`, `lab.py`, `test_lab.py`; import only `harness_core`; add a row to
  `labs/README.md`. The contract tests enforce the import direction.
- A new backend: copy a folder under `scenarios/`, keep the same files (the contract test lists them), and add
  `scenario.toml` fields and a provider.
- Keep live tests honest: assert evidence (a source, a write list, a receipt count), never text that is always printed.
