# Scenario labs

One extra lab per backend. Each runs only under its own profile and says so; under another profile it exits with the
command to switch, or you add `--any-profile` for a dry run (the result then does not show what the lab is about).

| Code | Folder | Profile | Question it answers |
|---|---|---|---|
| A1 | `A1-airgap-drill` | `local` | Does the harness really work with the outside world switched off? |
| B1 | `B1-cost-lens` | `hosted` | What does the same task cost, in tokens and time, under two models? |
| C1 | `C1-governed-agent` | `watsonx` | Can you reconstruct afterwards who asked, what was paused, who approved and what ran? |

```bash
scripts/use-profile.sh local && scripts/run-lab.sh A1
scripts/run-lab.sh B1 --model-b <second-model> [--price-in 1 --price-out 4]
scripts/run-lab.sh C1 --approve        # or --deny; omit to be asked
```
`scripts/run-lab.sh` accepts the code (`A1`) or the folder name. Results go to `output/` with a timestamp.

## What was verified where
| Lab | Offline test | Real model run |
|---|---|---|
| A1 | yes | yes, profile `local` on Ollama `granite4.2:latest` |
| B1 | yes | only as a dry run (`--any-profile`) comparing two local Ollama models; **no hosted API was called** |
| C1 | yes | only as a dry run (`--any-profile`) on Ollama; **watsonx was not called and Langfuse was not connected** |

The offline tests use the real CUGA SDK with a scripted fake model. They prove the lab logic, not any provider.
