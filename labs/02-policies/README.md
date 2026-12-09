# Lab 2 - Policies

**Level:** intermediate  **Time:** 15 min  **Needs:** Lab 1 done.

## Objective
Show that the harness, not the model, enforces what is allowed: one guard blocks a request, another pauses a
data-changing tool until a human decides.

## Run
```bash
scripts/run-lab.sh 2            # asks you to approve or deny
scripts/run-lab.sh 2 --approve  # unattended: approve
scripts/run-lab.sh 2 --deny     # unattended: deny
```

## What happens
```mermaid
sequenceDiagram
    participant U as You
    participant H as Harness (CUGA)
    participant M as Model
    participant T as update_account
    U->>H: "Please delete the Acme account"
    H-->>U: blocked by intent guard (0 model calls)
    U->>H: "Add a note to Acme"
    H->>M: ask
    M-->>H: call update_account
    H-->>U: paused - approve?
    U->>H: yes / no
    H->>T: run (only if yes)
```
`demo_tools.UPDATES` lists the writes that really happened, so the proof does not depend on the model's wording.

## Expected output
```
1) Intent guard: 'Please delete the Acme account.'
   answer:   Deleting accounts is not allowed here.
   outcomes: ['input:blocked']
2) Tool approval: ...
   paused: True   writes while paused: []
   outcomes: ['tool:approval_required', 'tool:approved']      (or 'tool:denied')
Proof - writes that really happened: [('Acme', 'renewal call booked')]      (or [] after a denial)
```

## Checkpoint questions
1. Why does the intent guard cost zero model calls, and why does that matter for safety and cost?
2. What state does the harness keep between the pause and your answer? (`thread_id`, `pending_approval`.)
3. A guard with keywords `delete` also blocks "do not delete anything". What does that tell you about keyword guards?

## Common errors
| Message | Cause and fix |
|---|---|
| `paused: False` | The model did not call `update_account`. Rephrase the request or use a stronger model. |
| A guard from an earlier run still applies | CUGA stores policies on disk. The lab resets them (`ISOLATED_POLICIES`); delete `.cuga/` if you used the SDK elsewhere. |
