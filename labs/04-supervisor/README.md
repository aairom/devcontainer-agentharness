# Lab 4 - Supervisor

**Level:** advanced  **Time:** 20 min  **Needs:** Lab 1 and Lab 2 done.

## Objective
See one agent coordinate two specialists instead of doing everything itself, and prove from real side effects
(not from the model's wording) which specialist did what.

## Run
```bash
scripts/run-lab.sh 4
```
Building the supervisor and two specialists takes about 20 s, and a small local model needs one to two minutes more.

## What happens
```mermaid
sequenceDiagram
    participant U as You
    participant S as Supervisor (no tools)
    participant A as sales (get_account_revenue)
    participant O as ops (update_account)
    U->>S: "Look up Acme revenue, then add a note"
    S->>A: delegate_to_sales("Get the annual revenue of Acme")
    A-->>S: "1200000 USD per year"
    S->>O: delegate_to_ops("Add the note 'revenue reviewed' to Acme")
    O-->>S: "Note saved"
    S-->>U: one combined answer
```
- The supervisor has **no tools of its own**. It writes a short Python snippet that awaits
  `delegate_to_<name>(task)` and prints the results.
- Each specialist receives only its own task and sees only its own tool. The sales agent cannot write, the ops agent
  cannot read revenue.
- `CugaAgent` has no `name` or `description` argument. The supervisor shows each specialist as "Internal agent:
  `<name>`", so the routing advice lives in the supervisor's `special_instructions`.

## Expected output (wording varies)
```
Answer: Acme earns 1.2M USD per year and the note was saved.
Writes that really happened: [('Acme', 'revenue reviewed')]
```
The last line is the proof: `demo_tools.UPDATES` is filled by the tool itself.

## Checkpoint questions
1. Why is it safer that the sales specialist has no write tool, even if the supervisor asks for one?
2. Which line proves the note was written, and why does it not depend on what the model says?
3. The supervisor made two delegations. What would you change in `special_instructions` to force one at a time?

## Common errors
| Message | Cause and fix |
|---|---|
| `Code must use at least one variable or tool from context` | The model answered in prose instead of delegating. Use a model with reliable tool calling (see `scenarios/`). |
| `Error: ...` after the answer | A delegation failed; the text names the specialist. Re-run, and check the model with `scripts/smoke_llm.sh`. |
| Writes list is `[]` | The model skipped the `ops` step. Compare with the trajectory (Lab 3) to see where it stopped. |
