#!/usr/bin/env bash
# Run one pipeline job, unless a copy of it is already running.
#
#   deploy/run_job.sh <name> <script.py> [arguments...]
#
# Output goes to logs/<name>.log. Cron calls this every few minutes for the
# long-running workers, so a worker that stops is started again. The lock is
# held by the Python process itself, so even if this wrapper is killed, no
# second copy can start while the first is still running.
set -uo pipefail

if [ "$#" -lt 2 ]; then
    echo "usage: $0 <name> <script.py> [arguments...]" >&2
    exit 2
fi

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
name="$1"
shift
cd "$APP_DIR" || exit 1
mkdir -p logs run

python="$APP_DIR/.venv/bin/python"
if [ ! -x "$python" ]; then
    echo "$(date -Is) [scheduler] $name: $python not found; create the .venv first" >>"logs/$name.log"
    exit 1
fi

exec 9>"run/$name.lock"
if ! flock -n 9; then
    exit 0  # already running: nothing to do
fi

log="logs/$name.log"
echo "$(date -Is) [scheduler] starting $name: $*" >>"$log"
PYTHONUNBUFFERED=1 "$python" "$@" >>"$log" 2>&1
code=$?
echo "$(date -Is) [scheduler] $name stopped (exit code $code)" >>"$log"
exit "$code"
