#!/usr/bin/env bash
# Select the LLM scenario: writes .env from scenarios/shared.env.template + scenarios/<profile>/.env.template,
# keeps values you already filled in, then runs the smoke test (skip with --no-smoke).
#   scripts/use-profile.sh <local|hosted|watsonx> [--no-smoke]
#   scripts/use-profile.sh --list
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PROFILE="" SMOKE=1
for arg in "$@"; do
  case "$arg" in
    --no-smoke) SMOKE=0 ;;
    --list)     PYTHONPATH=src exec "${PYTHON:-python3}" -m harness_core.profile_env list ;;
    -h|--help)  sed -n '2,5p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*)         echo "ERROR: unknown option $arg" >&2; exit 2 ;;
    *)          PROFILE="$arg" ;;
  esac
done
if [ -z "$PROFILE" ]; then
  echo "usage: scripts/use-profile.sh <local|hosted|watsonx> [--no-smoke]" >&2; exit 2
fi

# Prefer the project venv; fall back to system python3 (profile_env is stdlib only).
PY="python3"; [ -x .venv/bin/python ] && PY=".venv/bin/python"
PYTHONPATH=src "$PY" -m harness_core.profile_env use "$PROFILE"

echo "Next: edit .env (model name, keys) and run scripts/smoke_llm.sh"
if [ "$SMOKE" = 1 ]; then
  scripts/smoke_llm.sh || echo "Smoke test failed. Fix .env and re-run scripts/smoke_llm.sh (the profile itself is set)." >&2
fi
