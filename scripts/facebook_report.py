"""
How well is the Facebook scraper doing? A report from its progress files and the database.

    python scripts/facebook_report.py              # last 24 hours and last 7 days
    python scripts/facebook_report.py --days 30    # a longer window
    python scripts/facebook_report.py --no-db      # progress files only

It ends with a verdict: GOOD, or WARNING with what to look at.
"""

import argparse
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from app.pg import describe
from app.verify.phone_verify import is_au_mobile
from scripts.enrich_facebook_pages import CHANGES_FILE, RESULTS_FILE, paused_until, read_jsonl
from scripts.find_facebook_links import LINKS_FILE

LIMITED = ("login_wall", "blocked", "error")  # Facebook refusing or the page not loading
# Warning thresholds, for at least MIN_PAGES pages in a window
MIN_PAGES = 20
MAX_LIMITED_SHARE = 0.30
MIN_MATCH_SHARE = 0.50  # of pages that loaded
MAX_NO_INTRO_SHARE = 0.20
MAX_HOURS_WITHOUT_PAGES = 26  # the page job runs daily
LEFT_OUT = {83185, 83260}  # leads whose Facebook emails were wrong; never saved


def since(rows: List[Dict[str, Any]], key: str, start: datetime) -> List[Dict[str, Any]]:
    return [r for r in rows if datetime.fromisoformat(r[key]) >= start]


def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"


def page_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    status = Counter(r["status"] for r in rows)
    matched = [r for r in rows if r["status"] == "matched"]
    loaded = len(rows) - sum(status[s] for s in LIMITED + ("unavailable",))
    return {
        "read": len(rows), "status": status, "loaded": loaded,
        "matched": len(matched),
        "with_mobile": sum(1 for r in matched if any(is_au_mobile(p) for p in r.get("phones") or [])),
        "with_email": sum(1 for r in matched if r.get("emails")),
    }


def link_stats(rows: List[Dict[str, Any]]) -> Counter:
    return Counter(r["status"] for r in rows)


def warnings(windows: List[Tuple[str, Dict[str, Any]]], last_page_at: Optional[datetime],
             now: datetime, waiting_pages: Optional[int], pause: Optional[datetime]) -> List[str]:
    found = []
    if pause and pause > now:
        found.append(f"Facebook blocked the scraper. It's paused until {pause:%Y-%m-%d %H:%M} UTC, then resumes by itself.")
    if waiting_pages and (last_page_at is None or now - last_page_at > timedelta(hours=MAX_HOURS_WITHOUT_PAGES)) \
            and not (pause and pause > now):
        found.append(f"No pages read in the last {MAX_HOURS_WITHOUT_PAGES} hours, but {waiting_pages} are waiting. "
                     "Check 'deploy/scheduler.sh status' and logs/fb_pages.log.")
    for label, s in windows:
        if s["read"] < MIN_PAGES:
            continue
        limited = sum(s["status"][x] for x in LIMITED)
        if limited / s["read"] > MAX_LIMITED_SHARE:
            found.append(f"{label}: {pct(limited, s['read'])} of pages hit a login wall, a block or an error. "
                         "Facebook may be limiting this server; lower --limit in the fb_pages job.")
        if s["loaded"] >= MIN_PAGES and s["status"]["no_intro"] / s["loaded"] > MAX_NO_INTRO_SHARE:
            found.append(f"{label}: {pct(s['status']['no_intro'], s['loaded'])} of pages had no Intro section. "
                         "Facebook may have changed its page layout.")
        if s["loaded"] >= MIN_PAGES and s["matched"] / s["loaded"] < MIN_MATCH_SHARE:
            found.append(f"{label}: only {pct(s['matched'], s['loaded'])} of pages matched their lead. "
                         "Check the links the link finder is picking.")
        if s["matched"] >= MIN_PAGES and not (s["with_mobile"] or s["with_email"]):
            found.append(f"{label}: {s['matched']} pages matched but none had a mobile or email. "
                         "The Intro reader may need fixing.")
        break  # judge on the most recent window with enough pages
    return found


def database_numbers() -> Dict[str, Any]:
    from scripts.enrich_facebook_pages import latest_results, load_targets, pending as pages_pending
    from scripts.enrich_facebook_serper import get_pg_connection
    from scripts.find_facebook_links import load_leads, pending as links_pending

    out: Dict[str, Any] = {
        "waiting_pages": len(pages_pending(load_targets(), read_jsonl(RESULTS_FILE))),
        "waiting_links": len(links_pending(load_leads(), read_jsonl(LINKS_FILE))),
    }
    pg = get_pg_connection()
    try:
        out["saved_leads"] = pg.run("SELECT count(*) FROM businesses WHERE 'facebook_page' = ANY(source_names);")[0][0]
        out["evidence"] = dict(pg.run(
            "SELECT field, count(DISTINCT business_id) FROM evidence WHERE source_name = 'facebook_page' GROUP BY field;"))
        # Matched pages whose contacts the database still lacks: what 'apply --write' would add
        matched = {i: r for i, r in latest_results().items() if r["status"] == "matched" and (r["phones"] or r["emails"]) and i not in LEFT_OUT}
        unsaved = 0
        if matched:
            ids = ", ".join(str(int(i)) for i in matched)
            for i, has_mobile, email in pg.run(
                    f"SELECT id, has_mobile, email_published FROM businesses WHERE id IN ({ids});"):
                page = matched[i]
                if (not has_mobile and any(is_au_mobile(p) for p in page["phones"])) or \
                        (not (email or "").strip() and page["emails"]):
                    unsaved += 1
        out["unsaved"] = unsaved
    finally:
        pg.close()
    return out


def main() -> int:
    load_dotenv(ROOT / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=7, help="Length of the longer window (default 7)")
    parser.add_argument("--no-db", action="store_true", help="Don't read the database")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    pages, links, changes = read_jsonl(RESULTS_FILE), read_jsonl(LINKS_FILE), read_jsonl(CHANGES_FILE)
    spans = [("Last 24 hours", now - timedelta(days=1)), (f"Last {args.days} days", now - timedelta(days=args.days)),
             ("All time", datetime.min.replace(tzinfo=timezone.utc))]

    print(f"Facebook scraper report, {now:%Y-%m-%d %H:%M} UTC")
    print("=" * 60)

    print("\nSTEP 1: finding Facebook links on websites")
    print(f"  {'':16}{'sites':>8}{'link found':>14}{'no link':>10}{'errors':>8}")
    for label, start in spans:
        c = link_stats(since(links, "checked_at", start))
        total = sum(c.values())
        print(f"  {label:16}{total:>8}{c['found']:>8} {pct(c['found'], total):>5}{c['none'] + c['skipped']:>10}{c['error']:>8}")

    print("\nSTEP 2: reading Facebook pages")
    print(f"  {'':16}{'pages':>7}{'matched':>13}{'mobile':>8}{'email':>7}{'not found':>11}{'refused*':>10}")
    windows = []
    for label, start in spans:
        s = page_stats(since(pages, "checked_at", start))
        windows.append((label, s))
        refused = sum(s["status"][x] for x in LIMITED)
        print(f"  {label:16}{s['read']:>7}{s['matched']:>7} {pct(s['matched'], s['read']):>5}"
              f"{s['with_mobile']:>8}{s['with_email']:>7}{s['status']['unavailable']:>11}{refused:>10}")
    print("  * login wall, block or error. 'not found' = page deleted or private.")
    recent = since(pages, "checked_at", spans[1][1])
    if recent:
        other = Counter(r["status"] for r in recent if r["status"] not in ("matched", "unavailable") + LIMITED)
        reasons = Counter(r.get("reason") for r in recent if r["status"] == "rejected")
        if other:
            print(f"  Other results, {spans[1][0].lower()}: " + ", ".join(f"{k} {v}" for k, v in other.most_common()))
        if reasons:
            print("  Rejected because: " + ", ".join(f"{k} {v}" for k, v in reasons.most_common()))

    print("\nSTEP 3: contacts saved to leads")
    for label, start in spans:
        rows = since(changes, "applied_at", start)
        mobiles = sum(1 for r in rows if r["after"].get("mobile"))
        emails = sum(1 for r in rows if r["after"].get("email"))
        replaced = sum(1 for r in rows if r["after"].get("mobile") and r["before"].get("phone_e164"))
        print(f"  {label:16}{len(rows):>5} leads   {mobiles} mobiles ({replaced} replaced a landline), {emails} emails")

    db: Dict[str, Any] = {}
    if not args.no_db:
        print("\nDATABASE")
        try:
            print(f"  {describe()}")
            db = database_numbers()
            ev = db["evidence"]
            print(f"  Leads with contacts from Facebook: {db['saved_leads']} "
                  f"({ev.get('phone_e164', 0)} mobiles, {ev.get('email_published', 0)} emails)")
            print(f"  Waiting: {db['waiting_links']} websites to check for a link, {db['waiting_pages']} Facebook pages to read")
            print(f"  Found but not saved yet: {db['unsaved']} leads (preview with: "
                  "enrich_facebook_pages.py apply --exclude 83185 83260)")
            if db["waiting_pages"]:
                print(f"  At 500 pages a day, the pages left take about {-(-db['waiting_pages'] // 500)} days.")
        except Exception as exc:
            print(f"  Could not read the database: {type(exc).__name__}: {exc}"[:300])

    last_page_at = max((datetime.fromisoformat(r["checked_at"]) for r in pages), default=None)
    found = warnings(windows, last_page_at, now, db.get("waiting_pages"), paused_until(pages))
    if db.get("unsaved", 0) >= 50:
        found.append(f"{db['unsaved']} leads have contacts found but not saved. Review and save them (weekly step).")

    print("\nVERDICT")
    if last_page_at:
        print(f"  Last page read: {last_page_at:%Y-%m-%d %H:%M} UTC")
    if not found:
        print("  GOOD: the scraper is reading pages, matching them and finding contacts.")
        return 0
    for line in found:
        print(f"  WARNING: {line}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
