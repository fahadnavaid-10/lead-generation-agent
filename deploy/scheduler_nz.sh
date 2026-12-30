#!/usr/bin/env bash
# Install, remove and check the parallel NZ harvester cron schedule.
#
#   deploy/scheduler_nz.sh install    add or update ONLY the NZ harvester block in crontab
#   deploy/scheduler_nz.sh remove     take ONLY the NZ block out (running job keeps running)
#   deploy/scheduler_nz.sh status     show whether the NZ harvester is running and its last log line
#   deploy/scheduler_nz.sh stop       remove the NZ block and stop ONLY the NZ harvester
#
# Leaves the Australian "leadgen scheduler" block and AU workers completely untouched.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BEGIN="# >>> leadgen nz scheduler >>>"
END="# <<< leadgen nz scheduler <<<"
JOB="serper_harvester_nz"

current_without_block() {
    { crontab -l 2>/dev/null || true; } | awk -v b="$BEGIN" -v e="$END" '$0==b{skip=1} !skip{print} $0==e{skip=0}'
}

running() {
    local lock="$APP_DIR/run/$1.lock"
    [ -e "$lock" ] && ! flock -n "$lock" true 2>/dev/null
}

nz_block() {
    cat <<EOF
$BEGIN
SHELL=/bin/bash
PATH=/usr/local/bin:/usr/bin:/bin
MAILTO=""

@reboot     sleep 75 && /bin/bash $APP_DIR/deploy/run_job.sh $JOB scripts/google_serper_harvester_nz.py
*/5 * * * * /bin/bash $APP_DIR/deploy/run_job.sh $JOB scripts/google_serper_harvester_nz.py
$END
EOF
}

case "${1:-}" in
    install)
        case "$APP_DIR" in *[[:space:]]*) echo "The project path must not contain spaces: $APP_DIR" >&2; exit 1;; esac
        for tool in flock crontab; do
            command -v "$tool" >/dev/null || { echo "Missing $tool. Install it first." >&2; exit 1; }
        done
        [ -x "$APP_DIR/.venv/bin/python" ] || { echo "Create $APP_DIR/.venv first." >&2; exit 1; }
        mkdir -p "$APP_DIR/logs" "$APP_DIR/run"
        new_crontab=$(current_without_block; nz_block)
        printf '%s\n' "$new_crontab" | crontab -
        crontab -l | grep -qF "$BEGIN" || { echo "The NZ schedule did not save. Check 'crontab -l'." >&2; exit 1; }
        echo "NZ harvester schedule installed for $APP_DIR. AU scheduler was NOT modified."
        ;;
    remove)
        current_without_block | crontab -
        echo "NZ schedule removed. Running NZ harvester keeps running; use 'stop' to end it."
        ;;
    stop)
        current_without_block | crontab -
        pkill -f "scripts/google_serper_harvester_nz.py" 2>/dev/null || true
        echo "NZ schedule removed and NZ harvester stopped. AU workers untouched."
        ;;
    status)
        if crontab -l 2>/dev/null | grep -qF "$BEGIN"; then echo "NZ Schedule: installed"; else echo "NZ Schedule: NOT installed"; fi
        if running "$JOB"; then state="running"; else state="-"; fi
        last=$(tail -n 1 "$APP_DIR/logs/$JOB.log" 2>/dev/null | cut -c1-110 || true)
        printf '%-23s %-8s %s\n' "$JOB" "$state" "$last"
        ;;
    *)
        sed -n '2,9p' "$0"
        exit 2
        ;;
esac
