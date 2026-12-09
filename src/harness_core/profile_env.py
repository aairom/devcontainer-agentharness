"""Scenario metadata and ``.env`` generation for ``scripts/use-profile.sh`` (stdlib only, runs before ``uv sync``).

The core reads scenario *files* (``scenario.toml``, ``.env.template``); it never imports the scenario packages.

Merge policy when writing ``.env`` (plan section 5):
- ``HARNESS_PROFILE`` always comes from the chosen profile.
- Re-running the same profile keeps every value the user already filled in.
- Switching profile resets only the backend-owned keys (URL, key, model, settings file) and keeps portable ones
  (ports, WATSONX_*, GROQ_*, Langfuse, GATEWAY_TOKEN, ...). The backend-owned values of the profile being left are
  saved in ``.env.saved-<profile>`` and restored when you come back.
- A real value is never replaced by a placeholder; a placeholder ``GATEWAY_TOKEN`` is replaced by a random one.
"""
from __future__ import annotations

import argparse
import os
import secrets
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .config import KNOWN_PROFILES, is_placeholder
from .io_utils import project_root

SHARED_TEMPLATE = "shared.env.template"
RESET_ON_SWITCH = frozenset({
    "AGENT_SETTING_CONFIG", "OPENAI_BASE_URL", "OPENAI_API_KEY", "LLM_BASE_URL", "MODEL_NAME",
})
FORCED_KEYS = frozenset({"HARNESS_PROFILE"})
SCENARIO_FIELDS = ("name", "title", "required_env", "optional_env", "default_agent_setting", "smoke_prompt", "notes")


class ScenarioError(RuntimeError):
    """A scenario folder is missing or malformed."""


@dataclass(frozen=True)
class Scenario:
    name: str
    title: str
    required_env: tuple[str, ...]
    optional_env: tuple[str, ...]
    default_agent_setting: str
    smoke_prompt: str
    notes: str
    path: Path

    @property
    def template_path(self) -> Path:
        return self.path / ".env.template"


def scenarios_dir(root: str | Path | None = None) -> Path:
    return (Path(root) if root is not None else project_root()) / "scenarios"


def list_scenarios(root: str | Path | None = None) -> list[str]:
    """Folder names under ``scenarios/`` that contain a ``scenario.toml``."""
    base = scenarios_dir(root)
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if (p / "scenario.toml").is_file())


def load_scenario(name: str, root: str | Path | None = None) -> Scenario:
    folder = scenarios_dir(root) / name
    toml_path = folder / "scenario.toml"
    if not toml_path.is_file():
        available = ", ".join(list_scenarios(root)) or "none"
        raise ScenarioError(f"scenario {name!r} not found (available: {available}); expected {toml_path}")
    try:
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ScenarioError(f"{toml_path}: invalid TOML: {exc}") from exc
    missing = [f for f in SCENARIO_FIELDS if f not in data]
    if missing:
        raise ScenarioError(f"{toml_path}: missing fields {missing}")
    return Scenario(
        name=str(data["name"]), title=str(data["title"]),
        required_env=tuple(data["required_env"]), optional_env=tuple(data["optional_env"]),
        default_agent_setting=str(data["default_agent_setting"]),
        smoke_prompt=str(data["smoke_prompt"]), notes=str(data["notes"]), path=folder,
    )


def parse_env_raw(text: str) -> dict[str, str]:
    """Active ``KEY=value`` pairs with the raw value kept (quotes included); the last assignment wins."""
    pairs: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            pairs[key.strip()] = value.strip()
    return pairs


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def render_env(
    profile: str,
    shared_text: str,
    template_text: str,
    current: dict[str, str],
    snapshot: dict[str, str] | None = None,
    token_factory=lambda: secrets.token_hex(32),
) -> str:
    """Build the new ``.env`` text. ``current`` and ``snapshot`` hold raw values (see ``parse_env_raw``)."""
    previous = _unquote(current.get("HARNESS_PROFILE", ""))
    same = previous == profile
    if same:
        existing = dict(current)
    else:
        existing = {k: v for k, v in (snapshot or {}).items() if k in RESET_ON_SWITCH}
        existing.update({k: v for k, v in current.items() if k not in RESET_ON_SWITCH})

    out: list[str] = []
    emitted: set[str] = set()
    for line in (shared_text.rstrip("\n") + "\n\n" + template_text.rstrip("\n") + "\n").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            emitted.add(key)
            if key == "GATEWAY_TOKEN":
                kept = existing.get(key, "")
                line = f"{key}={kept if not is_placeholder(_unquote(kept)) else token_factory()}"
            elif key not in FORCED_KEYS and key in existing and not is_placeholder(_unquote(existing[key])):
                line = f"{key}={existing[key]}"
        out.append(line)

    leftovers = [
        (k, v) for k, v in existing.items()
        if k not in emitted and k not in FORCED_KEYS and k not in RESET_ON_SWITCH and not is_placeholder(_unquote(v))
    ]
    if leftovers:
        out += ["", "# --- kept from the previous .env ---"] + [f"{k}={v}" for k, v in leftovers]
    return "\n".join(out) + "\n"


def use_profile(profile: str, root: str | Path | None = None, env_path: str | Path | None = None) -> Path:
    """Write ``.env`` for ``profile``; back up the old one; record ``.active-profile``. Returns the ``.env`` path."""
    base = Path(root) if root is not None else project_root()
    scenario = load_scenario(profile, base)
    env_file = Path(env_path) if env_path is not None else base / ".env"
    shared = (scenarios_dir(base) / SHARED_TEMPLATE).read_text(encoding="utf-8")
    template = scenario.template_path.read_text(encoding="utf-8")

    current: dict[str, str] = {}
    if env_file.is_file():
        old_text = env_file.read_text(encoding="utf-8")
        current = parse_env_raw(old_text)
        shutil.copyfile(env_file, env_file.with_name(env_file.name + ".bak"))
        previous = _unquote(current.get("HARNESS_PROFILE", ""))
        if previous in KNOWN_PROFILES and previous != profile:
            saved = env_file.with_name(f"{env_file.name}.saved-{previous}")
            saved.write_text(old_text, encoding="utf-8")
            os.chmod(saved, 0o600)

    snapshot_file = env_file.with_name(f"{env_file.name}.saved-{profile}")
    snapshot = parse_env_raw(snapshot_file.read_text(encoding="utf-8")) if snapshot_file.is_file() else None

    env_file.write_text(render_env(profile, shared, template, current, snapshot), encoding="utf-8")
    os.chmod(env_file, 0o600)
    (base / ".active-profile").write_text(profile + "\n", encoding="utf-8")
    return env_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="harness_core.profile_env", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    use = sub.add_parser("use", help="write .env for a profile")
    use.add_argument("profile")
    sub.add_parser("list", help="list available profiles")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        for name in list_scenarios():
            sc = load_scenario(name)
            print(f"{name:8} {sc.title}")
        return 0
    try:
        path = use_profile(args.profile)
    except ScenarioError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"profile {args.profile!r} written to {path} (previous file saved as {path.name}.bak)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
