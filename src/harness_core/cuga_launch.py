"""Start CUGA exactly like ``cuga start demo``, but serve it through ``harness_core.cuga_server`` (LLM backend selector).

``cuga start demo`` runs ``python -m uvicorn cuga.backend.server.main:app`` as a child process. This launcher changes
that one argument and nothing else, so registry start-up, environment setup and the readiness wait stay CUGA's own::

    uv run python -m harness_core.cuga_launch start demo

The child process must be able to import ``harness_core``; the project's ``src`` folder is added to ``PYTHONPATH``.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

CUGA_TARGET = "cuga.backend.server.main:app"
HARNESS_TARGET = "harness_core.cuga_server:app"
SRC_DIR = Path(__file__).resolve().parent.parent


def retarget(command: Sequence[str]) -> list[str]:
    """The command with the CUGA app target replaced; every other command is returned unchanged."""
    return [HARNESS_TARGET if part == CUGA_TARGET else part for part in command]


def with_src_on_path(environ: dict[str, str], src: Path = SRC_DIR) -> None:
    """Prepend ``src`` to ``PYTHONPATH`` (once), so the uvicorn child can import ``harness_core``."""
    parts = [p for p in environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if str(src) not in parts:
        environ["PYTHONPATH"] = os.pathsep.join([str(src), *parts])


def patch_runner(cli_main: Any) -> Callable[..., Any]:
    """Wrap ``cli_main.run_direct_service`` (looked up by name each time CUGA starts a service) and return the original."""
    original = cli_main.run_direct_service

    def run(service_name: str, command: list[str], *args: Any, **kwargs: Any) -> Any:
        return original(service_name, retarget(command), *args, **kwargs)

    cli_main.run_direct_service = run
    return original


def main(argv: Sequence[str] | None = None) -> None:
    from cuga.cli import app
    from cuga.cli import main as cli_main

    with_src_on_path(os.environ)
    patch_runner(cli_main)
    sys.argv = [sys.argv[0], *(sys.argv[1:] if argv is None else argv)]
    app()


if __name__ == "__main__":
    main()
