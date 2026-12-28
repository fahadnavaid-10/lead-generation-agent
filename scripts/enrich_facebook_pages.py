"""
Fill missing mobiles and emails on existing leads from their public Facebook page.

Two separate steps, so results can be reviewed before the database changes:

    # 1. Read pages into data/fb_page_results.jsonl (the database is only read)
    python scripts/enrich_facebook_pages.py scrape --limit 20

    # 2. Preview, then write, the verified contacts
    python scripts/enrich_facebook_pages.py apply
    python scripts/enrich_facebook_pages.py apply --write

`scrape` resumes where it stopped. `apply --write` never replaces a mobile or an
email, but a new mobile does replace a landline. Previous values are recorded in data/fb_page_changes.jsonl.
"""

import argparse
import json
import logging
import os
import subprocess
import sys
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.collectors.facebook_page_scraper import (
    DEFAULT_LOGIN_WALL_COOLDOWN_SEC,
    FacebookPageScraper,
    is_low_priority_fb_url,
    match_page_to_lead,
    normalize_facebook_url,
)
from app.export import is_suppressed, load_suppression_set
from app.scoring import calculate_lead_score
from app.verify.email_verify import verify_email_status
from app.verify.phone_verify import is_au_mobile
from scripts.enrich_facebook_serper import get_pg_connection, sql_literal

logger = logging.getLogger("FacebookPages")

RESULTS_FILE = ROOT / "data" / "fb_page_results.jsonl"
CHANGES_FILE = ROOT / "data" / "fb_page_changes.jsonl"
SOURCE = "facebook_page"
MAX_CONSECUTIVE_FAILURES = 3
RETRYABLE = {"blocked", "login_wall", "error"}
MAX_ATTEMPTS = 3
BLOCK_PAUSE = timedelta(hours=24)
PAGE_TIMEOUT_SEC = 120
STUCK_EXIT_CODE = 3
MAX_RESTARTS = 5
TIER_RANK = {"Low": 0, "Standard": 1, "Premium B": 2, "Premium A": 3}

FB_URL_SQL = "COALESCE(NULLIF(TRIM(facebook_url), ''), social_links->>'facebook')"
LEAD_COLUMNS = [
    "id", "business_name", "trade", "suburb", "state", "phone_e164", "has_mobile",
    "email_published", "email_status", "website", "website_live", "abn", "abn_status",
    "owner_verified", "score", "tier",
]


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def run_with_restarts(script: str, args: List[str], limit: int, progress_file: Path) -> int:
    """Run the job in a child process, starting it again if it had to stop because it got stuck."""
    target = len(read_jsonl(progress_file)) + limit
    code = 0
    for _ in range(MAX_RESTARTS + 1):
        remaining = target - len(read_jsonl(progress_file))
        if remaining <= 0:
            break
        code = subprocess.call([sys.executable, script, *args, "--limit", str(remaining), "--no-restart"])
        if code != STUCK_EXIT_CODE:
            break
        logger.warning("The job got stuck and was stopped. Starting it again.")
    return code


def latest_results() -> Dict[int, Dict[str, Any]]:
    return {r["lead_id"]: r for r in read_jsonl(RESULTS_FILE)}


def lead_priority_key(lead: Dict[str, Any]) -> tuple:
    """Prioritize missing both mobile+email, then missing email, then missing mobile only; clean page slugs first."""
    no_mobile = not lead.get("has_mobile")
    no_email = blank(lead.get("email_published"))
    gap_rank = 0 if (no_mobile and no_email) else (1 if no_email else 2)
    url_rank = 1 if is_low_priority_fb_url(lead.get("facebook_url")) else 0
    return (gap_rank, url_rank, int(lead["id"]))


def pending(targets: List[Dict[str, Any]], history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Unchecked leads first, ordered by highest contact gap and cleanest Facebook URL."""
    finished = {r["lead_id"] for r in history if r["status"] not in RETRYABLE}
    # Being blocked says nothing about the lead itself, so it doesn't use up an attempt.
    failed = Counter(r["lead_id"] for r in history if r["status"] in RETRYABLE - {"blocked"})
    todo = [t for t in targets if t["id"] not in finished and failed[t["id"]] < MAX_ATTEMPTS]
    return sorted(todo, key=lambda t: (failed[t["id"]], *lead_priority_key(t)))


def paused_until(history: List[Dict[str, Any]]) -> Optional[datetime]:
    """When Facebook last blocked us, wait a day before opening another page."""
    blocked = [datetime.fromisoformat(r["checked_at"]) for r in history if r["status"] == "blocked"]
    if blocked and max(blocked) + BLOCK_PAUSE > datetime.now(timezone.utc):
        return max(blocked) + BLOCK_PAUSE
    return None


def blank(value: Optional[str]) -> bool:
    return not (value and value.strip())


def load_targets() -> List[Dict[str, Any]]:
    pg = get_pg_connection()
    try:
        rows = pg.run(f"""
            SELECT {', '.join(LEAD_COLUMNS)}, {FB_URL_SQL}
            FROM businesses
            WHERE {FB_URL_SQL} ILIKE '%facebook.com%'
              AND (COALESCE(has_mobile, FALSE) = FALSE OR COALESCE(TRIM(email_published), '') = '')
            ORDER BY
              CASE
                WHEN COALESCE(has_mobile, FALSE) = FALSE AND COALESCE(TRIM(email_published), '') = '' THEN 0
                WHEN COALESCE(TRIM(email_published), '') = '' THEN 1
                ELSE 2
              END,
              id;
        """)
    finally:
        pg.close()
    return [dict(zip(LEAD_COLUMNS + ["facebook_url"], r)) for r in rows]


def load_suppressions(pg) -> set:
    suppressed = load_suppression_set(str(ROOT / "data" / "suppression.txt"))
    for (identifier,) in pg.run("SELECT identifier FROM suppression;"):
        if identifier:
            suppressed.add(identifier.strip().lower())
    return suppressed


def pick_contacts(lead: Dict[str, Any], page: Dict[str, Any], suppressed: set) -> Dict[str, Optional[str]]:
    """Choose contacts that fill a gap on the lead. Never replaces a mobile or an email."""
    nothing: Dict[str, Optional[str]] = {"mobile": None, "email": None, "email_status": None}
    if is_suppressed(
        {"email_published": lead["email_published"], "website": lead["website"], "phone": lead["phone_e164"]},
        suppressed,
    )[0]:
        return nothing

    picked = dict(nothing)
    if not lead["has_mobile"]:
        picked["mobile"] = next(
            (p for p in page.get("phones", []) if is_au_mobile(p) and not is_suppressed({"phone": p}, suppressed)[0]),
            None,
        )
    if blank(lead["email_published"]):
        for email in page.get("emails", []):
            if is_suppressed({"email_published": email, "website": email.split("@")[1]}, suppressed)[0]:
                continue
            status, _ = verify_email_status(email)
            if status in ("valid", "risky"):
                picked.update(email=email, email_status=status)
                break
    return picked


def rescore(lead: Dict[str, Any], mobile: Optional[str], email: Optional[str], email_status: Optional[str]):
    """Re-score with the new contacts. Scores and tiers only ever go up here."""
    old_status = (lead["email_status"] or "").lower()
    score, tier, _ = calculate_lead_score({
        "phone_e164": mobile or lead["phone_e164"],
        "email_published": email or lead["email_published"],
        "email_status": email_status or ("valid" if old_status.startswith("valid") else old_status),
        "website": lead["website"],
        "website_live": bool(lead["website_live"]),
        "abn": lead["abn"],
        "abn_status": lead["abn_status"],
    })
    if tier == "Premium B" and lead["owner_verified"]:
        tier = "Premium A"  # owner was verified earlier; see the tier rules in app/scoring.py
    old_tier = lead["tier"] or "Low"
    if TIER_RANK.get(old_tier, 0) > TIER_RANK[tier]:
        tier = old_tier
    return max(score, lead["score"] or 0), tier


def stop_stuck_page(lead_id: int, url: str) -> None:
    """A frozen browser cannot be interrupted, so record the failure and end the process."""
    append_jsonl(RESULTS_FILE, {
        "lead_id": lead_id, "url": url, "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": "error", "error": "page got stuck",
    })
    logger.error("#%s got stuck on %s.", lead_id, url)
    logging.shutdown()
    os._exit(STUCK_EXIT_CODE)


def scrape(limit: int, delay: float, headed: bool) -> Counter:
    history = read_jsonl(RESULTS_FILE)
    stats: Counter = Counter()
    resume_at = paused_until(history)
    if resume_at:
        logger.error("Facebook blocked us recently. Not running again before %s.", resume_at.isoformat(timespec="minutes"))
        return stats
    targets = pending(load_targets(), history)
    logger.info("%d leads left to check; processing up to %d.", len(targets), limit)
    if not targets:
        return stats

    page_cache: Dict[str, Dict[str, Any]] = {}
    failures = 0
    with FacebookPageScraper(delay_sec=delay, headless=not headed) as scraper:
        for n, lead in enumerate(targets[:limit], 1):
            url = normalize_facebook_url(lead["facebook_url"])
            if not url:
                page: Dict[str, Any] = {"status": "unsupported_url"}
            elif url.lower() in page_cache:
                page = page_cache[url.lower()]
            else:
                watchdog = threading.Timer(
                    delay + DEFAULT_LOGIN_WALL_COOLDOWN_SEC + PAGE_TIMEOUT_SEC,
                    stop_stuck_page,
                    (lead["id"], url),
                )
                watchdog.daemon = True
                watchdog.start()
                try:
                    page = scraper.fetch(url)
                finally:
                    watchdog.cancel()
                page_cache[url.lower()] = page
                failures = failures + 1 if page["status"] in RETRYABLE else 0

            result = {
                "lead_id": lead["id"], "url": url or lead["facebook_url"],
                "checked_at": datetime.now(timezone.utc).isoformat(), **page,
            }
            if page["status"] == "ok":
                matched, reason = match_page_to_lead({**lead, "phone": lead["phone_e164"]}, page)
                result.update(status="matched" if matched else "rejected", reason=reason)
                if not matched:  # don't retain another business's contact details
                    for key in ("phones", "emails", "domains", "intro"):
                        result.pop(key, None)
            append_jsonl(RESULTS_FILE, result)
            stats[result["status"]] += 1
            logger.info(
                "[%d/%d] #%s %s -> %s%s", n, min(limit, len(targets)), lead["id"], lead["business_name"],
                result["status"], f" ({result['reason']})" if "reason" in result else "",
            )

            if page["status"] == "blocked":
                logger.error("Facebook asked us to stop. Stopping now; do not retry straight away.")
                break
            if failures >= MAX_CONSECUTIVE_FAILURES:
                logger.error("%d pages in a row failed or needed a login. Stopping.", failures)
                break
    return stats


def apply_one(pg, lead_id: int, result: Dict[str, Any], suppressed: set, write: bool) -> str:
    """Returns: updated | no_new_contact | duplicate_mobile | gone"""
    pg.run("BEGIN;")
    try:
        rows = pg.run(f"SELECT {', '.join(LEAD_COLUMNS)} FROM businesses WHERE id = {int(lead_id)} FOR UPDATE;")
        if not rows:
            pg.run("ROLLBACK;")
            return "gone"
        lead = dict(zip(LEAD_COLUMNS, rows[0]))
        new = pick_contacts(lead, result, suppressed)
        mobile, email = new["mobile"], new["email"]

        outcome = "updated"
        if mobile and pg.run(
            f"SELECT 1 FROM businesses WHERE phone_e164 = {sql_literal(mobile)} AND id != {int(lead_id)} LIMIT 1;"
        ):
            mobile, outcome = None, "duplicate_mobile"
        if not mobile and not email:
            pg.run("ROLLBACK;")
            return outcome if outcome == "duplicate_mobile" else "no_new_contact"

        score, tier = rescore(lead, mobile, email, new["email_status"])
        sets = [
            f"score = {int(score)}", f"tier = {sql_literal(tier)}", "updated_at = CURRENT_TIMESTAMP",
            f"""source_names = CASE WHEN '{SOURCE}' = ANY(COALESCE(source_names, ARRAY[]::text[])) THEN source_names
                ELSE array_append(COALESCE(source_names, ARRAY[]::text[]), '{SOURCE}') END""",
        ]
        if mobile:
            sets += [f"phone_e164 = {sql_literal(mobile)}", "phone_type = 'AU Mobile Number (+614)'", "has_mobile = TRUE"]
        if email:
            sets += [f"email_published = {sql_literal(email)}", f"email_status = {sql_literal(new['email_status'])}"]
        pg.run(f"UPDATE businesses SET {', '.join(sets)} WHERE id = {int(lead_id)};")

        for field, value in (("phone_e164", mobile), ("email_published", email)):
            if value:
                pg.run(f"""
                    INSERT INTO evidence (business_id, field, value, source_name, source_url, confidence, retrieved_at)
                    VALUES ({int(lead_id)}, '{field}', {sql_literal(value)}, '{SOURCE}',
                            {sql_literal(result.get('final_url') or result['url'])}, 0.9, {sql_literal(result['checked_at'])});
                """)
        if not write:
            pg.run("ROLLBACK;")
        else:
            append_jsonl(CHANGES_FILE, {
                "lead_id": lead_id, "applied_at": datetime.now(timezone.utc).isoformat(),
                "before": {k: lead[k] for k in ("phone_e164", "has_mobile", "email_published", "email_status", "score", "tier")},
                "after": {"mobile": mobile, "email": email, "email_status": new["email_status"], "score": score, "tier": tier},
            })
            pg.run("COMMIT;")
        logger.info(
            "%s #%s %s: mobile=%s email=%s tier=%s->%s", "UPDATED" if write else "WOULD UPDATE",
            lead_id, lead["business_name"], mobile or "-", email or "-", lead["tier"], tier,
        )
        return "updated"
    except Exception:
        pg.run("ROLLBACK;")
        raise


def apply(write: bool, exclude: frozenset = frozenset()) -> Counter:
    matched = {i: r for i, r in latest_results().items() if i not in exclude and r["status"] == "matched" and (r["phones"] or r["emails"])}
    stats: Counter = Counter()
    if not matched:
        logger.info("No matched pages with contacts to apply.")
        return stats
    pg = get_pg_connection()
    try:
        suppressed = load_suppressions(pg)
        # One query instead of a transaction per lead that has nothing to gain
        ids = ", ".join(str(int(i)) for i in matched)
        gaps = {i: (not mob, blank(email)) for i, mob, email in pg.run(
            f"SELECT id, has_mobile, email_published FROM businesses WHERE id IN ({ids});")}
        for lead_id in list(matched):
            no_mobile, no_email = gaps.get(lead_id, (False, False))
            page = matched[lead_id]
            if not ((no_mobile and any(is_au_mobile(p) for p in page["phones"])) or (no_email and page["emails"])):
                del matched[lead_id]
                stats["no_new_contact"] += 1
        for lead_id, result in matched.items():
            try:
                stats[apply_one(pg, lead_id, result, suppressed, write)] += 1
            except Exception as exc:
                stats["failed"] += 1
                logger.error("Lead #%s failed and was rolled back: %s", lead_id, exc)
    finally:
        pg.close()
    return stats


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", stream=sys.stdout, force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_scrape = sub.add_parser("scrape", help="Read Facebook pages into a local results file")
    p_scrape.add_argument("--limit", type=int, default=20)
    p_scrape.add_argument("--delay", type=float, default=10.0, help="Seconds between pages (minimum 8)")
    p_scrape.add_argument("--headed", action="store_true", help="Show the browser window")
    p_scrape.add_argument("--no-restart", action="store_true", help=argparse.SUPPRESS)
    p_apply = sub.add_parser("apply", help="Preview verified contacts, or save them with --write")
    p_apply.add_argument("--write", action="store_true", help="Save changes to the database")
    p_apply.add_argument("--exclude", type=int, nargs="*", default=[], metavar="LEAD_ID", help="Lead ids to skip")
    args = parser.parse_args()

    if args.command == "scrape" and not args.no_restart:
        options = ["scrape", "--delay", str(args.delay)] + (["--headed"] if args.headed else [])
        sys.exit(run_with_restarts(__file__, options, args.limit, RESULTS_FILE))

    stats = scrape(args.limit, args.delay, args.headed) if args.command == "scrape" else apply(args.write, frozenset(args.exclude))
    logger.info("Summary: %s", dict(stats))


if __name__ == "__main__":
    main()
