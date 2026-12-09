# Lab B1 - Cost lens (profile: hosted)

**Level:** intermediate  **Time:** 10 min  **Needs:** profile `hosted`, Lab 3 done, two model ids your provider serves.

This lab belongs to the `hosted` profile. Under another profile it exits and tells you how to switch; add
`--any-profile` for a dry run.

## Objective
Run one task under two models and compare tokens, model calls, tool calls and time, so a model choice rests on numbers.

## Run
```bash
scripts/use-profile.sh hosted
# in .env: MODEL_NAME=<model A>   and   MODEL_NAME_B=<model B>
scripts/run-lab.sh B1
scripts/run-lab.sh B1 --model-b <model B> --price-in 1 --price-out 4   # optional estimate at YOUR rates
```
The table is saved to `output/<timestamp>_labB1_cost_lens.txt`.

## What happens
```mermaid
flowchart LR
    T[same task] --> A[agent, MODEL_NAME]
    T --> B[agent, MODEL_NAME_B]
    A --> RA[run receipt A]
    B --> RB[run receipt B]
    RA --> X[comparison table]
    RB --> X
    P[your rates, optional] --> X
```
- Both runs use the same tool and prompt; only the model name changes (`dataclasses.replace` on the settings).
- Each run turns on the run receipt (the Lab 3 flag) and reads `llm_calls`, `tool_call_count`, token counts and wall time.
- The receipt reports **tokens, not money**. The estimate is `tokens x the rate you pass`, nothing more.
- A model that answers without calling the tool is flagged: its numbers are not comparable.

## Example (dry run, local Ollama models, not a hosted API)
```text
model              llm calls  tool calls  in tok  out tok  total  seconds
granite4.2:latest  2          1           1223    288      1511   12.2
llama3.2:latest    2          1           798     34       832    2.5
```
Both models called the tool once. The smaller one used about half the tokens here. That says nothing about a hosted
provider; run the lab on yours.

## Limits - read these
- One run per model is an anecdote. Token counts are fairly stable, seconds are not; run it twice.
- A cheaper model that gets the answer wrong is not cheaper. The lab prints each answer's tool use, not its correctness.
- Prices change and differ by contract, so none are built in.
- Prompt caching can make repeat runs look cheaper (the receipt shows `cached` when the provider reports it).

## Checkpoint
Where do the tokens go: the question, the tool description, or the model's reply? Which of those can you shrink without
changing the model?
