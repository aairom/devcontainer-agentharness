# Scenarios

The same Labs 0-6 run against three interchangeable model backends. A scenario only owns what truly differs:
variables, defaults, reachability or credential checks, and docs. Behavior lives once in `src/harness_core/`.

| | [`scenarios/local`](local/README.md) | [`scenarios/hosted`](hosted/README.md) | [`scenarios/watsonx`](watsonx/README.md) |
|---|---|---|---|
| Story | Sovereign classroom | Fast start | Enterprise track |
| Model runs | on your host (llama.cpp, Ollama) | at an OpenAI-compatible provider | on IBM watsonx.ai |
| Internet at runtime | no | yes | yes |
| Credentials | dummy key | provider key | IBM Cloud key plus project or space ID |
| `AGENT_SETTING_CONFIG` | `settings.openai.toml` | `settings.openai.toml` | `settings.watsonx.toml` |
| Privacy | highest, nothing leaves the machine | lowest | enterprise-governed |
| Tool calling | depends on model and server | high | high (model dependent) |
| Verified in this repo | live against Ollama (all labs); llama.cpp failure mode reproduced | offline tests only | offline tests only |

## Switch scenario

```bash
scripts/use-profile.sh local      # or hosted, watsonx; add --no-smoke to skip the model call
scripts/smoke_llm.sh              # variables, reachability, then one real model call
```

`use-profile.sh` writes `.env` from `shared.env.template` plus the scenario's `.env.template`. It keeps values you
already filled in, never replaces a real secret with a placeholder, saves the previous file as `.env.bak`, and saves
the profile you leave as `.env.saved-<profile>` so switching back restores your model name and keys.

## Folder contract

Every scenario has exactly this shape; `tests/contract/test_scenario_contract.py` fails on any deviation, on a
template that looks like it holds a secret, and on a `required_env` entry missing from the template.

```
scenarios/<name>/
  __init__.py
  scenario.toml          name, title, required_env, optional_env, default_agent_setting, smoke_prompt, notes
  .env.template          profile block with placeholders only
  provider.py            class Provider: env_defaults(), check(settings), describe(), optional smoke_chat()
  README.md              Setup, Decisions, CUGA wiring
  TROUBLESHOOTING.md     symptom -> cause -> fix
  tests/test_provider.py offline tests, no network
```

## Add a scenario

1. Copy a folder, rename it, and edit `scenario.toml`, `.env.template` and `provider.py`.
2. Add the name to `KNOWN_PROFILES` in `src/harness_core/config.py`.
3. `check()` returns problems as strings; prefix advice with `warning:` so it is reported but does not fail.
4. A backend that is not OpenAI-compatible adds `smoke_chat(settings, prompt)` (see watsonx).
5. Run `uv run pytest tests/contract scenarios`.

Scenario code may import only `harness_core`, never another scenario (enforced by `tests/contract/test_import_direction.py`).
