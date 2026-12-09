# Lab 6 (stretch) - Knowledge with citations

**Level:** stretch  **Time:** 20 min  **Needs:** Lab 1 done; the first run needs internet access once.

## Objective
Let the agent answer from your own documents and show which file and section each claim came from.

## Run
```bash
scripts/run-lab.sh 6
```
Put your own documents (`.md`, `.txt`, `.pdf`, `.docx`, `.html`) anywhere under `input/`; the lab reads it
**recursively**. When `input/` has no usable file, the lab indexes the two sample files in
`labs/06-stretch-knowledge/sample/` (travel policy and expense claims), so it always runs. The answer is saved to
`output/` as `YYYYmmdd_HHMMSS_lab6_answer.txt`.

To ask your own question, edit `QUESTION` in `lab.py`.

## What happens
```mermaid
flowchart LR
    D[input/ or sample/] -->|ingest: split, embed| V[(vector store<br/>temp folder)]
    Q[question] -->|1 retrieve first| V
    V -->|top 3 chunks| P[prompt with context]
    Q --> P
    P --> A[agent]
    A -.->|optional: knowledge_search_knowledge| V
    A --> R[answer with 1, 2 + sources]
```
- **Retrieve first.** `retrieve_first` searches the store *before* the model is asked and `context_block` puts the three
  best chunks in the prompt as `[1]`, `[2]`, `[3]`. Retrieval no longer depends on the model choosing to call a tool.
- `CugaAgent(enable_knowledge=True, enable_citations=True)` adds one tool, `knowledge_search_knowledge`.
- `agent.knowledge.ingest(...)` splits each file into chunks and stores one vector per chunk.
- When the model searches again itself, it cites chunks with `[s1]`; CUGA turns that into numbered `[1]` and fills
  `result.sources` (file, section, score, snippet). When it answers from the pre-retrieved context, `result.sources` is
  empty, so the report maps each `[n]` in the answer back to the chunk it was given (`cited_numbers`).
- The store is a temporary folder, so each run starts clean and nothing is written to `.cuga/`.
  Knowledge is off by default in CUGA; the lab switches it on only for its own run.

## Scope of this lab (on purpose)
- **Ephemeral:** the store is a temporary folder deleted at the end of the run. No persistent knowledge base.
- **No upload:** documents come only from `input/` (recursively) or `sample/`. The CUGA web UI's Knowledge Base tab is
  not used, and agent-level knowledge there stays off.
- **No quality metrics:** nothing scores retrieval. Checking that a citation supports its claim is the checkpoint below.
- **fastembed only.** CUGA also supports huggingface, openai, ollama, openrouter and litellm embeddings and a Postgres
  store. They are listed in the comments of `lab.py` and are neither active nor tested. They would send your text to
  another service.

## Embedding model (read this)
Retrieval needs an embedding model. CUGA uses `fastembed` and downloads a small model (about 190 MB) from Hugging
Face on the first ingest (`intfloat/multilingual-e5-small`), then caches it in `~/.cache/cuga/fastembed`. Inside the dev
container that folder is not kept across rebuilds, so a rebuilt container downloads it again. So the **first run needs internet access**; after that it works offline.
Only the embedder is downloaded: your documents and questions stay on this machine, and the chat model is still
the one from your profile. The first ingest also takes 10-15 s because the document parser starts up.

## Expected output (wording and scores vary)
```
Documents (labs/06-stretch-knowledge/sample/): expense_claims.md, travel_policy.md
Question: What is the daily meal allowance, and who has to approve a business class flight?

Retrieved before the model was asked:
  (1) travel_policy.md > Travel policy › Meals and lodging  (score 0.65)
  (2) travel_policy.md > Travel policy  (score 0.64)
  (3) expense_claims.md > Expense claims  (score 0.61)

Answer: The daily meal allowance is 60 euros [1]. Business class flights require written approval from a vice president [2].

Sources:
  [1] travel_policy.md > Travel policy › Meals and lodging  (score 0.65)
      Travel policy Meals and lodging The daily meal allowance is 60 euros. Hotels are capped at
  [2] travel_policy.md > Travel policy  (score 0.64)
      Travel policy Employees may book economy flights for trips under 6 hours. Business class n
```
(Real output of Ollama `granite4.2:latest`, about 50 s, run after the retrieve-first change.) The lab builds the agent in `function_calling` mode; in the
default mode this small model printed the tool call as its answer and nothing was searched.

## Beyond this lab (pointers, not exercises)
- **Events service:** CUGA ships a separate events service (`CUGA_EVENTS_ENABLED`, used by the consumer in Lab 5)
  that can trigger runs on a schedule, for example a recurring report over these documents.
- **Evolve memory:** CUGA can keep what it learned across runs (the `cuga[evolve]` family of features). It is not
  part of the baseline and is not tested here.

## Checkpoint questions
1. Which sentence of the answer is *not* supported by a source, if any? How would you find out?
2. What happens to the answer if you delete `travel_policy.md` from the store? Try a question it alone could answer.
3. Why does a citation make a wrong answer easier to catch than a plain answer?

## Common errors
| Message | Cause and fix |
|---|---|
| Hangs on "Indexing documents" | First run downloading the embedding model; wait, or check your network. |
| `could not index <file>` | Unsupported or unreadable file. Remove it from `input/` or convert it to `.md`. |
| `(none - the answer did not cite a retrieved chunk)` | The harness retrieved chunks, but the answer has no `[1]`-`[3]` that points at one. The model ignored the context; use a model that follows instructions, and read the raw answer. |
| `(none - the answer did not cite a document)` | Nothing was retrieved (empty store or no match) and the model did not search either. Check the `Retrieved before the model was asked` list. |
| Answer cites `[1]` but says something the file does not | Small models paraphrase loosely; compare the snippet with the claim. |
