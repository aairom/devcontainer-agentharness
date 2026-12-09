#!/usr/bin/env bash
# Check the active scenario end to end: required variables, reachability, then one real model call.
# Reads .env, so it reflects the profile written by scripts/use-profile.sh. Exit 0 = ready.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -x .venv/bin/python ]; then
  echo "ERROR: .venv is missing. Run: uv sync --frozen --group dev" >&2; exit 2
fi
PYTHONPATH="src:." exec .venv/bin/python -m harness_core.smoke "$@"
