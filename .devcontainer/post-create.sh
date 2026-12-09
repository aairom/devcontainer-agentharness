#!/usr/bin/env bash
# Runs once after the dev container is created (postCreateCommand). Safe to re-run.
# - ensures .env exists, syncs the Python environment with uv, applies the default profile if the helper exists.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  echo "created .env from .env.example (edit it; it is git-ignored)"
fi

# The venv is a named volume; fix ownership defensively if the runtime created it as root.
if [ ! -w .venv ]; then
  echo "ERROR: /workspace/.venv is not writable by $(id -un). Remove the volume and rebuild:" >&2
  echo "       podman volume rm agent-harness-venv   (or: docker volume rm agent-harness-venv)" >&2
  exit 1
fi

# --frozen: install exactly what uv.lock says (reproducible); --group dev: pytest and ruff.
uv sync --frozen --group dev

# First creation only: record the active profile (keeps values already in .env; no model call).
if [ -x scripts/use-profile.sh ] && [ ! -f .active-profile ]; then
  scripts/use-profile.sh "${HARNESS_PROFILE:-local}" --no-smoke
fi

echo "dev container ready: python $(.venv/bin/python --version 2>&1 | cut -d' ' -f2), uv $(uv --version | cut -d' ' -f2)"
