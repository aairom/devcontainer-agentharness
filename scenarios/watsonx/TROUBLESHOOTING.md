# Troubleshooting: watsonx

| Symptom | Cause | Fix |
|---|---|---|
| `WATSONX_API_KEY is empty or a placeholder` | `.env` still holds `your-watsonx-key` | Paste your IBM Cloud API key |
| `Set WATSONX_PROJECT_ID or WATSONX_SPACE_ID` | Neither set | Set exactly one, copied from your watsonx.ai project or space |
| `warning: both ... are set` | Both set | CUGA uses the space; remove one to avoid confusion |
| `WATSONX_URL is not set` / host does not look like watsonx.ai | Missing or wrong region endpoint | Use the endpoint for the region that hosts your instance |
| Authentication or 401/403 error from the model call | Wrong key, or the account lacks entitlement for the project, space or model | Check the key, project/space membership and model access in the console |
| Model not found | Model availability differs by region | Pick a model listed for your region; set `MODEL_NAME` |
| Project vs space confusion | IDs are not interchangeable | A space ID goes in `WATSONX_SPACE_ID`, a project ID in `WATSONX_PROJECT_ID` |
| `warning: AGENT_SETTING_CONFIG ... not a watsonx settings file` | Profile switched by hand | `scripts/use-profile.sh watsonx` |
| Corporate proxy errors | TLS inspection | Install the corporate CA in the container |
| Account not ready | No entitlement yet | `scripts/use-profile.sh local` (or `hosted`) and continue the labs |
| Lab C1 shows `Tracing: off` | Langfuse variables missing or the flag is not `true` | Set all three `LANGFUSE_*` variables and `DYNACONF_ADVANCED_FEATURES__LANGFUSE_TRACING=true`; the lab does not check that traces arrive |
| Lab C1 audit trail names `unnamed-reviewer` | `APPROVER_NAME` not set | Set `APPROVER_NAME` in `.env` |
