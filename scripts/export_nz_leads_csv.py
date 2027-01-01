"""Standalone CSV exporter for New Zealand leads stored in Postgres (`country = 'NZ'`).

Reads from the configured `DATABASE_URL` via `app.pg.connect` (imported lazily so
formatting helpers remain unit-testable without `pg8000`). Leaves all AU files untouched.

Usage:
    .venv/bin/python scripts/export_nz_leads_csv.py
    .venv/bin/python scripts/export_nz_leads_csv.py --tier premium --only-mobile
    .venv/bin/python scripts/export_nz_leads_csv.py --region AKL -o exports/auckland_nz.csv
"""

import argparse
import csv
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except Exception:
    pass

CSV_HEADERS = [
    "ID",
    "Company Name",
    "Contact Name",
    "Role",
    "Trade",
    "Phone",
    "Mobile",
    "Email",
    "Website",
    "Facebook URL",
    "Address",
    "Suburb",
    "Region",
    "Postcode",
    "Country",
    "Timezone",
    "Tier",
    "Score",
    "Created At",
]

DB_COLUMNS = [
    "id",
    "business_name",
    "owner_name_full",
    "owner_display_name",
    "owner_role",
    "owner_verified",
    "trade",
    "phone_e164",
    "has_mobile",
    "email_published",
    "website",
    "facebook_url",
    "address",
    "suburb",
    "state",
    "postcode",
    "country",
    "tier",
    "score",
    "created_at",
]


def get_nz_timezone() -> str:
    """Returns current NZ timezone abbreviation ('NZDT' or 'NZST')."""
    try:
        from zoneinfo import ZoneInfo

        tz_name = datetime.now(ZoneInfo("Pacific/Auckland")).tzname() or ""
        if tz_name in ("NZDT", "NZST"):
            return tz_name
    except Exception:
        pass
    month = datetime.now(timezone.utc).month
    return "NZDT" if (month >= 10 or month <= 3) else "NZST"


def format_nz_row(row: Dict[str, Any], tz_label: Optional[str] = None) -> List[Any]:
    """Formats a single DB row dict into the standardized CSV output row."""
    phone = str(row.get("phone_e164") or "").strip()
    is_mobile = bool(row.get("has_mobile")) or phone.startswith("+642")
    contact_name = str(row.get("owner_name_full") or row.get("owner_display_name") or "").strip()
    created_at = row.get("created_at")
    if isinstance(created_at, datetime):
        created_str = created_at.isoformat(sep=" ", timespec="seconds")
    else:
        created_str = str(created_at or "").strip()

    return [
        row.get("id", ""),
        str(row.get("business_name") or "").strip(),
        contact_name,
        str(row.get("owner_role") or "").strip(),
        str(row.get("trade") or "").strip(),
        phone,
        "Yes" if is_mobile else "No",
        str(row.get("email_published") or "").strip(),
        str(row.get("website") or "").strip(),
        str(row.get("facebook_url") or "").strip(),
        str(row.get("address") or "").strip(),
        str(row.get("suburb") or "").strip(),
        str(row.get("state") or "").strip(),
        str(row.get("postcode") or "").strip(),
        str(row.get("country") or "NZ").strip().upper(),
        tz_label or get_nz_timezone(),
        str(row.get("tier") or "Low").strip(),
        row.get("score") if row.get("score") is not None else 0,
        created_str,
    ]


def write_nz_leads_csv(rows: List[Dict[str, Any]], output_path: Path, tz_label: Optional[str] = None) -> Path:
    """Writes NZ lead rows to an Excel-safe UTF-8 with BOM CSV file."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tz = tz_label or get_nz_timezone()
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_HEADERS)
        for row in rows:
            writer.writerow(format_nz_row(row, tz_label=tz))
    return output_path


def _sql_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def fetch_nz_leads(
    tier: str = "all",
    only_mobile: bool = False,
    region: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Fetches matching New Zealand leads from Postgres using lazy `app.pg.connect`."""
    from app.pg import connect as pg_connect

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL missing in .env")

    conditions = ["COALESCE(country, 'AU') = 'NZ'"]

    tier_norm = (tier or "all").strip().lower()
    if tier_norm == "premium":
        conditions.append("tier IN ('Premium', 'Premium A', 'Premium B')")
    elif tier_norm == "standard":
        conditions.append("tier = 'Standard'")
    elif tier_norm == "low":
        conditions.append("(tier = 'Low' OR tier IS NULL)")
    elif tier_norm != "all":
        raise ValueError(f"Unsupported --tier value: {tier}")

    if only_mobile:
        conditions.append("(COALESCE(has_mobile, FALSE) = TRUE OR phone_e164 LIKE '+642%')")

    if region and region.strip().lower() != "all":
        conditions.append(f"UPPER(TRIM(COALESCE(state, ''))) = {_sql_quote(region.strip().upper())}")

    sql = f"""
        SELECT {', '.join(DB_COLUMNS)}
        FROM businesses
        WHERE {' AND '.join(conditions)}
        ORDER BY owner_verified DESC NULLS LAST, has_mobile DESC NULLS LAST, score DESC NULLS LAST, id DESC;
    """

    pg = pg_connect(db_url)
    try:
        raw_rows = pg.run(sql)
    finally:
        pg.close()

    return [dict(zip(DB_COLUMNS, r)) for r in raw_rows]


def summarize_nz_leads(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Computes concise breakdown stats for console reporting."""
    tier_counts = Counter(str(r.get("tier") or "Low").strip() for r in rows)
    region_counts = Counter(str(r.get("state") or "Unknown").strip().upper() for r in rows)
    with_mobile = sum(
        1 for r in rows if bool(r.get("has_mobile")) or str(r.get("phone_e164") or "").startswith("+642")
    )
    with_email = sum(1 for r in rows if str(r.get("email_published") or "").strip())
    with_owner = sum(
        1
        for r in rows
        if bool(r.get("owner_verified"))
        or str(r.get("owner_name_full") or r.get("owner_display_name") or "").strip()
    )
    return {
        "total": len(rows),
        "tier_counts": dict(tier_counts),
        "with_mobile": with_mobile,
        "with_email": with_email,
        "with_owner": with_owner,
        "top_regions": region_counts.most_common(10),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export New Zealand leads from Postgres to CSV.")
    default_name = f"exports/nz_leads_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.csv"
    parser.add_argument("-o", "--output", default=default_name, help=f"Output CSV path (default: {default_name})")
    parser.add_argument(
        "--tier",
        choices=["all", "premium", "standard", "low"],
        default="all",
        help="Filter by lead tier (default: all)",
    )
    parser.add_argument("--only-mobile", action="store_true", help="Export only leads with NZ mobile (+642)")
    parser.add_argument("--region", default=None, help="Filter by NZ region code (e.g. AKL, WGN, CAN)")
    args = parser.parse_args()

    rows = fetch_nz_leads(tier=args.tier, only_mobile=args.only_mobile, region=args.region)
    out_path = write_nz_leads_csv(rows, Path(args.output))
    stats = summarize_nz_leads(rows)
    tc = stats["tier_counts"]

    print("=" * 65)
    print(f"Exported {stats['total']} NZ leads to: {out_path}")
    print("=" * 65)
    print(f"  Premium A      : {tc.get('Premium A', 0)}")
    print(f"  Premium B      : {tc.get('Premium B', 0)}")
    print(f"  Standard       : {tc.get('Standard', 0)}")
    print(f"  Low            : {tc.get('Low', 0)}")
    print(f"  With NZ Mobile : {stats['with_mobile']}")
    print(f"  With Email     : {stats['with_email']}")
    print(f"  With Owner     : {stats['with_owner']}")
    if stats["top_regions"]:
        print("  Top Regions    : " + ", ".join(f"{r}={c}" for r, c in stats["top_regions"]))
    print("=" * 65)


if __name__ == "__main__":
    main()
