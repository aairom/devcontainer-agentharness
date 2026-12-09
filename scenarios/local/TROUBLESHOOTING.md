# Troubleshooting: local

| Symptom | Cause | Fix |
|---|---|---|
| `OPENAI_BASE_URL points at localhost, which is this container` | `localhost` inside the container is the container | Use `http://host.containers.internal:<port>/v1` (Podman) or `host.docker.internal` (Docker) |
| `cannot resolve host 'host.containers.internal'` | Running on the host, not in the container, or an engine without that alias | On the host use `localhost`; in a container try `host.docker.internal` |
| `cannot connect to host...:9931` | Server not running, wrong port, or bound to `127.0.0.1` only | `lsof -i :9931 -i :11434`; restart the server listening on a reachable interface |
| `GET /models failed` | Server not ready or wrong path | Base URL must end in `/v1` |
| `MODEL_NAME '...' is not served` | Name differs from what the server lists | Copy an id from the list in the message (Ollama tags include `:latest`) |
| `chat request failed although /models works` ... `failed to load` | llama.cpp model file missing or moved | Fix the model path in the server config (`models.ini`), check the server log, restart |
| First request takes a long time | The model loads on first use | Wait; the smoke test allows 60 s for the first call |
| `the model produced only hidden reasoning` | A reasoning model ran out of tokens before answering | Use a model with a larger budget or a non-reasoning model |
| Agent loops or never calls a tool | Small model, or the server's chat template lacks tool support | Try a larger model; verify tool calling with the smoke prompt and a tool |
| Port 5000 | Reserved by AirDrop on macOS | Never use it |
| Lab A1 lists `huggingface.co` as blocked | An embedding model is not cached yet | Run any lab once while online; check the A1 preload checklist |
| Lab 6 ingest fails under the air-gap guard | The model or a tokenizer file is not cached | Run Lab 6 once online; then retry offline |
