# Troubleshooting: hosted

| Symptom | Cause | Fix |
|---|---|---|
| `OPENAI_API_KEY is empty or a placeholder` | `.env` still holds `your-api-key` | Paste your key into `.env` |
| `OPENAI_BASE_URL ... is not a valid http(s) URL` | Missing `https://` | Use the full URL |
| `should end with /v1` | api.openai.com base URL without `/v1` | `https://api.openai.com/v1` |
| `the API rejected the key` (401/403) | Wrong key, expired, wrong project, or key not valid for this base URL | Re-issue the key; confirm provider and URL belong together |
| `GET /models returned 404` | Base URL lacks `/v1` or a gateway prefix | Check the provider's documented base URL |
| `warning: could not list models` | Gateway hides `/models` | Ignore if the model call in the smoke test passes |
| `warning: MODEL_NAME ... not in the provider's model list` | Alias or deployment name | Ignore if the smoke call passes; otherwise copy a listed id |
| HTTP 429 | Rate limit or quota | Wait, lower concurrency, or use another key |
| TLS or certificate errors | Corporate proxy inspecting traffic | Install the corporate CA in the container; do not disable verification |
| Works on the host, fails in the container | Container has no route or proxy settings | Pass proxy variables in `.env` and re-run the smoke test |
| Lab B1 exits asking for `MODEL_NAME_B` | Only one model configured | Set `MODEL_NAME_B` in `.env` to a model other than `MODEL_NAME`, or pass `--model-b` |
| Lab B1 flags a model as "answered without calling the tool" | The model skipped tool calling | Use a model with tool support; its row is not comparable |
