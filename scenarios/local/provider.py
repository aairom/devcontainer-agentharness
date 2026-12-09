"""Scenario A provider: a local model (llama.cpp or Ollama) running on the host."""
from urllib.parse import urlparse

from harness_core.config import Settings, in_container, is_private_host
from harness_core.llm_client import ChatClient, LLMError


class Provider:
    def env_defaults(self) -> dict[str, str]:
        return {"AGENT_SETTING_CONFIG": "settings.openai.toml", "OPENAI_API_KEY": "local-not-used"}

    def check(self, settings: Settings) -> list[str]:
        problems: list[str] = []
        host = urlparse(settings.base_url).hostname
        if in_container() and host in ("localhost", "127.0.0.1", "::1"):
            problems.append(
                f"OPENAI_BASE_URL points at {host}, which is this container. Use host.containers.internal (Podman) "
                "or host.docker.internal (Docker) and make the model server listen on an interface the container can reach."
            )
            return problems
        if host and not is_private_host(host):
            problems.append(
                f"warning: {host} is not a local address; profile 'local' normally targets the host machine. "
                "Use profile 'hosted' for remote APIs."
            )
        client = ChatClient.from_settings(settings)
        try:
            models = client.list_models(timeout=10)
        except LLMError as exc:
            problems.append(f"GET /models failed: {exc}. Is the model server running (llama.cpp on 9931, Ollama on 11434)?")
            return problems
        if models and settings.model_name not in models:
            shown = ", ".join(models[:8])
            problems.append(f"MODEL_NAME {settings.model_name!r} is not served. The server lists: {shown}")
            return problems
        # /models can answer 200 while chat fails (llama.cpp with a missing model file): do a real call.
        try:
            client.ping(timeout=60)
        except LLMError as exc:
            problems.append(
                f"chat request failed although /models works: {exc}. "
                "With llama.cpp check that the model file exists and the server log shows the model loaded."
            )
        return problems

    def describe(self) -> str:
        return (
            "Local model on the host: the harness runs in the container and calls an OpenAI-compatible server "
            "(llama.cpp, Ollama) through host.containers.internal. No internet is needed at runtime and prompts "
            "never leave the machine. Tool calling quality depends on the model and on the server's chat template."
        )
