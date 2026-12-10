"""Environment loading, profile detection and the Settings dataclass.

Profile precedence (plan section 5):
1. ``HARNESS_PROFILE`` (explicit, normally written into ``.env`` by ``scripts/use-profile.sh``).
2. Heuristic from variables. It only *infers*; it never overrides an explicit setting.
3. Otherwise raise ProfileError with the exact command to run.
"""
from __future__ import annotations

import ipaddress
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger("harness_core.config")

KNOWN_PROFILES = ("local", "hosted", "watsonx")
DEFAULT_AGENT_SETTING = "settings.openai.toml"
PLACEHOLDER_MARKERS = ("changeme", "your-", "generate-with", "<")


class ProfileError(RuntimeError):
    """No usable profile could be determined."""


def read_env_file(path: str | os.PathLike) -> dict[str, str]:
    """Parse a plain ``KEY=value`` file (comments and blank lines ignored, matching quotes stripped).

    Missing files give an empty dict. ``${VAR}`` is deliberately not expanded: the container
    runtime does not expand it either, so the lab keeps one behavior everywhere.
    """
    p = Path(path)
    if not p.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


# Accepted alternative spellings for a canonical variable name (langchain_ibm deprecates WATSONX_APIKEY).
ENV_ALIASES = {"WATSONX_API_KEY": ("WATSONX_APIKEY",)}


def env_value(env: Mapping[str, str], name: str) -> str:
    """Value of ``name`` or of its first non-empty alias; empty string when none is set."""
    for key in (name, *ENV_ALIASES.get(name, ())):
        if env.get(key):
            return env[key]
    return ""


def in_container() -> bool:
    """True inside a Docker or Podman container (both leave a marker file).

    ``HARNESS_ASSUME_HOST=1`` makes it False. The offline tests set it because their fake model server listens on
    127.0.0.1, which the project refuses inside a container; it is not a setting for real use.
    """
    if os.environ.get("HARNESS_ASSUME_HOST") == "1":
        return False
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


def is_placeholder(value: str | None) -> bool:
    """True for empty values and template placeholders such as ``changeme-...`` or ``your-api-key``."""
    v = (value or "").strip().lower()
    return not v or any(marker in v for marker in PLACEHOLDER_MARKERS)


def is_private_host(host: str | None) -> bool:
    """True for localhost, ``host.*.internal`` aliases, loopback and private (RFC1918/link-local) addresses."""
    if not host:
        return False
    host = host.lower().strip("[]")
    if host == "localhost" or (host.startswith("host.") and host.endswith(".internal")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


def infer_profile(env: Mapping[str, str]) -> str | None:
    """Heuristic profile guess from variables; ``None`` when nothing matches."""
    if env_value(env, "WATSONX_API_KEY"):
        return "watsonx"
    base = env.get("OPENAI_BASE_URL", "")
    if base and is_private_host(urlparse(base).hostname):
        return "local"
    if env.get("OPENAI_API_KEY") or env.get("GROQ_API_KEY"):
        return "hosted"
    return None


def load_profile(env: Mapping[str, str] | None = None) -> tuple[str, bool]:
    """Return ``(profile, inferred)``. Raises ProfileError if none can be determined or the value is unknown."""
    env = os.environ if env is None else env
    explicit = (env.get("HARNESS_PROFILE") or "").strip()
    if explicit:
        if explicit not in KNOWN_PROFILES:
            raise ProfileError(
                f"HARNESS_PROFILE={explicit!r} is not one of {', '.join(KNOWN_PROFILES)}. "
                "Run: scripts/use-profile.sh <local|hosted|watsonx>"
            )
        return explicit, False
    guess = infer_profile(env)
    if guess:
        log.warning("inferred profile %s from environment variables (set HARNESS_PROFILE to make it explicit)", guess)
        return guess, True
    raise ProfileError(
        f"No profile selected and none could be inferred. Available: {', '.join(KNOWN_PROFILES)}. "
        "Run: scripts/use-profile.sh <local|hosted|watsonx>"
    )


@dataclass(frozen=True)
class Settings:
    """Resolved configuration. ``env`` keeps the full mapping for provider-specific keys (e.g. WATSONX_*).

    ``agent_setting_config`` is empty when unset, so the scenario provider's default can apply (cuga_factory).
    """

    profile: str
    inferred: bool
    model_name: str
    agent_setting_config: str
    base_url: str
    api_key: str = field(repr=False)
    env: Mapping[str, str] = field(default_factory=dict, repr=False)

    def redacted(self) -> dict[str, str]:
        """Safe-to-print view: never includes the key or the raw environment."""
        return {
            "profile": self.profile,
            "inferred": str(self.inferred),
            "model_name": self.model_name,
            "agent_setting_config": self.agent_setting_config,
            "base_url": self.base_url,
            "api_key": "set" if self.api_key else "unset",
        }


def load_settings(
    env: Mapping[str, str] | None = None,
    env_file: str | os.PathLike | None = None,
    prefer_file: bool = False,
) -> Settings:
    """Build Settings. Real environment variables win over ``env_file`` unless ``prefer_file`` is set.

    ``prefer_file`` is for CLIs run right after ``use-profile.sh``: inside a container ``os.environ`` still holds the
    values from container creation, while ``.env`` has the new profile.
    """
    file_values = read_env_file(env_file) if env_file is not None else {}
    live = dict(os.environ if env is None else env)
    merged = {**live, **file_values} if prefer_file else {**file_values, **live}
    profile, inferred = load_profile(merged)
    return Settings(
        profile=profile,
        inferred=inferred,
        model_name=merged.get("MODEL_NAME", ""),
        agent_setting_config=merged.get("AGENT_SETTING_CONFIG", ""),
        base_url=merged.get("OPENAI_BASE_URL", ""),
        api_key=merged.get("OPENAI_API_KEY", ""),
        env=dict(merged),
    )
