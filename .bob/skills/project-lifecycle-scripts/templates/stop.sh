#!/usr/bin/env bash
# Gracefully stop the application started by start.sh (SIGTERM, then SIGKILL after a timeout).
#
# Targets are found two ways, so nothing is left behind even when the launcher is already gone:
#   1. the pid in .run/app.pid and all of its descendants;
#   2. by name: any process started from THIS project's .venv/bin that runs "uvicorn cuga.backend",
#      "uvicorn harness_core." (selector wrapper), "/cuga start" or "harness_core.cuga_launch" (and their descendants). The launcher spawns the servers as children; if it dies first they are re-parented
#      to init (PPID 1) and a pid or parent-pid lookup no longer reaches them.
# Exit codes: 0 = nothing is running any more, 1 = some process survived SIGKILL.
set -euo pipefail
ROOT_L="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT_P="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
PID_FILE="$ROOT_L/.run/app.pid"
TIMEOUT="${STOP_TIMEOUT:-15}"

# The pid file is trusted only if that pid is alive, its working directory is this project (start.sh does
# `cd "$ROOT"`) AND it started no later than the pid file was written. A pid recycled by an unrelated process
# always starts after the file, so a stale pid file can never make this script kill someone else's process.
SEED=""
if [ -f "$PID_FILE" ]; then
  cand="$(tr -dc '0-9' <"$PID_FILE")"
  if [ -n "$cand" ] && kill -0 "$cand" 2>/dev/null; then
    cwd="$(lsof -a -p "$cand" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
    [ -z "$cwd" ] && cwd="$(readlink "/proc/$cand/cwd" 2>/dev/null || true)"
    written="$(stat -c %Y "$PID_FILE" 2>/dev/null || stat -f %m "$PID_FILE" 2>/dev/null || echo 0)"  # GNU first: on Linux "stat -f" means filesystem status and succeeds with a report
    age="$(ps -o etime= -p "$cand" | tr -d ' ' | awk -F'[-:]' '{ s = 0; for (i = 1; i <= NF; i++) s = s * 60 + $i
      if (NF == 4) s = $1 * 86400 + $2 * 3600 + $3 * 60 + $4; print s }')"
    started=$(( $(date +%s) - ${age:-0} ))
    if { [ "$cwd" = "$ROOT_L" ] || [ "$cwd" = "$ROOT_P" ]; } && [ "$started" -le $(( written + 2 )) ]; then SEED="$cand"; fi
  fi
fi

# Prints the pid of every process to stop, one per line (empty when nothing is running).
targets() {
  # -ww: no width limit. Without it procps cuts long command lines, so a deep temp path hides the match.
  ps -Aww -o pid=,ppid=,command= | awk -v self="$$" -v seed="$SEED" -v l="$ROOT_L" -v p="$ROOT_P" '
    {
      id = $1; parent[id] = $2
      sub(/^ *[0-9]+ +[0-9]+ +/, ""); cmd[id] = $0; order[++n] = id
    }
    END {
      if (seed != "") hit[seed] = 1
      for (i = 1; i <= n; i++) {
        id = order[i]; c = cmd[id]
        if ((index(c, l "/.venv/bin/") || index(c, p "/.venv/bin/")) && (index(c, "uvicorn cuga.backend") || index(c, "uvicorn harness_core.") || index(c, "/cuga start") || index(c, "harness_core.cuga_launch")))
          hit[id] = 1
      }
      do {
        grew = 0
        for (i = 1; i <= n; i++) { id = order[i]; if (!hit[id] && hit[parent[id]]) { hit[id] = 1; grew = 1 } }
      } while (grew)
      for (i = 1; i <= n; i++) { id = order[i]; if (hit[id] && id != self) print id }
    }'
}

PIDS="$(targets)"
if [ -z "$PIDS" ]; then
  rm -f "$PID_FILE"
  echo "Not running"
  exit 0
fi

# shellcheck disable=SC2086  # word splitting of the pid list is intended
kill -TERM $PIDS 2>/dev/null || true
for _ in $(seq 1 $((TIMEOUT * 4))); do
  PIDS="$(targets)"
  [ -z "$PIDS" ] && { rm -f "$PID_FILE"; echo "Application stopped"; exit 0; }
  sleep 0.25
done

echo "Graceful stop timed out after ${TIMEOUT}s; forcing"
# shellcheck disable=SC2086
kill -KILL $PIDS 2>/dev/null || true
sleep 1
PIDS="$(targets)"
if [ -n "$PIDS" ]; then
  echo "ERROR: could not stop pid(s): $(echo $PIDS)" >&2
  exit 1
fi
rm -f "$PID_FILE"
echo "Application killed"
