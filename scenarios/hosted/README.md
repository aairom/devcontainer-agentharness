# Scenario B: hosted OpenAI-compatible API

**Story:** short workshops where reliable tool calling matters and each learner holds an API key. Prompts and tool
results leave the machine.

## Setup

1. `scripts/use-profile.sh hosted --no-smoke`
2. Edit `.env`: `OPENAI_API_KEY` (your key), `OPENAI_BASE_URL` (provider or gateway URL, usually ending in `/v1`),
   `MODEL_NAME` (the id your provider uses).
3. `scripts/smoke_llm.sh` must end with `smoke test passed`.

Never paste keys into chat, issues or commits. `.env` is git-ignored and written with mode 600.

Groq through its OpenAI-compatible endpoint works with this profile (set the base URL and key accordingly). CUGA's
native Groq settings (`AGENT_SETTING_CONFIG=settings.groq.toml` with `GROQ_API_KEY`) also exist, but the smoke test
only speaks the OpenAI-compatible protocol.

## Decisions

| Decision | Why |
|---|---|
| Same `settings.openai.toml` as local | One code path; only URL, key and model differ, so a lab result differs by backend and nothing else. |
| A placeholder key stops the check before any request | Avoids sending `your-api-key` to a real service and getting a confusing 401. |
| Missing `/models` or an unlisted model name is only a warning | Gateways (LiteLLM, Azure-style) often hide `/models` or use aliases. A real 401/403/404 is a problem. |
| Plain `http` warns | Key and prompts would travel unencrypted. |

## CUGA wiring

Identical to local: `AGENT_SETTING_CONFIG`, `MODEL_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` exported by
`harness_core.cuga_factory`. CUGA's `settings.openai.toml` reads the base URL from the environment.

## Verified and not verified

- Verified: provider logic with offline tests (placeholder key, bad URL, `/v1`, 401, 404, missing model, plain http).
- **Not verified against a real hosted service**; no key was available. Covered by the opt-in live matrix in ST-8.

Scenario lab **B1 Cost lens** arrives in ST-8.
