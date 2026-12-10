# Incident report: slow chat and slow file upload (CUGA web UI, CPU-only host)

| | |
|---|---|
| Component | CUGA demo app started by `scripts/start.sh` (`uv run cuga start demo`), port 7860 |
| Host | Apple M4 Max, 14 cores, 36 GB RAM, macOS; the operator works on CPUs only |
| Evidence | `.run/app.log` (3,198 lines, 2026-12-09 22:56 to 2026-12-10 08:05, log-local time), CUGA 1.x sources in `_sources/cuga-agent` |
| Model | `granite4.2:latest` through Ollama, `http://localhost:11434/v1` |
| Status | Root cause of the upload delay confirmed from the log. Chat delay is strongly indicated but **not directly measured** (see "Limits of this analysis"). |

## 1. Executive summary

* **No crash is in the evidence.** The app ran for about 9 hours and ended with an orderly `Shutting down` / `Application shutdown complete` at 08:05:38. The `leaked semaphore` line after it is a normal multiprocessing warning at exit. The slow chat and slow upload were performance faults, not a process failure.
* **Upload (confirmed).** Uploading a 163 KB PDF took **136.0 s**. Parsing took 4.3 s and storing took 0.08 s. **Embedding took 131.5 s (96.7 %)** for only 53 chunks, about 2.5 s per chunk. The embedder was running through the Apple CoreML/MPS accelerator (`embed_device=Apple GPU (CoreML/MPS)`), which is the opposite of what a CPU-only operator wants. In a local benchmark, the same embedding model on the plain CPU provider handled 53 chunks in **1.5 s** (about 29 ms per chunk), roughly 87 times faster.
* **Chat (strongly indicated).** Two one-line questions took **98 s** and **36 s** end to end. All of that time sits in one model call. The gateway, policy checks and tool registry cost milliseconds. Every request sends a fixed prompt of about **9,400 tokens**, so a CPU-bound model server spends most of its time reading the prompt before it writes a word.
* **Top fixes:** (1) set `DYNACONF_KNOWLEDGE__EMBEDDINGS__USE_GPU=false` in `.env`; (2) keep the model loaded and use a smaller, CPU-appropriate model; (3) make the UI show ingest progress so users stop retrying.

## 2. Timeline (log-local time, 2026-12-09)

```mermaid
timeline
    title Incident timeline
    22:56:34 : App starts (registry 8001, knowledge MCP 8113, UI 7860)
    22:56:52 : UI ready. Knowledge warmup done in 4.6 s (CoreML partitions logged)
    22:57:05 : Chat 1 starts. Prompt = 9,437 tokens
    22:58:43 : Chat 1 answers. 98 s total
    23:00:04 : Chat 2 starts. Prompt = 9,430 tokens
    23:00:40 : Chat 2 answers. 36 s total, answer contains raw tool_call text
    23:01:23 : PDF upload starts (163 KB, 53 chunks)
    23:01:27 : Parse done (4.3 s). Embedding starts
    23:02-23:03 : User retries twice, both rejected with HTTP 409
    23:03:39 : Embedding done, upload returns 200 (136 s total)
    Dec 10 08:05 : Clean shutdown
```

Severity progression: no degradation trend is visible. Both symptoms were present from the first request after startup, which points to configuration and capacity, not a leak or a gradual fault. Between 23:03 and 08:05 the log holds only hourly knowledge maintenance entries.

## 3. Finding A: chat is slow

### Evidence

| Observation | Source |
|---|---|
| Chat 1: `Created new state` 22:57:05.460, `call_model` 22:57:05.560, answer 22:58:43.205, stream finished 22:58:43.322 | `app.log` lines 1295, 1928, 1946, 2042 |
| Chat 2: `call_model` 23:00:04.233, answer 23:00:40.396 | lines 2704, 2725 |
| Time before the model call (routing, policy check of 53 policies, tool load) | about 0.1 s |
| Prompt size per request: 9,437 and 9,430 tokens for a 12-word question (`messages: 17`, `tools: 0`, `prompt: 9418`) | lines 1926, 2703 |
| Chat 2 answer leaked `<tool_call>` text into the reply | line 3016 (already documented in `Docs/troubleshooting.md`) |

### Most likely causes (ranked)

1. **Prompt processing on CPU (high confidence).** About 9.4 k fixed tokens go to the model on every turn. On a CPU-only Ollama, reading that prompt is the dominant cost, and it repeats on every turn unless a prompt cache hits.
2. **Cold model load on the first request (medium).** Chat 1 was 62 s slower than chat 2 with the same prompt size. A cold load of the model into memory, which Ollama does on the first request, explains this gap. This is an inference: Ollama's own log was not available.
3. **Model too heavy or too weak for the job (medium).** The second reply shows the model failing at tool calling. Failed turns cause retries and longer outputs.
4. **Not causes:** database queries, message queues, network latency and the policy engine. Everything runs on loopback, the checkpointer is in memory (`kind=memory`), and 53 policies are matched in about 1 ms.

### Remediation

* Keep the model resident and cap context, in Ollama's environment: `OLLAMA_KEEP_ALIVE=24h`, `OLLAMA_NUM_PARALLEL=1`, and a context length that fits the prompt (for example 16384) so memory is not wasted.
* For CPU-only inference, pin the model to CPU with a Modelfile variant (not verified here, because Ollama was not running during the investigation):

```
# Modelfile
FROM granite4.2:latest
PARAMETER num_gpu 0
PARAMETER num_ctx 16384
```

```bash
ollama create granite4.2-cpu -f Modelfile
# then in .env:  MODEL_NAME=granite4.2-cpu
```

* Reduce the 9.4 k prompt: disable tool apps and knowledge tools that the task does not use in the CUGA Manage page, and publish the change.
* Try a smaller tool-capable model and compare with `scripts/smoke_llm.sh` and lab B1 (cost lens).

## 4. Finding B: file upload is slow

### Evidence

```
23:01:23.582  Task ... pending -> running   (size=166887 bytes)
23:01:27.925  Loaded 53 raw chunks
23:03:39.633  Ingest timings: total=136.039s | parse=4.343s (docling, layout=transformers/mps)
              | embed=131.494s + insert=0.08s | finalize=0.015s | chunks=53
              (provider=fastembed, model=intfloat/multilingual-e5-small,
               embed_device=Apple GPU (CoreML/MPS))
```

| Phase | Time | Share |
|---|---|---|
| Parse (Docling) | 4.3 s | 3.2 % |
| **Embed** | **131.5 s** | **96.7 %** |
| Insert + finalize | 0.1 s | 0.1 % |

### Root cause

`use_gpu` defaults to `true` in `knowledge_settings.toml` (line 52). The engine then adds `CoreMLExecutionProvider` to the ONNX provider list (`engine.py`, `_detect_accelerator`). At startup the log shows the CoreML provider splitting the embedding graph into **86 partitions**, with only 602 of 1,010 nodes supported (log line 809). A graph cut into that many pieces forces many hand-offs between CoreML and the CPU, and CoreML also recompiles for new input shapes. That is a plausible reason for 2.5 s per chunk. This explanation of *why* is a hypothesis. The *measurement* is not: the log shows 131.5 s for 53 chunks, and my local benchmark of the cached `multilingual-e5-small` model showed:

| Provider | 53 chunks of about 450 tokens |
|---|---|
| CPU only | 1.5 s (29 ms per chunk) |
| CoreML + CPU | did not finish in 100 s (killed) |

The benchmark used the cached quantized ONNX file and synthetic text, so absolute numbers are indicative only. The gap is large enough to be decisive.

### Other contributing factors

* **The upload request is synchronous.** `routes.py` waits for ingest when `wait` is set, and the single `POST /api/knowledge/documents` returned `200` at 23:03:39, the same second ingest finished. The browser connection stays open for the full 136 s with no progress shown.
* **Retries made it worse to watch, not to run.** Two further `POST` requests were rejected with `409 Conflict` (lines 3154, 3164) because the same file was already being ingested. About 80 `GET /api/workspace/tree` polls ran in the meantime. These are harmless but are a sign the user saw no progress.
* **Chunk size 800 against a 512-token embedder ceiling.** The log warns about this at line 3109. It does not explain the delay, but it hurts retrieval quality.
* **Not causes:** network bandwidth (163 KB over loopback), disk I/O (insert took 0.08 s), the processing pipeline (parse 4.3 s) and ingest queue pressure (`max_ingest_workers=2`, one task).

### Remediation

Add one line to `.env` (read by `scripts/start.sh`), then restart:

```bash
echo 'DYNACONF_KNOWLEDGE__EMBEDDINGS__USE_GPU=false' >> .env
scripts/stop.sh && scripts/start.sh
```

I checked that this variable is honored: with it set to `false`, `KnowledgeConfig.from_settings(settings).use_gpu` returns `False`. If you changed the setting in the Manage page earlier, publish it again, because a restart applies the published version (`Docs/troubleshooting.md`). Docling's layout stage also uses MPS today (`layout=transformers/mps`), so parse time may rise a little on CPU. It was only 4.3 s, so this is acceptable.

Optional tuning (CPU): `CUGA_MAX_INGEST_WORKERS=2` is already a reasonable value, and `DYNACONF_KNOWLEDGE__EMBEDDINGS__BATCH_SIZE=32` keeps memory bounded. Set the chunk size to 512 to match the embedder.

## 5. System resource utilization

**No resource telemetry was captured during the incident**, so utilization can only be inferred:

* During the 131 s embedding phase the app was compute-bound inside CoreML/ONNX, not waiting on disk or network.
* During chat, the wait was inside the model server's prompt processing and generation.
* The log contains no memory, CPU or swap samples, and no OOM or kill messages.

This gap is itself a finding: with no baseline, the incident could not be explained from resource data (see section 6).

## 6. Detection and monitoring recommendations

| Priority | Action | How |
|---|---|---|
| 1 | Alert on ingest phase time | Log line `Ingest timings (...)` already exists. Alert when `embed=` exceeds 5 s per 50 chunks. |
| 1 | Alert on chat latency | Compute stream duration from `Created new state for thread_id` to `Stream finished for thread_id`. |
| 2 | Capture resource samples | Run `vm_stat 5`, `top -l 0 -s 5 -n 10` or `sudo powermetrics --samplers cpu_power,gpu_power -i 5000` during tests. |
| 2 | Model server visibility | `ollama ps` (loaded model, CPU/GPU split) and Ollama's own log. |
| 3 | Per-request tracing | Enable Langfuse (see C1 lab and `.env.example`) for a per-step breakdown. |
| 3 | Smoke test | `scripts/smoke_llm.sh` after every config change. |

Commands used in this investigation (verified):

```bash
# chat durations per thread, and upload phase timings, from the log
cd .run && awk '
/Created new state for thread_id/ {s=$2; sub(/\..*/,"",s); start[$NF]=s}
/Stream finished for thread_id/ {e=$2; sub(/\..*/,"",e); split(start[$NF],a,":"); split(e,b,":");
  printf "chat %s %ds\n", substr($NF,1,8), (b[1]*3600+b[2]*60+b[3])-(a[1]*3600+a[2]*60+a[3])}
/Ingest timings/ {print}' app.log
```

## 7. Limits of this analysis

* Ollama was not running when I investigated, so its prompt-processing and load timings could not be measured. The chat cause is an inference from timestamps and token counts.
* I did not capture the browser side, so any client-side delay is not ruled out. The server log shows the server-side time only.
* The CPU benchmark used synthetic text and the quantized model file found in the cache, not the exact engine code path.
* The a2a logs (`.run/a2a/*.log`, 2026-12-09 14:01) contain a `ContextVar ... created in a different Context` error at shutdown. It belongs to the Lab 5 session, not to this incident.

## 8. Prioritized action list

1. Set `DYNACONF_KNOWLEDGE__EMBEDDINGS__USE_GPU=false` and re-run the same upload. Expected: embed phase under 5 s. **Verify by comparing the `Ingest timings` line.**
2. Keep the model loaded (`OLLAMA_KEEP_ALIVE`) and test a CPU-pinned, smaller model.
3. Trim the 9.4 k-token prompt by disabling unused tools.
4. Add the two log-based alerts from section 6.
5. Ask the CUGA project whether uploads can return a task id with progress (`wait=false` path exists in `routes.py`) so the UI is not blocked.
