"""
Pipeline health check, run every 15 minutes by the cron scheduler.

Checks that the workers are alive, records a 'cron_scheduler' heartbeat for the
dashboard, and emails ALERT_EMAIL_TO (using the SMTP_* settings in .env) when
something needs attention. The same problem is emailed at most every 6 hours.

    python scripts/health_check.py            # check, record heartbeat, email if needed
    python scripts/health_check.py --dry-run  # check and print only
"""

import argparse
import json
import os
import shutil
import smtplib
import socket
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
import pg8000.native

STATE_FILE = ROOT / "run" / "health_state.json"
REPEAT_ALERT_AFTER = timedelta(hours=6)
MIN_FREE_DISK_GB = 2.0
# How long each worker may be quiet before it counts as stopped
ENRICHMENT_MAX_SILENCE = timedelta(minutes=15)
SNAPSHOT_MAX_SILENCE = timedelta(minutes=10)


def connect() -> pg8000.native.Connection:
    parsed = urllib.parse.urlparse(os.environ["DATABASE_URL"])
    return pg8000.native.Connection(
        user=parsed.username, password=parsed.password, host=parsed.hostname,
        port=parsed.port or 5432, database=parsed.path[1:], ssl_context=True, timeout=30,
    )


def read_facts(pg) -> Dict[str, Any]:
    beats = {name: (status, seen) for name, status, seen in pg.run(
        "SELECT worker_name, status, last_heartbeat FROM worker_heartbeats;")}
    snapshot = pg.run("SELECT max(snapshot_time) FROM stats_snapshot;")[0][0]
    pending = pg.run("SELECT count(*) FROM job_queue WHERE status = 'pending';")[0][0]
    return {"heartbeats": beats, "last_snapshot": snapshot, "pending_jobs": pending}


def facebook_pause() -> Optional[datetime]:
    try:
        from scripts.enrich_facebook_pages import RESULTS_FILE, paused_until, read_jsonl
        return paused_until(read_jsonl(RESULTS_FILE))
    except Exception:
        return None


def evaluate(facts: Dict[str, Any], now: datetime, free_disk_gb: float,
             fb_paused_until: Optional[datetime]) -> Tuple[List[str], List[str]]:
    """Returns (problems that need action, notes)."""
    problems, notes = [], []

    def age(seen: Optional[datetime]) -> Optional[timedelta]:
        return now - seen if seen else None

    def ago(span: timedelta) -> str:
        minutes = int(span.total_seconds() // 60)
        if minutes < 120:
            return f"{minutes} minutes ago"
        return f"{minutes // 60} hours ago" if minutes < 48 * 60 else f"{minutes // 1440} days ago"

    status, seen = facts["heartbeats"].get("enrichment_worker", (None, None))
    quiet = age(seen)
    if quiet is None or quiet > ENRICHMENT_MAX_SILENCE:
        when = ago(quiet) if quiet else "never"
        problems.append(f"Enrichment worker has stopped: last heartbeat {when}.")

    quiet = age(facts["last_snapshot"])
    if quiet is None or quiet > SNAPSHOT_MAX_SILENCE:
        problems.append("System heartbeat has stopped: no stats snapshot in the last 10 minutes.")

    status, _ = facts["heartbeats"].get("serper_harvester", (None, None))
    if status == "CREDITS_EXHAUSTED":
        problems.append("Serper harvester is out of credits: no new leads are being added. Add a key to SERPER_API_KEY in .env.")

    if free_disk_gb < MIN_FREE_DISK_GB:
        problems.append(f"Low disk space: {free_disk_gb:.1f} GB free.")

    if fb_paused_until:
        notes.append(f"Facebook scraper is paused after a block until {fb_paused_until:%Y-%m-%d %H:%M} UTC.")
    notes.append(f"{facts['pending_jobs']} enrichment jobs waiting.")
    return problems, notes


def should_alert(problems: List[str], state: Dict[str, Any], now: datetime) -> bool:
    """Alert on a new set of problems, or every 6 hours while they last."""
    if not problems:
        return False
    if sorted(problems) != state.get("problems"):
        return True
    last = state.get("alerted_at")
    return not last or now - datetime.fromisoformat(last) >= REPEAT_ALERT_AFTER


def send_email(subject: str, body: str) -> bool:
    to, host = os.getenv("ALERT_EMAIL_TO"), os.getenv("SMTP_HOST")
    if not (to and host):
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    user, password = os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", "")
    msg = MIMEText(body)
    msg["Subject"], msg["To"] = subject, to
    msg["From"] = os.getenv("ALERT_EMAIL_FROM", user or "alerts@leads.internal")
    smtp = smtplib.SMTP_SSL(host, port, timeout=20) if port == 465 else smtplib.SMTP(host, port, timeout=20)
    with smtp as server:
        if port != 465:
            server.starttls()
        if user and password:
            server.login(user, password)
        server.send_message(msg)
    return True


def record_heartbeat(pg, problems: List[str], notes: List[str]) -> None:
    details = json.dumps({"hostname": socket.gethostname(), "problems": problems, "notes": notes})
    pg.run(
        """INSERT INTO worker_heartbeats (worker_name, worker_id, status, last_heartbeat, details)
           VALUES ('cron_scheduler', :host, :status, CURRENT_TIMESTAMP, CAST(:details AS jsonb))
           ON CONFLICT (worker_name) DO UPDATE SET
               worker_id = EXCLUDED.worker_id, status = EXCLUDED.status,
               last_heartbeat = CURRENT_TIMESTAMP, details = EXCLUDED.details;""",
        host=socket.gethostname(), status="degraded" if problems else "running", details=details,
    )


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Don't record a heartbeat or send email")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M:%S UTC")
    pg = None
    try:
        pg = connect()
        facts = read_facts(pg)
        problems, notes = evaluate(facts, now, shutil.disk_usage(ROOT).free / 1e9, facebook_pause())
    except Exception as exc:
        facts, problems, notes = None, [f"Cannot read the database: {type(exc).__name__}: {exc}"[:300]], []

    print(f"{stamp} health: {'PROBLEMS' if problems else 'OK'}")
    for line in problems:
        print(f"  ! {line}")
    for line in notes:
        print(f"  - {line}")
    if args.dry_run:
        return 1 if problems else 0

    if pg and facts is not None:
        try:
            record_heartbeat(pg, problems, notes)
        except Exception as exc:
            print(f"  (could not record heartbeat: {exc})")
    if pg:
        pg.close()

    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if should_alert(problems, state, now):
        body = "\n".join([f"Checked at {stamp} on {socket.gethostname()}.", "", *[f"- {p}" for p in problems],
                          "", "Check with: deploy/scheduler.sh status"])
        try:
            sent = send_email(f"[AU Leads] {len(problems)} pipeline problem(s)", body)
            print("  alert email sent" if sent else "  (no alert sent: set ALERT_EMAIL_TO and SMTP_HOST in .env)")
            state = {"problems": sorted(problems), "alerted_at": now.isoformat()}
        except Exception as exc:
            print(f"  (alert email failed: {exc})")
    elif not problems and state.get("problems"):
        try:
            send_email("[AU Leads] Pipeline back to normal", f"All checks passed at {stamp}.")
        except Exception:
            pass
        state = {}
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
