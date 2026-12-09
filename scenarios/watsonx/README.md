# Scenario C: IBM watsonx.ai

**Story:** IBM-aligned enablement, governance and audit-trail discussion. The model runs on watsonx.ai and is reached
through the IBM Cloud API, not an OpenAI-compatible endpoint.

## Setup

1. `scripts/use-profile.sh watsonx --no-smoke`
2. Edit `.env`:
   - `WATSONX_URL`: the regional endpoint of your instance (for example `https://us-south.ml.cloud.ibm.com`).
   - `WATSONX_API_KEY`: your IBM Cloud API key (`WATSONX_APIKEY` is the deprecated spelling; both are accepted).
   - Exactly one of `WATSONX_PROJECT_ID` or `WATSONX_SPACE_ID`.
   - `MODEL_NAME`: a model id available in your region.
3. `scripts/smoke_llm.sh` must end with `smoke test passed`.

If the account is not ready, switch back with `scripts/use-profile.sh local` or `hosted`; your values are restored.

## Decisions

| Decision | Why |
|---|---|
| `settings.watsonx.toml` | Ships with CUGA; selects the `watsonx` platform. CUGA reads `MODEL_NAME`, `WATSONX_PROJECT_ID` / `WATSONX_SPACE_ID` from the environment, and `langchain-ibm` reads `WATSONX_URL` and the key. |
| `WATSONX_API_KEY` is canonical | `langchain-ibm` marks `WATSONX_APIKEY` deprecated. The harness accepts both and `cuga_factory` forwards the canonical name. |
| Project vs space | CUGA uses the space when both are set. Setting both is a warning; neither is a failure. |
| Own `smoke_chat()` | The API is not OpenAI-compatible, so the smoke test calls the same `ChatWatsonx` client CUGA uses. |
| No network probe in `check()` | The only network call is the smoke test, so a bad credential shows up as the model's own error. |

## CUGA wiring

`harness_core.cuga_factory` exports `AGENT_SETTING_CONFIG=settings.watsonx.toml`, `MODEL_NAME` and every `WATSONX_*`
variable. The stretch route through watsonx Orchestrate (`settings.wxo.toml`, `cuga[wxo]`) is not part of the baseline.

## Verified and not verified

- Verified: provider checks and the `ChatWatsonx` call arguments with offline tests (a stub replaces the client).
  Key, URL and project/space handling was read from the installed `cuga` and `langchain-ibm` sources.
- **Not verified against a real watsonx.ai account**; no credentials were available. Covered by the opt-in live matrix in ST-8.

Scenario lab **C1 Governed agent** arrives in ST-8.
