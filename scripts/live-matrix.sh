#!/usr/bin/env bash
# Run the live (real model) checks for the active profile and save the result to output/.
#   scripts/live-matrix.sh              core labs 0-3 plus this profile's scenario lab
#   scripts/live-matrix.sh --all        also Labs 4 and 6 (slower; Lab 5 needs scripts/a2a.sh start, run it by hand)
#   scripts/live-matrix.sh --dry-run    print what would run, run nothing
# Exit code is pytest's: 0 only when every selected live test passed.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

ALL=0; DRY=0
for arg in "$@"; do
  case "$arg" in
    --all) ALL=1 ;;
    --dry-run) DRY=1 ;;
    *) echo "Usage: scripts/live-matrix.sh [--all] [--dry-run]" >&2; exit 2 ;;
  esac
done

PROFILE=$(grep -E '^HARNESS_PROFILE=' .env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"' " || true)
case "${PROFILE:-}" in
  local) SCENARIO="labs/scenario-labs/A1-airgap-drill" ;;
  hosted) SCENARIO="labs/scenario-labs/B1-cost-lens" ;;
  watsonx) SCENARIO="labs/scenario-labs/C1-governed-agent" ;;
  *) echo "ERROR: HARNESS_PROFILE in .env is '${PROFILE:-unset}'. Run scripts/use-profile.sh <local|hosted|watsonx>." >&2; exit 2 ;;
esac

TARGETS=(labs/00-hello-harness labs/01-hello-agent labs/02-policies labs/03-observability "$SCENARIO")
if [ "$ALL" -eq 1 ]; then TARGETS+=(labs/04-supervisor labs/06-stretch-knowledge); fi

echo "Profile: $PROFILE"
printf 'Live targets:\n'; printf '  %s\n' "${TARGETS[@]}"
if [ "$DRY" -eq 1 ]; then exit 0; fi
if [ ! -x .venv/bin/python ]; then echo "ERROR: .venv is missing. Run: uv sync --frozen --group dev" >&2; exit 2; fi

mkdir -p output
STAMP=$(date +%Y%m%d_%H%M%S)
OUT="output/${STAMP}_live_matrix_${PROFILE}.txt"
set +e
.venv/bin/python -m pytest -m live -rA -p no:cacheprovider "${TARGETS[@]}" 2>&1 | tee "$OUT" | grep -E '^(PASSED|FAILED|ERROR|SKIPPED) |^=+ .* in [0-9.]+s'
CODE=${PIPESTATUS[0]}
set -e
echo "Profile $PROFILE, pytest exit code $CODE. Full log: $OUT"
exit "$CODE"
