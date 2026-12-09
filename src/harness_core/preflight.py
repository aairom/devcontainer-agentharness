"""Shared preflight: required variables, DNS/TCP reachability, then the scenario provider's own checks."""
from __future__ import annotations

import socket
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .backend import BackendProvider, ProviderNotFound, load_provider
from .config import Settings, env_value, in_container, is_placeholder
from .profile_env import ScenarioError, load_scenario

WARNING_PREFIX = "warning:"


@dataclass
class PreflightReport:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def format(self) -> str:
        lines = [f"[problem] {p}" for p in self.problems] + [f"[note] {n}" for n in self.notes]
        return "\n".join(lines) if lines else "preflight ok"


def required_variables(settings: Settings, root: str | Path | None = None) -> list[str]:
    """``required_env`` from the profile's ``scenario.toml`` (single source of truth).

    Falls back to the OpenAI-style trio when the scenario folder is unavailable.
    """
    try:
        return list(load_scenario(settings.profile, root).required_env)
    except ScenarioError:
        return ["OPENAI_BASE_URL", "OPENAI_API_KEY", "MODEL_NAME"]


def network_target(settings: Settings) -> str:
    """URL to probe: the OpenAI-compatible base URL, or the watsonx endpoint."""
    return settings.base_url or settings.env.get("WATSONX_URL", "")


def check_variables(settings: Settings, root: str | Path | None = None) -> list[str]:
    problems = []
    for name in required_variables(settings, root):
        value = env_value(settings.env, name)
        if not value:
            problems.append(f"{name} is not set. Run scripts/use-profile.sh {settings.profile} and fill it in .env.")
        elif is_placeholder(value):
            problems.append(f"{name} still holds a placeholder value; edit .env.")
    return problems


def check_tcp(url: str, timeout: float = 3.0) -> str | None:
    """Resolve and connect to the URL's host:port. Returns a problem text, or None when reachable."""
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        return f"base URL {url!r} has no host."
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        return f"cannot resolve host {host!r}: {exc}. Inside a container 'localhost' is the container itself."
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return None
    except OSError as exc:
        hint = ""
        if in_container() and host in ("localhost", "127.0.0.1", "::1"):
            hint = " Inside a container 'localhost' is the container itself; use host.containers.internal or host.docker.internal."
        return (
            f"cannot connect to {host}:{port}: {exc}. Is the server running and bound to a reachable interface?{hint}"
        )


def run_preflight(
    settings: Settings,
    provider: BackendProvider | None = None,
    check_network: bool = True,
) -> PreflightReport:
    """Variables first, then TCP, then provider checks. Stops early so the first problem is the root cause."""
    report = PreflightReport()
    if settings.inferred:
        report.notes.append(f"profile {settings.profile!r} was inferred; set HARNESS_PROFILE to make it explicit.")
    report.problems.extend(check_variables(settings))
    if report.problems:
        return report

    target = network_target(settings)
    if check_network and target:
        problem = check_tcp(target)
        if problem:
            report.problems.append(problem)
            return report

    if provider is None:
        try:
            provider = load_provider(settings.profile)
        except ProviderNotFound as exc:
            report.problems.append(str(exc))
            return report
    for item in provider.check(settings):
        (report.notes if item.lower().startswith(WARNING_PREFIX) else report.problems).append(item)
    return report
