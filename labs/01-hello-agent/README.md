# Lab 1 - Hello agent

**Level:** beginner  **Time:** 10 min  **Needs:** Lab 0 done; a backend that supports tool calling.

## Objective
Run the same task as Lab 0 through CUGA and name which parts of the loop the harness now owns.

## Run
```bash
scripts/run-lab.sh 1
```
The first start takes about 10 s while CUGA builds the agent.

## What happens
`build_agent(settings, tools=[get_account_revenue], execution_mode="function_calling")` creates a CUGA agent.
`agent.invoke(question, track_tool_calls=True)` runs the loop and records each tool call on the result.

## Expected output
```
Answer: The annual revenue of the Acme account is **1,200,000 USD per year**.
Tool call: get_account_revenue({'account': 'Acme'}) -> Acme: 1200000 USD per year
```

## Checkpoint questions
1. List what you wrote in Lab 0 that you did not write here (messages, tool schema, dispatch, stop condition).
2. Why does `function_calling` mode fail closed when the agent has no tools? (Change `tools=[]` and watch.)
3. What does `track_tool_calls=True` add to the result?

## Common errors
| Message | Cause and fix |
|---|---|
| `Tool call: (none ...)` | The model answered without the tool. Use a model with tool support (see `scenarios/*/README.md`). |
| Very slow first answer | Small local models are slow on the first call; the lab allows up to 10 minutes. |
