"""Scenario C provider: IBM watsonx.ai (not OpenAI-compatible; uses the langchain-ibm client CUGA already ships)."""
from urllib.parse import urlparse

from harness_core.config import Settings, env_value, is_placeholder

ENDPOINT_SUFFIXES = (".ml.cloud.ibm.com", ".cloud.ibm.com", ".ibm.com")


class Provider:
    def env_defaults(self) -> dict[str, str]:
        return {"AGENT_SETTING_CONFIG": "settings.watsonx.toml"}

    def check(self, settings: Settings) -> list[str]:
        problems: list[str] = []
        if is_placeholder(env_value(settings.env, "WATSONX_API_KEY")):
            problems.append("WATSONX_API_KEY is empty or a placeholder; paste your IBM Cloud API key into .env.")

        project = settings.env.get("WATSONX_PROJECT_ID", "")
        space = settings.env.get("WATSONX_SPACE_ID", "")
        has_project, has_space = not is_placeholder(project), not is_placeholder(space)
        if not has_project and not has_space:
            problems.append("Set WATSONX_PROJECT_ID or WATSONX_SPACE_ID in .env (exactly one).")
        elif has_project and has_space:
            problems.append(
                "warning: both WATSONX_PROJECT_ID and WATSONX_SPACE_ID are set; CUGA uses the space and ignores the project."
            )

        url = settings.env.get("WATSONX_URL", "")
        host = urlparse(url).hostname or ""
        if not url or is_placeholder(url):
            problems.append("WATSONX_URL is not set (example: https://us-south.ml.cloud.ibm.com).")
        elif not host.endswith(ENDPOINT_SUFFIXES):
            problems.append(f"warning: WATSONX_URL host {host!r} does not look like a watsonx.ai endpoint (*.ml.cloud.ibm.com).")

        if settings.agent_setting_config and "watsonx" not in settings.agent_setting_config:
            problems.append(
                f"warning: AGENT_SETTING_CONFIG={settings.agent_setting_config} is not a watsonx settings file; "
                "expected settings.watsonx.toml."
            )
        return problems

    def smoke_chat(self, settings: Settings, prompt: str) -> str:
        """One real model call through langchain-ibm (the client CUGA uses); imported lazily because it is slow."""
        from langchain_ibm import ChatWatsonx

        kwargs = {
            "model_id": settings.model_name,
            "url": settings.env["WATSONX_URL"],
            "apikey": env_value(settings.env, "WATSONX_API_KEY"),
            "params": {"max_completion_tokens": 16, "temperature": 0.0},
        }
        if settings.env.get("WATSONX_SPACE_ID"):
            kwargs["space_id"] = settings.env["WATSONX_SPACE_ID"]
        else:
            kwargs["project_id"] = settings.env["WATSONX_PROJECT_ID"]
        reply = ChatWatsonx(**kwargs).invoke(prompt)
        return str(reply.content)

    def describe(self) -> str:
        return (
            "IBM watsonx.ai: enterprise-governed models reached through the IBM Cloud API with a project or space ID. "
            "Model availability differs per region, and missing entitlements surface as authentication errors. "
            "Switch to 'local' or 'hosted' with scripts/use-profile.sh if the account is not ready."
        )
