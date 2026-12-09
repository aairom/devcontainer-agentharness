# Lab A1 - Air-gap drill (profile: local)

**Level:** intermediate  **Time:** 10 min  **Needs:** profile `local`, Labs 1 and 3 done.

This lab belongs to the `local` profile. Under another profile it exits and tells you how to switch; add
`--any-profile` for a dry run.

## Objective
Show, with evidence, that a local agent needs nothing from outside your network, and list what must be preloaded
before you disconnect.

## Run
```bash
scripts/use-profile.sh local
scripts/run-lab.sh A1
```
The report is saved to `output/<timestamp>_labA1_airgap_report.txt`.

## What happens
```mermaid
flowchart LR
    G[air_gap guard<br/>blocks non-local sockets] --> A[Lab 1 task + run receipt]
    A -->|model call| M[(model on host or LAN)]
    A --> R[report]
    G -->|blocked list| R
    C[(embedding cache)] -->|preload checklist| R
```
- `harness_core.airgap.air_gap()` patches Python's socket layer. Loopback, private (RFC1918) and link-local addresses,
  `localhost` and `*.internal` names (such as `host.containers.internal`) are allowed. Anything else is refused and
  its host name is recorded.
- The lab runs the Lab 1 task with the Lab 3 receipt inside the guard and prints the receipt, the blocked list and a
  preload checklist.

## Expected output
```text
Blocked connection attempts: none => this run needed nothing from outside the local network.
Preload checklist (needed before the cable is pulled):
  [x] Policy-matching embedding model (BAAI/bge-small-en-v1.5, small): loaded by every agent
  [x] Lab 6 embedding model (intfloat/multilingual-e5-small, about 190 MB)
```

## What we found (real runs, Ollama `granite4.2:latest`)
| Situation | Blocked list |
|---|---|
| Models cached (normal case) | empty; Lab 1 task answered, 2 model calls, 1 tool call |
| Empty embedding cache (`FASTEMBED_CACHE_PATH` pointed at an empty folder) | `huggingface.co`; the agent still answered |
| Lab 6 ingest with an empty cache | `huggingface.co` and `openaipublic.blob.core.windows.net` (a tokenizer file); the ingest **failed** |
| Lab 6 ingest with the models cached | empty, even with `HF_HUB_OFFLINE=1` |

So an agent run reaches the internet only to fetch a model it does not have yet; the knowledge lab additionally
needs one tokenizer file. Preload once while online, then the drill is clean.

## Limits - read these
- The guard sees only this Python process. A real air gap is the network cable: turn Wi-Fi off and run the lab again.
- Tools that you write are inside the guard too, so a tool that calls a public API shows up as blocked. That is the point.
- The checklist lists only what we saw being downloaded in this project. Your own tools may need more.
- The guard does not simulate a slow or flaky link, only a missing one.

## Checkpoint
Which items on the preload checklist would you have missed if you had only tested a Lab 1 run on a machine that had
been online before?
