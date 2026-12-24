"""
Find missing Facebook page links on leads' own websites.

Reads the home page (and one contact/about page if needed) of leads that have a
live website, no Facebook link and a missing mobile or email. It never opens
facebook.com; enrich_facebook_pages.py reads and verifies the pages afterwards.

    python scripts/find_facebook_links.py --limit 100           # preview only
    python scripts/find_facebook_links.py --limit 5000 --write  # save links, resumable
"""

import argparse
import html as html_lib
import logging
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError as StuckError, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.collectors.facebook_page_scraper import normalize_facebook_url
from app.enrich.website_crawler import WebsiteCrawler, is_challenge_page
from app.resolve.entity_match import PLATFORM_DOMAIN_BLOCKLIST, clean_biz_name
from scripts.enrich_facebook_pages import FB_URL_SQL, STUCK_EXIT_CODE, append_jsonl, read_jsonl, run_with_restarts
from scripts.enrich_facebook_serper import get_pg_connection, sql_literal

logger = logging.getLogger("FacebookLinks")

LINKS_FILE = ROOT / "data" / "fb_page_links.jsonl"
MAX_ATTEMPTS = 2
MAX_BYTES = 3_000_000
SITE_DEADLINE_SEC = 25
BATCH = 50
BATCH_TIMEOUT_SEC = 300

# Website builders and placeholders left in templates, never the business itself
NOT_THE_BUSINESS = {
    "wix", "wordpress", "wordpressdotcom", "squarespace", "shopify", "weebly", "godaddy",
    "webflow", "elementor", "facebook", "facebookapp", "yourpage", "yourusername", "username",
    "example", "pages", "people", "profile.php", "2008",  # 2008: the old fbml namespace
}
FB_LINK = re.compile(r"https?:(?:\\?/){2}(?:[\w-]+\.)?facebook\.com\\?/[^\s\"'<>()]+", re.I)
CONTACT_LINK = re.compile(r"href=[\"']([^\"'#]*(?:contact|about)[^\"'#]*)[\"']", re.I)


class SiteReader(WebsiteCrawler):
    """One instance per site, so it only needs to wait for itself."""

    def _throttle(self, domain: str):
        last = getattr(self, "_last_request", None)
        if last is not None:
            time.sleep(max(0.0, self.rate_limit_sec - (time.monotonic() - last)))
        self._last_request = time.monotonic()


def find_facebook_link(page_html: str, business_name: str) -> Optional[str]:
    """Best Facebook page link in the HTML: closest to the business name, else the first."""
    links: List[str] = []
    for raw in FB_LINK.findall(page_html or ""):
        url = normalize_facebook_url(html_lib.unescape(raw.replace("\\/", "/")).rstrip("\\,;."))
        if url and url not in links and url.split("facebook.com/")[1].strip("/").lower() not in NOT_THE_BUSINESS:
            links.append(url)
    if not links:
        return None
    name = re.sub(r"[^a-z0-9]", "", clean_biz_name(business_name or "").lower())

    def similarity(url: str) -> float:
        handle = re.sub(r"[^a-z0-9]", "", url.split("facebook.com/")[1].lower())
        return fuzz.partial_ratio(name, handle) if len(name) >= 4 else 0.0

    return max(links, key=similarity)  # max() keeps the first on a tie


def read_page(client: httpx.Client, url: str, deadline: float) -> Optional[str]:
    with client.stream("GET", url) as resp:
        if resp.status_code != 200 or "html" not in resp.headers.get("content-type", "html"):
            return None
        body = b""
        for chunk in resp.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES or time.monotonic() > deadline:
                break
        return body.decode(resp.encoding or "utf-8", errors="replace")


def check_site(lead: Dict[str, Any]) -> Dict[str, Any]:
    """status: found | none | skipped | error"""
    site = lead["website"].strip()
    if not re.match(r"^https?://", site, re.I):
        site = f"https://{site}"
    direct = normalize_facebook_url(site)
    if direct:  # some leads list their Facebook page as their website
        return {"status": "found", "facebook_url": direct}
    try:
        host = re.sub(r"^www\.", "", (urlparse(site).hostname or "").lower())
        if not host or any(host == b or host.endswith("." + b) for b in PLATFORM_DOMAIN_BLOCKLIST):
            return {"status": "skipped"}

        reader = SiteReader()
        deadline = time.monotonic() + SITE_DEADLINE_SEC
        timeout = httpx.Timeout(8.0, connect=5.0)
        with httpx.Client(timeout=timeout, headers=reader.headers, follow_redirects=True) as client:
            if not reader.can_fetch(site, client):
                return {"status": "skipped"}
            reader._throttle(host)
            home = read_page(client, site, deadline)
            if home is None:
                return {"status": "error"}
            link = find_facebook_link(home, lead["business_name"])
            if link:
                return {"status": "found", "facebook_url": link}
            if is_challenge_page(home):
                return {"status": "skipped"}

            for href in CONTACT_LINK.findall(home):
                page = urljoin(site, html_lib.unescape(href))
                page_host = re.sub(r"^www\.", "", (urlparse(page).hostname or "").lower())
                if page_host != host or time.monotonic() > deadline:
                    continue
                if reader.can_fetch(page, client):
                    reader._throttle(host)
                    link = find_facebook_link(read_page(client, page, deadline) or "", lead["business_name"])
                    if link:
                        return {"status": "found", "facebook_url": link}
                break  # one extra page is enough
        return {"status": "none"}
    except Exception as exc:
        return {"status": "error", "error": type(exc).__name__}


def load_leads() -> List[Dict[str, Any]]:
    pg = get_pg_connection()
    try:
        rows = pg.run(f"""
            SELECT id, business_name, website FROM businesses
            WHERE {FB_URL_SQL} IS NULL
              AND COALESCE(TRIM(website), '') != ''
              AND website_live AND website_crawled_at IS NOT NULL
              AND (COALESCE(has_mobile, FALSE) = FALSE OR COALESCE(TRIM(email_published), '') = '')
            ORDER BY id;
        """)
    finally:
        pg.close()
    return [dict(zip(("id", "business_name", "website"), r)) for r in rows]


def pending(leads: List[Dict[str, Any]], history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Unchecked leads first, then sites that failed once."""
    finished = {r["lead_id"] for r in history if r["status"] != "error"}
    errors = Counter(r["lead_id"] for r in history if r["status"] == "error")
    todo = [x for x in leads if x["id"] not in finished and errors[x["id"]] < MAX_ATTEMPTS]
    return sorted(todo, key=lambda x: errors[x["id"]])  # stable: keeps id order


def save_links(found: List[Dict[str, Any]]) -> int:
    """Fill in facebook_url where it's empty. Returns how many leads changed."""
    if not found:
        return 0
    values = ", ".join(f"({int(r['lead_id'])}, {sql_literal(r['facebook_url'])})" for r in found)
    pg = get_pg_connection()
    try:
        pg.run(f"""
            UPDATE businesses b SET facebook_url = v.url
            FROM (VALUES {values}) AS v(id, url)
            WHERE b.id = v.id AND COALESCE(TRIM(b.facebook_url), '') = '';
        """)
        return pg.row_count
    finally:
        pg.close()


def save(results: List[Dict[str, Any]]) -> None:
    """Save links first, then progress: a failed save is simply checked again next time."""
    save_links([r for r in results if r["status"] == "found"])
    for r in results:
        append_jsonl(LINKS_FILE, r)


def restore_saved_links(history: List[Dict[str, Any]]) -> int:
    """Put back links found earlier that the database doesn't have.

    This happens when the progress file was copied from another machine, or the
    database was moved: those leads count as checked, so they'd never get their
    link otherwise.
    """
    latest = {r["lead_id"]: r for r in history if r["status"] == "found"}
    found = list(latest.values())
    restored = sum(save_links(found[i:i + 1000]) for i in range(0, len(found), 1000))
    if restored:
        logger.info("Restored %d Facebook links found earlier that the database was missing.", restored)
    return restored


def run(limit: int, workers: int, write: bool) -> Counter:
    history = read_jsonl(LINKS_FILE)
    if write:
        restore_saved_links(history)
    todo = pending(load_leads(), history)
    logger.info("%d leads to check; processing up to %d.", len(todo), limit)
    todo = todo[:limit]
    stats: Counter = Counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Small groups, so stopping the script loses at most one group of work
        for start in range(0, len(todo), BATCH):
            futures = {pool.submit(check_site, lead): lead for lead in todo[start:start + BATCH]}
            results = []

            def record(lead: Dict[str, Any], outcome: Dict[str, Any]) -> None:
                stats[outcome["status"]] += 1
                results.append({"lead_id": lead["id"], "checked_at": datetime.now(timezone.utc).isoformat(), **outcome})

            stuck = False
            finished = as_completed(futures, timeout=BATCH_TIMEOUT_SEC)
            while True:
                try:
                    future = next(finished)
                except StopIteration:
                    break
                except StuckError:
                    stuck = True
                    done_ids = {r["lead_id"] for r in results}
                    for lead in futures.values():
                        if lead["id"] not in done_ids:
                            record(lead, {"status": "error", "error": "site got stuck"})
                    break
                lead, outcome = futures[future], future.result()
                record(lead, outcome)
                if not write and outcome["status"] == "found":
                    logger.info("WOULD SAVE #%s %s -> %s", lead["id"], lead["business_name"], outcome["facebook_url"])
            if write:
                save(results)
            if stuck:
                logger.error("Some sites never finished. Stopping this process.")
                logging.shutdown()
                os._exit(STUCK_EXIT_CODE)
            logger.info("[%d/%d] %s", min(start + BATCH, len(todo)), len(todo), dict(stats))
    return stats


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", stream=sys.stdout, force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("app.enrich.website_crawler").setLevel(logging.WARNING)

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--workers", type=int, default=10, help="Websites read at the same time")
    parser.add_argument("--write", action="store_true", help="Save the links to the database")
    parser.add_argument("--no-restart", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.write and not args.no_restart:  # a preview records no progress to continue from
        options = ["--workers", str(args.workers), "--write"]
        sys.exit(run_with_restarts(__file__, options, args.limit, LINKS_FILE))
    logger.info("Summary: %s", dict(run(args.limit, args.workers, args.write)))


if __name__ == "__main__":
    main()
