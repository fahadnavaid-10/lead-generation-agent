#!/usr/bin/env bash
# Install, remove and check the pipeline's cron schedule.
#
#   deploy/scheduler.sh install    add or update the schedule in this user's crontab
#   deploy/scheduler.sh remove     take the schedule out (running jobs keep running)
#   deploy/scheduler.sh status     show which jobs are running, and their last log line
#   deploy/scheduler.sh stop       remove the schedule and stop every job
#
# Only the lines between the "leadgen scheduler" markers are touched; anything
# else in the crontab is kept.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BEGIN="# >>> leadgen scheduler >>>"
END="# <<< leadgen scheduler <<<"
JOBS="enrichment_worker serper_harvester system_heartbeat gemini_search_enricher fb_links fb_pages fb_apply health_check"

current_without_block() {
    # "crontab -l" fails when the user has no crontab yet; that just means it's empty.
    { crontab -l 2>/dev/null || true; } | awk -v b="$BEGIN" -v e="$END" '$0==b{skip=1} !skip{print} $0==e{skip=0}'
}

render() {
    sed "s|@APP_DIR@|$APP_DIR|g" "$1"
}

running() {  # true if the job's lock is held, i.e. it's running
    local lock="$APP_DIR/run/$1.lock"
    [ -e "$lock" ] && ! flock -n "$lock" true 2>/dev/null
}

case "${1:-}" in
    install)
        case "$APP_DIR" in *[[:space:]]*) echo "The project path must not contain spaces: $APP_DIR" >&2; exit 1;; esac
        for tool in flock logrotate crontab; do
            command -v "$tool" >/dev/null || { echo "Missing $tool. Install it first (e.g. apt install cron logrotate util-linux)." >&2; exit 1; }
        done
        [ -x "$APP_DIR/.venv/bin/python" ] || { echo "Create $APP_DIR/.venv first (see docs/FACEBOOK_SCRAPER_VPS.md)." >&2; exit 1; }
        mkdir -p "$APP_DIR/logs" "$APP_DIR/run"
        render "$APP_DIR/deploy/logrotate.template" >"$APP_DIR/run/logrotate.conf"
        chmod 644 "$APP_DIR/run/logrotate.conf"
        new_crontab=$(current_without_block; render "$APP_DIR/deploy/crontab.template")
        printf '%s\n' "$new_crontab" | crontab -
        crontab -l | grep -qF "$BEGIN" || { echo "The schedule did not save. Check 'crontab -l'." >&2; exit 1; }
        echo "Schedule installed for $APP_DIR. Workers start within 5 minutes."
        ;;
    remove)
        current_without_block | crontab -
        echo "Schedule removed. Jobs already running keep running; use 'stop' to end them."
        ;;
    stop)
        current_without_block | crontab -
        pkill -f "$APP_DIR/deploy/run_job.sh" 2>/dev/null || true
        for script in enrichment_worker google_serper_harvester system_heartbeat enrich_lead_gemini_search find_facebook_links enrich_facebook_pages health_check; do
            pkill -f "scripts/$script.py" 2>/dev/null || true
        done
        echo "Schedule removed and jobs stopped."
        ;;
    status)
        if crontab -l 2>/dev/null | grep -qF "$BEGIN"; then echo "Schedule: installed"; else echo "Schedule: NOT installed"; fi
        for job in $JOBS; do
            if running "$job"; then state="running"; else state="-"; fi
            last=$(tail -n 1 "$APP_DIR/logs/$job.log" 2>/dev/null | cut -c1-110 || true)
            printf '%-23s %-8s %s\n' "$job" "$state" "$last"
        done
        ;;
    *)
        sed -n '2,10p' "$0"
        exit 2
        ;;
esac
