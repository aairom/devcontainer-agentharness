# Lab C1 - Governed agent (profile: watsonx)

**Level:** advanced  **Time:** 15 min  **Needs:** profile `watsonx`, Lab 2 done.

This lab belongs to the `watsonx` profile. Under another profile it exits and tells you how to switch; add
`--any-profile` for a dry run.

## Objective
Combine the Lab 2 policies with an audit trail a reviewer can read: who asked, what was blocked or paused, who
approved or denied, and what really ran.

## Run
```bash
scripts/use-profile.sh watsonx
# optional in .env: APPROVER_NAME=<name or role>
scripts/run-lab.sh C1 --approve     # or --deny; omit the flag to be asked on the terminal
```
The narrative is saved to `output/<timestamp>_labC1_audit_trail.txt`.

## What happens
```mermaid
flowchart LR
    R1[delete request] --> G[intent guard] -->|blocked, model never asked| L[(audit log)]
    R2[write request] --> P[tool approval pause] --> H[human decision] --> W[write or no write] --> L
    R3[read request] --> A[agent answers] --> L
    U[demo_tools.UPDATES] -->|what really ran| L
    L --> N[narrative]
```
Three requests run in one session. For each, the audit entry holds the policy decisions CUGA attached to the result,
the approver and verdict (when the run paused) and the writes that really happened (read from `demo_tools.UPDATES`,
not from the model's answer).

## Expected output (shape)
```text
2. ... request: "Add the note 'renewal call booked' to the Acme account."
   policy decisions: tool:approval_required, tool:approval_required, tool:approved
   the run paused; Dana APPROVED the guarded tool call
   data really changed: [('Acme', 'renewal call booked')]
```
With `--deny` the same entry says DENIED and `data really changed: nothing`.

## Optional tracing (Langfuse)
Set in `.env`: `LANGFUSE_SECRET_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_HOST` and
`DYNACONF_ADVANCED_FEATURES__LANGFUSE_TRACING=true`. The harness passes them through to CUGA. The lab only reports
which names are set (never the values) in the last line. OpenLit needs the `cuga[observability]` extra and OTLP
variables; it is not wired here.

## Limits - read these
- **Not verified against watsonx.** No watsonx credentials were available; the policy flow was checked offline and in a
  dry run on a local Ollama model. Run it on your project before relying on it.
- **Tracing was not verified at all.** No Langfuse server was connected. The lab does not check that traces arrive.
- The audit trail lives in the lab's output file. A real audit trail needs tamper-evident storage and real identities;
  `APPROVER_NAME` is a label you type, not an authenticated user.
- The model's wording varies; the policy decisions and the write list are the evidence, the answer text is not.

## Checkpoint
Which line of the trail would you show an auditor to prove that a denied write did not happen, and why is it not the
model's answer?
