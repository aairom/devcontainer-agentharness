#!/usr/bin/env bash
# Run one lab: scripts/run-lab.sh <number|folder-name> [lab arguments...]
# Examples: scripts/run-lab.sh 1      scripts/run-lab.sh 02-policies --deny
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ $# -lt 1 ]; then
  echo "Usage: scripts/run-lab.sh <number|folder-name> [lab arguments...]" >&2
  ls -1 labs | grep -E '^[0-9]' | sed 's/^/  /' >&2
  exit 2
fi
if [ ! -x .venv/bin/python ]; then
  echo "ERROR: .venv is missing. Run: uv sync --frozen --group dev" >&2; exit 2
fi

WANT="$1"; shift
# A bare number matches the folder prefix ("1" or "01" -> labs/01-hello-agent); a name matches exactly.
if [[ "$WANT" =~ ^[0-9]+$ ]]; then
  DIR=$(find labs -mindepth 1 -maxdepth 1 -type d -name "$(printf '%02d' "$((10#$WANT))")-*" | head -1)
else
  DIR="labs/${WANT#labs/}"
fi
if [ -z "${DIR:-}" ] || [ ! -f "$DIR/lab.py" ]; then
  echo "ERROR: no runnable lab '$WANT' (looked for $DIR/lab.py)." >&2; exit 2
fi
PYTHONPATH="src:." exec .venv/bin/python "$DIR/lab.py" "$@"
