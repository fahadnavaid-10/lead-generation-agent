"""Standalone Parallel New Zealand Google Maps Serper Harvester.

Shares SERPER_API_KEY / SERPER_API_KEYS and DATABASE_URL (VPS Postgres) with the
existing Australian harvester while keeping the AU harvester, enrichers, taxonomy,
verifiers, and AU crontab completely untouched.

Option B isolation guarantees:
  - Stores NZ rows in `businesses` with `country = 'NZ'`.
  - Sets `website_crawled_at = CURRENT_TIMESTAMP` and `gemini_enriched_at = CURRENT_TIMESTAMP`
    on every NZ insert so already-running AU enrichers skip NZ rows and cannot
    overwrite NZ phone numbers or downgrade NZ tiers.
  - Uses its own query cache (`completed_serper_queries_nz` + `data/completed_serper_queries_nz.json`),
    yield log (`serper_yield_log_nz`), heartbeat (`serper_harvester_nz`), log file
    (`logs/serper_harvester_nz.log`), and daily quota (`SERPER_NZ_DAILY_MAX_QUERIES`).
"""

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

# Ensure project root in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

if sys.stdout and getattr(sys.stdout, "encoding", None) != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import httpx

from app.enrich.founder_extract import FounderExtractor
from app.nz_utils import (
    NZWebsiteCrawler,
    calculate_nz_lead_score,
    clean_nz_biz_name,
    extract_nz_domain,
    is_nz_mobile,
    normalize_nz_phone,
    parse_nz_address,
)
from scripts.nz_taxonomy import get_nz_harvest_grid

LOG_DIR = Path("logs")
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "serper_harvester_nz.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8", mode="a"),
    ],
)
logger = logging.getLogger("SerperGoogleHarvesterNZ")

SERPER_MAPS_URL = "https://google.serper.dev/maps"
COMPLETED_QUERIES_FILE_NZ = Path("data/completed_serper_queries_nz.json")
ENGINE_STATE_FILE_NZ = Path("data/engine_state_nz.json")
ENGINE_STATE_FILE_GLOBAL = Path("data/engine_state.json")


def is_nz_engine_paused() -> bool:
    """Checks NZ-specific pause state and (unless IGNORE_GLOBAL_PAUSE=true) global pause state."""
    if ENGINE_STATE_FILE_NZ.exists():
        try:
            with open(ENGINE_STATE_FILE_NZ, "r", encoding="utf-8") as f:
                if bool(json.load(f).get("paused", False)):
                    return True
        except Exception:
            pass
    ignore_global = os.getenv("IGNORE_GLOBAL_PAUSE", "false").strip().lower() == "true"
    if not ignore_global and ENGINE_STATE_FILE_GLOBAL.exists():
        try:
            with open(ENGINE_STATE_FILE_GLOBAL, "r", encoding="utf-8") as f:
                if bool(json.load(f).get("paused", False)):
                    return True
        except Exception:
            pass
    return False


def get_pg_connection():
    from app.pg import connect as pg_connect

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL missing in .env")
    return pg_connect(db_url)


def escape_sql(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (list, dict)):
        s = json.dumps(val).replace("'", "''")
        return f"'{s}'"
    s = str(val).replace("\x00", "").replace("'", "''")
    return f"'{s}'"


def clean_biz_title(raw: str) -> str:
    name = raw or ""
    for sep in [" | ", " - ", " – ", " — ", " : "]:
        if sep in name:
            cand = name.split(sep)[0].strip()
            if len(cand) >= 3 and not any(w in cand.lower() for w in ["welcome", "home", "about"]):
                name = cand
                break
    name = re.sub(r"^\(\d+\)\s*", "", name)
    return name.strip()


def derive_display_name(full_name: str) -> str:
    if not full_name:
        return full_name
    if "," in full_name:
        parts = [p.strip() for p in full_name.split(",", 1)]
        if len(parts) == 2 and parts[1]:
            full_name = f"{parts[1]} {parts[0]}"
    tokens = [t.title() for t in full_name.strip().split()]
    if len(tokens) <= 2:
        return " ".join(tokens)
    return f"{tokens[0]} {tokens[-1]}"


def build_nz_query(trade: str, city: str, region_name: str) -> str:
    """Builds an unambiguous Google Maps search query scoped to New Zealand."""
    return f"{trade} in {city} {region_name} New Zealand"


class SerperLeadHarvesterNZ:
    def __init__(self, mode: Optional[str] = None, connect_db: bool = True):
        self.mode = mode
        self.api_key = os.getenv("SERPER_API_KEY")
        self.crawler = NZWebsiteCrawler(
            max_pages_per_site=4,
            timeout_sec=6,
            rate_limit_per_domain_sec=1.0,
        )
        # Deterministic, zero-LLM founder extraction from crawled About/Footer/JSON-LD
        self.founder_extractor = FounderExtractor(llm_provider=None)
        self.seen_domains: Set[str] = set()
        self.seen_phones: Set[str] = set()
        self.seen_place_ids: Set[str] = set()
        self.seen_cids: Set[str] = set()
        self.completed_queries: Set[str] = set()
        self.last_alert_time: float = 0.0
        self.alert_active: bool = False
        self.session_queries_count: int = 0
        self.pg = None

        if connect_db:
            self.pg = get_pg_connection()
            self._ensure_nz_harvester_schema()
            self.completed_queries = self._load_completed_queries()
            self._load_existing_keys()
        else:
            self.completed_queries = self._load_local_completed_queries()

    def _load_local_completed_queries(self) -> Set[str]:
        if COMPLETED_QUERIES_FILE_NZ.exists():
            try:
                with open(COMPLETED_QUERIES_FILE_NZ, "r", encoding="utf-8") as f:
                    return set(json.load(f))
            except Exception:
                pass
        return set()

    def _ensure_nz_harvester_schema(self):
        """Non-blocking schema migrations for Option B (shared `businesses` table with `country`)."""
        try:
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS country TEXT NOT NULL DEFAULT 'AU';")
            self.execute_sql("CREATE INDEX IF NOT EXISTS idx_businesses_country ON businesses (country);")
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS place_id TEXT;")
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS cid TEXT;")
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS social_links TEXT;")
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS facebook_url TEXT;")
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS website_crawled_at TIMESTAMPTZ;")
            self.execute_sql("ALTER TABLE businesses ADD COLUMN IF NOT EXISTS gemini_enriched_at TIMESTAMPTZ;")
            self.execute_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_businesses_place_id "
                "ON businesses (place_id) WHERE place_id IS NOT NULL;"
            )
            self.execute_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_businesses_cid "
                "ON businesses (cid) WHERE cid IS NOT NULL;"
            )
            self.execute_sql("""
                CREATE TABLE IF NOT EXISTS completed_serper_queries_nz (
                    query TEXT PRIMARY KEY,
                    completed_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
                    places_count INT DEFAULT 0
                );
            """)
            self.execute_sql("""
                CREATE TABLE IF NOT EXISTS serper_yield_log_nz (
                    id SERIAL PRIMARY KEY,
                    trade TEXT NOT NULL,
                    city TEXT NOT NULL,
                    state TEXT,
                    country TEXT DEFAULT 'NZ',
                    results_returned INT DEFAULT 0,
                    new_inserted INT DEFAULT 0,
                    skipped_existing INT DEFAULT 0,
                    new_with_nz_mobile INT DEFAULT 0,
                    credits_used INT DEFAULT 1,
                    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
                );
            """)
            self.execute_sql("""
                CREATE TABLE IF NOT EXISTS worker_heartbeats (
                    worker_name TEXT PRIMARY KEY,
                    worker_id TEXT,
                    status TEXT,
                    last_heartbeat TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    details JSONB
                );
            """)
        except Exception as e:
            logger.warning(f"Schema migration warning in NZ harvester: {e}")

    def _log_query_yield(
        self,
        trade: str,
        city: str,
        state: str,
        results_returned: int,
        new_inserted: int,
        skipped_existing: int,
        new_with_nz_mobile: int,
        credits_used: int = 1,
    ):
        try:
            self.execute_sql(f"""
                INSERT INTO serper_yield_log_nz (
                    trade, city, state, country, results_returned, new_inserted,
                    skipped_existing, new_with_nz_mobile, credits_used
                ) VALUES (
                    {escape_sql(trade)}, {escape_sql(city)}, {escape_sql(state)}, 'NZ',
                    {int(results_returned)}, {int(new_inserted)},
                    {int(skipped_existing)}, {int(new_with_nz_mobile)}, {int(credits_used)}
                );
            """)
        except Exception as e:
            logger.warning(f"Failed to record NZ yield log for '{trade} in {city}': {e}")

    def _load_completed_queries(self) -> Set[str]:
        queries: Set[str] = set()
        try:
            rows = self.execute_sql("SELECT query FROM completed_serper_queries_nz;")
            for r in rows:
                if r[0]:
                    queries.add(r[0])
            logger.info(f"Loaded {len(queries)} completed NZ market queries from PostgreSQL.")
        except Exception as e:
            logger.warning(f"Could not load completed NZ queries from DB: {e}")

        queries.update(self._load_local_completed_queries())
        logger.info(f"Total deduplicated completed NZ search markets: {len(queries)}")
        return queries

    def get_today_queries_count(self) -> int:
        """Counts how many NZ Serper queries completed today (UTC) in completed_serper_queries_nz."""
        try:
            rows = self.execute_sql(
                "SELECT COUNT(*) FROM completed_serper_queries_nz WHERE completed_at >= CURRENT_DATE;"
            )
            if rows and len(rows) > 0 and rows[0][0] is not None:
                return int(rows[0][0])
        except Exception as e:
            logger.debug(f"Could not fetch today's NZ query count from DB: {e}")
        return self.session_queries_count

    def _save_completed_query(self, query: str, places_count: int = 0):
        self.completed_queries.add(query)
        try:
            COMPLETED_QUERIES_FILE_NZ.parent.mkdir(parents=True, exist_ok=True)
            with open(COMPLETED_QUERIES_FILE_NZ, "w", encoding="utf-8") as f:
                json.dump(list(self.completed_queries), f)
        except Exception:
            pass

        try:
            q_escaped = query.replace("'", "''")
            self.execute_sql(f"""
                INSERT INTO completed_serper_queries_nz (query, places_count)
                VALUES ('{q_escaped}', {int(places_count)})
                ON CONFLICT (query) DO UPDATE SET
                    completed_at = CURRENT_TIMESTAMP,
                    places_count = EXCLUDED.places_count;
            """)
        except Exception as e:
            logger.debug(f"Failed to record completed NZ query in DB: {e}")

    def execute_sql(self, sql: str, retries: int = 5, delay: float = 2.0):
        for attempt in range(retries):
            try:
                if not self.pg:
                    self.pg = get_pg_connection()
                return self.pg.run(sql)
            except Exception as e:
                err_str = str(e).lower()
                is_net = any(
                    k in err_str
                    for k in [
                        "network error",
                        "connection",
                        "socket",
                        "closed",
                        "broken pipe",
                        "timeout",
                        "terminating connection",
                    ]
                )
                if is_net or attempt < retries - 1:
                    logger.warning(
                        f"DB query error (attempt {attempt + 1}/{retries}): {e}. Reconnecting in {delay}s..."
                    )
                    try:
                        if self.pg:
                            self.pg.close()
                    except Exception:
                        pass
                    self.pg = None
                    time.sleep(delay)
                    try:
                        self.pg = get_pg_connection()
                    except Exception:
                        pass
                else:
                    raise

    def _record_heartbeat(self, status: str = "running", details: Optional[Dict[str, Any]] = None):
        try:
            det_json = json.dumps(details or {"status": status}).replace("'", "''")
            self.execute_sql(f"""
                INSERT INTO worker_heartbeats (worker_name, worker_id, status, last_heartbeat, details)
                VALUES ('serper_harvester_nz', 'harvester-nz-live', {escape_sql(status)}, CURRENT_TIMESTAMP, '{det_json}'::jsonb)
                ON CONFLICT (worker_name) DO UPDATE SET
                    status = EXCLUDED.status,
                    last_heartbeat = CURRENT_TIMESTAMP,
                    details = EXCLUDED.details;
            """)
        except Exception as e:
            logger.debug(f"Could not record NZ heartbeat: {e}")

    def _load_existing_keys(self):
        try:
            doms = self.execute_sql("SELECT domain FROM businesses WHERE domain IS NOT NULL;")
            for d in doms:
                if d[0]:
                    self.seen_domains.add(d[0].lower())

            phones = self.execute_sql("SELECT phone_e164 FROM businesses WHERE phone_e164 IS NOT NULL;")
            for p in phones:
                if p[0]:
                    self.seen_phones.add(p[0])

            place_rows = self.execute_sql(
                "SELECT place_id, cid FROM businesses WHERE place_id IS NOT NULL OR cid IS NOT NULL;"
            )
            for r in place_rows:
                if r[0]:
                    self.seen_place_ids.add(str(r[0]))
                if r[1]:
                    self.seen_cids.add(str(r[1]))

            logger.info(
                f"Loaded {len(self.seen_domains)} domains, {len(self.seen_phones)} phones, "
                f"{len(self.seen_place_ids)} place_ids, {len(self.seen_cids)} cids from Postgres."
            )
        except Exception as e:
            logger.warning(f"Failed to pre-load existing keys: {e}")

    def _send_alert_email(self, subject: str, body: str):
        email_to = os.getenv("ALERT_EMAIL_TO")
        smtp_host = os.getenv("SMTP_HOST")
        if not (email_to and smtp_host):
            return
        try:
            import smtplib
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText

            smtp_port = int(os.getenv("SMTP_PORT", 587))
            smtp_user = os.getenv("SMTP_USER", "")
            smtp_pass = os.getenv("SMTP_PASSWORD", "")
            sender = os.getenv("ALERT_EMAIL_FROM", smtp_user or "alerts@leads.internal")

            msg = MIMEMultipart()
            msg["Subject"] = subject
            msg["From"] = sender
            msg["To"] = email_to
            msg.attach(MIMEText(body, "plain"))

            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12) as server:
                    if smtp_user and smtp_pass:
                        server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
                    server.starttls()
                    if smtp_user and smtp_pass:
                        server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            logger.info(f"Sent NZ alert email notification to {email_to}.")
        except Exception as ee:
            logger.warning(f"Failed to send NZ alert email: {ee}")

    def notify_credits_exhausted(self, query: str = ""):
        now = time.time()
        should_send_external = (now - self.last_alert_time >= 1800) or not self.alert_active
        self.last_alert_time = now
        self.alert_active = True

        logger.error(
            "\n" + "=" * 80 + "\n"
            f"  [ALERT] ALL SERPER API CREDITS EXHAUSTED (NZ Harvester)!\n"
            f"  Harvester is PAUSED on query: \"{query}\"\n"
            f"  Update SERPER_API_KEY / SERPER_API_KEYS in .env to resume automatically.\n"
            + "=" * 80
        )

        self._record_heartbeat(
            status="CREDITS_EXHAUSTED",
            details={
                "alert": "CREDITS_EXHAUSTED",
                "message": "All Serper API keys exhausted. Update SERPER_API_KEY in .env",
                "paused_at": datetime.now(timezone.utc).isoformat(),
                "query": query,
            },
        )

        if not should_send_external:
            return

        body = (
            "Hello,\n\n"
            "All configured Serper API keys have exhausted their credits while running the NZ harvester.\n\n"
            f"Query: {query}\n"
            f"Timestamp: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}\n\n"
            "ACTION REQUIRED:\n"
            "Update SERPER_API_KEY in your .env file. The NZ harvester will auto-detect and resume.\n\n"
            "- New Zealand Lead Harvester"
        )
        self._send_alert_email("[NZ Leads Alert] Serper API Credits Exhausted", body)

    def notify_credits_restored(self):
        if not self.alert_active:
            return
        self.alert_active = False
        logger.info("[RESUMED] New Serper API key detected with active credits! Resuming NZ harvesting.")
        self._record_heartbeat(
            status="running",
            details={"status": "active", "message": "Key replaced, NZ harvester running"},
        )
        self._send_alert_email(
            "[NZ Leads Resolved] Serper API Key Updated & NZ Harvester Resumed",
            f"Active Serper key detected at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}. NZ harvester resumed.",
        )

    def get_api_keys(self) -> List[str]:
        load_dotenv(override=True)
        single_key = (os.getenv("SERPER_API_KEY") or "").strip()
        multi_keys = (os.getenv("SERPER_API_KEYS") or "").strip()
        raw_keys = single_key if single_key else multi_keys
        return [k.strip("'\"\r\n ") for k in re.split(r"[,;\n]", raw_keys) if k.strip("'\"\r\n ")]

    def query_google_places(
        self, trade: str, city: str, region_code: str, region_name: str
    ) -> Optional[List[Dict[str, Any]]]:
        keys = self.get_api_keys()
        query = build_nz_query(trade, city, region_name)
        if not keys:
            logger.warning("No SERPER_API_KEY or SERPER_API_KEYS found in .env.")
            self.notify_credits_exhausted(query)
            return None

        payload = json.dumps({
            "q": query,
            "gl": "nz",
            "hl": "en",
        })

        for key_idx, key in enumerate(keys):
            headers = {
                "X-API-KEY": key,
                "Content-Type": "application/json",
            }
            try:
                r = httpx.post(SERPER_MAPS_URL, headers=headers, content=payload, timeout=12)
                if r.status_code == 200:
                    data = r.json()
                    places = data.get("places", [])
                    self._save_completed_query(query, places_count=len(places))
                    self.session_queries_count += 1
                    self.notify_credits_restored()
                    return places
                elif r.status_code == 400 and "not enough credits" in r.text.lower():
                    logger.warning(
                        f"[CREDITS EXHAUSTED] Key #{key_idx + 1} ({key[:6]}...{key[-4:]}) has 0 credits. Rotating..."
                    )
                    continue
                elif r.status_code in (401, 403) or "unauthorized" in r.text.lower() or "invalid api key" in r.text.lower():
                    logger.error(f"[INVALID KEY] Key #{key_idx + 1} ({key[:6]}...) is invalid: {r.text[:200]}")
                    continue
                else:
                    logger.warning(f"Serper API Maps returned HTTP {r.status_code} on key #{key_idx + 1}: {r.text[:200]}")
            except Exception as e:
                logger.error(f"Serper API Maps request failed for '{query}' on key #{key_idx + 1}: {e}")

        logger.warning(f"[ALL KEYS EXHAUSTED] All {len(keys)} Serper keys have exhausted their credits.")
        self.notify_credits_exhausted(query)
        return None

    def _find_existing_business_id(
        self,
        place_id: Optional[str] = None,
        cid: Optional[str] = None,
        phone: Optional[str] = None,
        domain: Optional[str] = None,
    ) -> Optional[int]:
        """Dedupe lookup order: Google place_id -> cid -> normalized phone -> domain."""
        if place_id:
            res = self.execute_sql(f"SELECT id FROM businesses WHERE place_id = {escape_sql(place_id)} LIMIT 1;")
            if res:
                return res[0][0]
        if cid:
            res = self.execute_sql(f"SELECT id FROM businesses WHERE cid = {escape_sql(cid)} LIMIT 1;")
            if res:
                return res[0][0]
        if phone:
            res = self.execute_sql(f"SELECT id FROM businesses WHERE phone_e164 = {escape_sql(phone)} LIMIT 1;")
            if res:
                return res[0][0]
        if domain:
            res = self.execute_sql(f"SELECT id FROM businesses WHERE domain = {escape_sql(domain.lower())} LIMIT 1;")
            if res:
                return res[0][0]
        return None

    def harvest_place(
        self,
        place: Dict[str, Any],
        trade: str,
        default_city: str,
        default_region: str,
    ) -> Dict[str, Any]:
        raw_name = (place.get("title") or "").strip()
        if not raw_name:
            return {"status": "filtered", "has_nz_mobile": False}

        name = clean_biz_title(raw_name) or raw_name
        place_id = (place.get("placeId") or place.get("place_id") or "").strip() or None
        cid = str(place.get("cid")).strip() if place.get("cid") else None

        raw_phone = place.get("phoneNumber", "")
        norm_phone = normalize_nz_phone(raw_phone) if raw_phone else None

        raw_website = place.get("website", "")
        domain = extract_nz_domain(raw_website) if raw_website else None
        website = raw_website if domain else None

        # High Quality Gate: valid NZ phone OR dedicated non-platform business website
        if not norm_phone and not website:
            return {"status": "filtered", "has_nz_mobile": False}

        # Fast in-memory dedupe check: place_id -> cid -> phone -> domain
        if place_id and place_id in self.seen_place_ids:
            return {"status": "skipped", "has_nz_mobile": False}
        if cid and cid in self.seen_cids:
            return {"status": "skipped", "has_nz_mobile": False}
        if norm_phone and norm_phone in self.seen_phones:
            return {"status": "skipped", "has_nz_mobile": False}
        if domain and domain.lower() in self.seen_domains:
            return {"status": "skipped", "has_nz_mobile": False}

        address = place.get("address", "")
        suburb, region_code, postcode = parse_nz_address(
            address,
            default_region=default_region,
            default_city=default_city,
        )

        # Website deep crawl for NZ mobile, email, social links, and deterministic owner extraction
        published_email: Optional[str] = None
        crawled_mobile: Optional[str] = None
        crawled_phone: Optional[str] = None
        website_live = False
        social_links: Dict[str, str] = {}
        facebook_url: Optional[str] = None
        nzbn: Optional[str] = None

        owner_name_full: Optional[str] = None
        owner_display_name: Optional[str] = None
        owner_role: Optional[str] = None
        owner_source: Optional[str] = None
        owner_evidence_quote: Optional[str] = None
        owner_evidence_url: Optional[str] = None
        owner_verified = False

        if website:
            try:
                crawl_res = self.crawler.crawl_site(website)
                website_live = bool(crawl_res.get("website_live")) or crawl_res.get("pages_crawled", 0) > 0

                for p in crawl_res.get("phones", []):
                    if is_nz_mobile(p):
                        crawled_mobile = p
                        break
                    elif not crawled_phone:
                        crawled_phone = p

                for em in crawl_res.get("emails", []):
                    if not any(em.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".css", ".js", ".svg")):
                        published_email = em.lower()
                        break

                social_links = crawl_res.get("social_links") or {}
                facebook_url = social_links.get("facebook")

                found_nzbns = crawl_res.get("found_nzbns") or []
                if found_nzbns:
                    nzbn = found_nzbns[0]

                # Deterministic zero-LLM founder extraction
                extracted = self.founder_extractor.extract_founder(
                    page_text=crawl_res.get("about_text") or crawl_res.get("all_text", ""),
                    source_url=website,
                    business_name=name,
                    footer_texts=crawl_res.get("footer_texts", []),
                    meta_authors=crawl_res.get("meta_authors", []),
                    json_ld_persons=crawl_res.get("json_ld_persons", []),
                )
                if isinstance(extracted, dict):
                    extracted_list = [extracted]
                elif isinstance(extracted, list):
                    extracted_list = extracted
                else:
                    extracted_list = []

                if extracted_list:
                    first_owner = extracted_list[0]
                    cand_name = first_owner.get("founder_name")
                    if cand_name:
                        owner_name_full = cand_name
                        owner_display_name = derive_display_name(cand_name)
                        owner_role = first_owner.get("founder_role") or "Owner"
                        owner_source = first_owner.get("source") or "website_crawl"
                        owner_evidence_quote = first_owner.get("evidence_quote") or ""
                        owner_evidence_url = first_owner.get("founder_source_url") or website
                        owner_verified = True
            except Exception as e:
                logger.debug(f"NZ website crawl error for {website}: {e}")

        # Choose best primary phone: prioritize direct NZ mobile (+642...)
        primary_phone = crawled_mobile or norm_phone or crawled_phone
        has_mobile = bool(primary_phone and is_nz_mobile(primary_phone))

        # Score using NZ-specific scorer (no AU ABN penalty)
        score_obj = {
            "email_published": published_email,
            "email_status": "valid" if published_email else None,
            "phone_e164": primary_phone,
            "phone_valid": bool(primary_phone),
            "website": website,
            "website_live": website_live,
            "founder_name": owner_name_full,
            "founder_source_url": owner_evidence_url,
            "evidence_quote": owner_evidence_quote,
            "owner_verified": owner_verified,
            "nzbn": nzbn,
        }
        score, tier, _ = calculate_nz_lead_score(score_obj)

        norm_name = clean_nz_biz_name(name, trade=trade)
        phone_type = "NZ Mobile Number (+642)" if has_mobile else ("Landline/Office" if primary_phone else None)
        lead_stage = "enriched" if (published_email or primary_phone) else "discovered"
        trust_level = "verified"

        try:
            if primary_phone and primary_phone in self.seen_phones:
                return {"status": "skipped", "has_nz_mobile": False}

            existing_id = self._find_existing_business_id(
                place_id=place_id,
                cid=cid,
                phone=primary_phone,
                domain=domain,
            )
            if existing_id:
                if place_id:
                    self.seen_place_ids.add(place_id)
                if cid:
                    self.seen_cids.add(cid)
                if primary_phone:
                    self.seen_phones.add(primary_phone)
                if domain:
                    self.seen_domains.add(domain.lower())
                return {"status": "skipped", "has_nz_mobile": False}

            source_names_arr = (
                "ARRAY['google_maps', 'website_crawl', 'serper', 'nz_harvester']"
                if (published_email or crawled_mobile or website_live)
                else "ARRAY['google_maps', 'serper', 'nz_harvester']"
            )
            social_links_val = json.dumps(social_links) if social_links else None

            # NOTE: website_crawled_at and gemini_enriched_at are set to CURRENT_TIMESTAMP
            # so untouched running AU enrichment workers skip NZ rows and cannot overwrite
            # NZ phone numbers or downgrade NZ tiers.
            # abn and abn_status are strictly NULL (never query AU ABR for NZ businesses).
            insert_sql = f"""
                INSERT INTO businesses (
                    country,
                    business_name, normalized_name, trading_name, entity_type,
                    abn, abn_status, state, suburb, postcode, address, trade,
                    phone_e164, phone_type, has_mobile, website, domain, website_live,
                    email_published, email_status,
                    social_links, facebook_url,
                    owner_name_full, owner_display_name, owner_role, owner_source, owner_verified,
                    score, tier, lead_stage, trust_level, source_names,
                    place_id, cid,
                    website_crawled_at, gemini_enriched_at,
                    created_at, updated_at, last_enriched_at
                ) VALUES (
                    'NZ',
                    {escape_sql(name)}, {escape_sql(norm_name)}, {escape_sql(name)}, 'New Zealand Business',
                    NULL, NULL, {escape_sql(region_code)}, {escape_sql(suburb)}, {escape_sql(postcode)}, {escape_sql(address)}, {escape_sql(trade)},
                    {escape_sql(primary_phone)}, {escape_sql(phone_type)}, {escape_sql(has_mobile)}, {escape_sql(website)}, {escape_sql(domain)}, {escape_sql(website_live)},
                    {escape_sql(published_email)}, {escape_sql('Valid (syntax passed)' if published_email else None)},
                    {escape_sql(social_links_val)}, {escape_sql(facebook_url)},
                    {escape_sql(owner_name_full)}, {escape_sql(owner_display_name)}, {escape_sql(owner_role)}, {escape_sql(owner_source)}, {escape_sql(owner_verified)},
                    {score}, {escape_sql(tier)}, {escape_sql(lead_stage)}, {escape_sql(trust_level)}, {source_names_arr},
                    {escape_sql(place_id)}, {escape_sql(cid)},
                    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP,
                    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                )
                ON CONFLICT DO NOTHING
                RETURNING id;
            """
            res = self.execute_sql(insert_sql)
            if not res:
                return {"status": "skipped", "has_nz_mobile": False}

            biz_id = res[0][0]

            if place_id:
                self.seen_place_ids.add(place_id)
            if cid:
                self.seen_cids.add(cid)
            if domain:
                self.seen_domains.add(domain.lower())
            if primary_phone:
                self.seen_phones.add(primary_phone)

            evidence_url = website or (
                f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(name + ' ' + address)}"
            )
            if primary_phone:
                self.execute_sql(f"""
                    INSERT INTO evidence (business_id, field, value, source_name, source_url, confidence, retrieved_at)
                    VALUES ({biz_id}, 'phone_e164', {escape_sql(primary_phone)}, 'google_maps_nz', {escape_sql(evidence_url)}, 1.0, CURRENT_TIMESTAMP);
                """)
            if published_email:
                self.execute_sql(f"""
                    INSERT INTO evidence (business_id, field, value, source_name, source_url, confidence, retrieved_at)
                    VALUES ({biz_id}, 'email_published', {escape_sql(published_email)}, 'website_crawl', {escape_sql(website)}, 1.0, CURRENT_TIMESTAMP);
                """)
            if owner_verified and owner_display_name:
                self.execute_sql(f"""
                    INSERT INTO evidence (business_id, field, value, source_name, source_url, confidence, retrieved_at)
                    VALUES ({biz_id}, 'founder_name', {escape_sql(owner_name_full)}, {escape_sql(owner_source)}, {escape_sql(owner_evidence_url)}, 0.85, CURRENT_TIMESTAMP);
                """)
                self.execute_sql(f"""
                    INSERT INTO owners (business_id, name_full, display_name, role, source, evidence_quote, evidence_url, verified, created_at)
                    VALUES ({biz_id}, {escape_sql(owner_name_full)}, {escape_sql(owner_display_name)}, {escape_sql(owner_role)}, {escape_sql(owner_source)}, {escape_sql(owner_evidence_quote)}, {escape_sql(owner_evidence_url)}, TRUE, CURRENT_TIMESTAMP)
                    ON CONFLICT DO NOTHING;
                """)

            mob_flag = "[+642 MOBILE]" if has_mobile else "[PHONE]"
            email_flag = f"[EMAIL: {published_email}]" if published_email else ""
            owner_flag = f"[OWNER: {owner_display_name}]" if owner_display_name else ""
            logger.info(
                f"[NZ INSERTED] #{biz_id} | {name} ({region_code}) | {trade.upper()} | "
                f"{tier} (Score: {score}) | {mob_flag} {primary_phone or 'No phone'} {email_flag} {owner_flag}"
            )
            return {"status": "inserted", "has_nz_mobile": has_mobile, "id": biz_id}
        except Exception as e:
            logger.error(f"DB error saving NZ lead '{name}': {e}")
            return {"status": "error", "has_nz_mobile": False}

    def run_continuous_harvest(
        self,
        once: bool = False,
        limit_queries: int = 0,
        dry_run: bool = False,
    ):
        active_trades, active_cities, mode_label = get_nz_harvest_grid(self.mode)
        logger.info("=" * 80)
        logger.info(f"   NEW ZEALAND PARALLEL LEAD HARVESTER (MODE: {mode_label.upper()}, DRY_RUN: {dry_run})")
        logger.info("=" * 80)
        logger.info(
            f"Targeting {len(active_trades)} Niches across {len(active_cities)} Cities "
            f"({len(active_trades) * len(active_cities)} cells)."
        )
        logger.info(f"Already completed {len(self.completed_queries)} unique NZ search markets.")
        logger.info("=" * 80)

        queries_executed = 0
        cycle = 0

        while True:
            cycle += 1
            active_trades, active_cities, mode_label = get_nz_harvest_grid(self.mode)
            logger.info(f"\n--- Starting NZ Harvest Cycle #{cycle} [mode={mode_label}] ---")
            if not dry_run:
                self._record_heartbeat(
                    status="running",
                    details={"mode": mode_label, "cycle": cycle, "session_queries": self.session_queries_count},
                )

            for city_obj in active_cities:
                city = city_obj["city"]
                region_code = city_obj["state"]
                region_name = city_obj["region"]

                for trade in active_trades:
                    if limit_queries > 0 and queries_executed >= limit_queries:
                        logger.info(f"Reached --limit-queries={limit_queries}. Stopping NZ harvester cleanly.")
                        return

                    query = build_nz_query(trade, city, region_name)
                    if query in self.completed_queries:
                        continue

                    if dry_run:
                        logger.info(f"[DRY-RUN] Would query Serper (gl=nz): '{query}'")
                        queries_executed += 1
                        continue

                    while is_nz_engine_paused():
                        logger.info("[PAUSED] NZ Harvester is paused. Standing by...")
                        self._record_heartbeat(status="paused", details={"query": query})
                        time.sleep(5)

                    # Independent daily credit quota for NZ harvester (default 800/day; set 0 for unlimited)
                    load_dotenv(override=True)
                    max_queries_str = os.getenv("SERPER_NZ_DAILY_MAX_QUERIES") or os.getenv("SERPER_NZ_MAX_QUERIES") or "800"
                    try:
                        max_queries = int(max_queries_str.strip())
                    except (ValueError, AttributeError):
                        max_queries = 800

                    if max_queries > 0:
                        today_count = self.get_today_queries_count()
                        if today_count >= max_queries:
                            logger.info("=" * 80)
                            logger.info(
                                f"  [NZ DAILY CREDIT CAP REACHED] {today_count}/{max_queries} NZ Serper queries today."
                            )
                            logger.info("  Standing by until next UTC day or until SERPER_NZ_DAILY_MAX_QUERIES is raised.")
                            logger.info("=" * 80)
                            self._record_heartbeat(
                                status="daily_cap_reached",
                                details={"today_count": today_count, "max_queries": max_queries},
                            )
                            if once:
                                return
                            while True:
                                load_dotenv(override=True)
                                try:
                                    env_val = os.getenv("SERPER_NZ_DAILY_MAX_QUERIES") or os.getenv("SERPER_NZ_MAX_QUERIES") or "800"
                                    new_max = int(env_val.strip())
                                except (ValueError, AttributeError):
                                    new_max = 800
                                current_today = self.get_today_queries_count()
                                if new_max == 0 or current_today < new_max:
                                    logger.info(f"[RESUMING] NZ quota available ({current_today}/{new_max or 'unlimited'}).")
                                    break
                                time.sleep(30)

                    today_so_far = self.get_today_queries_count()
                    cap_info = f" [NZ Today: {today_so_far + 1}/{max_queries}]" if max_queries > 0 else ""
                    logger.info(f"Fetching NZ Google Places{cap_info}: {trade} in {city}, {region_name}...")
                    places = self.query_google_places(
                        trade=trade,
                        city=city,
                        region_code=region_code,
                        region_name=region_name,
                    )
                    while places is None:
                        logger.info("NZ Harvester on standby: waiting 15s for active Serper key...")
                        time.sleep(15)
                        places = self.query_google_places(
                            trade=trade,
                            city=city,
                            region_code=region_code,
                            region_name=region_name,
                        )

                    queries_executed += 1
                    logger.info(f"-> Serper (gl=nz) returned {len(places)} listings for {trade} in {city}.")
                    new_inserted = 0
                    skipped_existing = 0
                    new_with_nz_mobile = 0

                    for place in places:
                        res = self.harvest_place(
                            place,
                            trade=trade,
                            default_city=city,
                            default_region=region_code,
                        ) or {}
                        st = res.get("status")
                        if st == "inserted":
                            new_inserted += 1
                            if res.get("has_nz_mobile"):
                                new_with_nz_mobile += 1
                        elif st == "skipped":
                            skipped_existing += 1
                        time.sleep(0.5)

                    self._log_query_yield(
                        trade=trade,
                        city=city,
                        state=region_code,
                        results_returned=len(places),
                        new_inserted=new_inserted,
                        skipped_existing=skipped_existing,
                        new_with_nz_mobile=new_with_nz_mobile,
                        credits_used=1,
                    )
                    self._record_heartbeat(
                        status="running",
                        details={
                            "mode": mode_label,
                            "last_query": query,
                            "session_queries": self.session_queries_count,
                        },
                    )
                    logger.info(
                        f"   [NZ YIELD] {trade} | {city} ({region_code}): returned={len(places)}, "
                        f"new={new_inserted}, skipped={skipped_existing}, nz_mobile={new_with_nz_mobile}"
                    )
                    time.sleep(1.0)

            if once or dry_run:
                logger.info("Single pass complete. Exiting cleanly.")
                return

            logger.info("NZ sweep completed. Pausing 60 seconds before next pass...")
            time.sleep(60)


def main():
    parser = argparse.ArgumentParser(description="Parallel New Zealand Google Maps Serper Harvester")
    parser.add_argument(
        "--mode",
        choices=["pilot", "legacy", "full"],
        default=None,
        help="Harvest grid mode (defaults to NZ_HARVEST_MODE env var or 'pilot').",
    )
    parser.add_argument("--once", action="store_true", help="Run a single sweep and exit.")
    parser.add_argument("--limit-queries", type=int, default=0, help="Stop after N Serper queries (0 = unlimited).")
    parser.add_argument("--dry-run", action="store_true", help="Log planned queries without calling Serper or Postgres.")
    args = parser.parse_args()

    harvester = SerperLeadHarvesterNZ(mode=args.mode, connect_db=not args.dry_run)
    harvester.run_continuous_harvest(
        once=args.once,
        limit_queries=args.limit_queries,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
