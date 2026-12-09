# Lab 0 - Hello harness

**Level:** beginner  **Time:** 10 min  **Needs:** a working backend (`scripts/smoke_llm.sh` exits 0). No CUGA.

## Objective
See that an agent harness is a small loop around a model, by reading and running about 40 lines of plain Python.

## Run
```bash
scripts/run-lab.sh 0
```

## What happens
`lab.py` sends the question and one tool description to the model, runs the tool the model asks for,
sends the result back, and stops when the model answers in plain text.

```mermaid
flowchart LR
    Q[question] --> M[model]
    M -- tool call --> T[run tool]
    T -- result --> M
    M -- plain text --> A[final answer]
```

## Expected output (wording of the answer varies by model)
```
[step 1] model asks for get_account_revenue({'account': 'Acme'}) -> Acme: 1200000 USD per year
[step 2] model answers: The annual revenue of the Acme account is 1,200,000 USD.
```

## Checkpoint questions
1. Which lines of `run_loop` are the "harness", and which are the "model"?
2. What would happen without `MAX_STEPS`? Edit `lab.py` so the tool is missing from `TOOL_FUNCTIONS` and run it again.
3. Where does the model learn that `get_account_revenue` exists? (Look at `TOOLS`.)

## Common errors
| Message | Cause and fix |
|---|---|
| `ERROR: ... profile` | No profile chosen. Run `scripts/use-profile.sh <local\|hosted\|watsonx>`. |
| `Preflight failed` | Backend not reachable or model name wrong. Run `scripts/smoke_llm.sh` for the exact reason. |
| `Stopped after 5 steps` | The model keeps calling tools. Try a larger model or a clearer question. |
