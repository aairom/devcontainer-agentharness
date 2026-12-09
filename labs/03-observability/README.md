# Lab 3 - Observability

**Level:** intermediate  **Time:** 15 min  **Needs:** Lab 1 done.

## Objective
Look inside one run: what the model was asked, which tools ran, how many tokens and seconds it cost.

## Run
```bash
scripts/run-lab.sh 3
```
The report and the raw trajectory are written to `output/` as `YYYYmmdd_HHMMSS_lab3_report.txt` and
`..._lab3_trajectory.json`.

## What happens
Two feature flags are switched on for one run: `run_receipt` (a summary on `result.receipt`) and
`tracker_enabled` (a JSON trajectory with every internal step). `lab_support.feature_flags` sets them safely
(CUGA reads them once at import time, so a plain environment variable set later is ignored).

## Expected output (numbers vary)
```
Run receipt:
┌─ Run Receipt ──────────────────────────┐
│ model: ...                             │
│ tokens: 1,222 in / 165 out (1,387)     │
│ llm calls: 2   tool calls: 1           │
│ slowest tool: get_account_revenue 0.2s │
└────────────────────────────────────────┘
Trajectory: <session>.json
 1  Assistant_tool_calls  prompts=3  [{"name": "get_account_revenue", ...
 ...
 8  FinalAnswerAgent      prompts=0  {"thoughts":[],"final_answer":"..."}
```

## About `cuga viz`
CUGA's own trajectory viewer (`cuga viz`) needs the `cuga-viz` package, which is not published on PyPI, so it cannot
be installed here. This lab prints the same step list as text instead.

## Checkpoint questions
1. How many model calls did the run need, and why is it more than one?
2. Which trajectory step shows the tool's raw result, and which one the text the user sees?
3. What does the receipt not tell you that you would need to estimate cost? (It reports tokens, not money.)

## Common errors
| Message | Cause and fix |
|---|---|
| `(no receipt: flag not active)` | The flags were set after CUGA was imported by other code. Use `feature_flags` as the lab does. |
| `Trajectory: (no file was written)` | The tracker needs `generate_session_id()` and `start_experiment()` before the run (see `lab.py`). |
