"""Scenario B provider: a hosted OpenAI-compatible API."""
from urllib.parse import urlparse

from harness_core.config import Settings, is_placeholder
from harness_core.llm_client import ChatClient, LLMError

KNOWN_V1_HOSTS = ("api.openai.com",)


class Provider:
    def env_defaults(self) -> dict[str, str]:
        return {"AGENT_SETTING_CONFIG": "settings.openai.toml"}

    def check(self, settings: Settings) -> list[str]:
        problems: list[str] = []
        if is_placeholder(settings.api_key):
            problems.append("OPENAI_API_KEY is empty or a placeholder; paste your provider key into .env.")
            return problems
        parsed = urlparse(settings.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            problems.append(f"OPENAI_BASE_URL {settings.base_url!r} is not a valid http(s) URL.")
            return problems
        if parsed.scheme == "http":
            problems.append(
                "warning: OPENAI_BASE_URL uses plain http; the API key and prompts travel unencrypted."
            )
        if parsed.hostname in KNOWN_V1_HOSTS and not parsed.path.rstrip("/").endswith("/v1"):
            problems.append(f"OPENAI_BASE_URL for {parsed.hostname} should end with /v1 (got {parsed.path or '/'}).")
            return problems
        try:
            models = ChatClient.from_settings(settings).list_models(timeout=15)
        except LLMError as exc:
            text = str(exc)
            if "HTTP 401" in text or "HTTP 403" in text:
                problems.append(f"the API rejected the key ({text}). Check the key, its scopes and the base URL.")
            elif "HTTP 404" in text:
                problems.append("GET /models returned 404: the base URL is probably missing /v1 or a gateway prefix.")
            else:
                problems.append(f"warning: could not list models ({text}); some gateways do not expose /models.")
            return problems
        if models and settings.model_name not in models:
            problems.append(
                f"warning: MODEL_NAME {settings.model_name!r} is not in the provider's model list "
                "(gateways often use aliases, so this may be fine)."
            )
        return problems

    def describe(self) -> str:
        return (
            "Hosted OpenAI-compatible API: fastest start and the most reliable tool calling, but it needs internet "
            "and a key, and prompts plus tool results leave this machine. Watch rate limits, quotas and corporate "
            "TLS-inspecting proxies."
        )
