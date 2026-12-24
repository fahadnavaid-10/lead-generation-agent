#!/usr/bin/env python3
"""
Serper Pilot & Expansion Yield Report
Prints per-trade metrics from `serper_yield_log` sorted by new leads per credit:
  - trade
  - queries
  - new leads
  - new leads per credit
  - % with 04 mobile
"""

import os
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

import pg8000.native


def get_pg_connection():
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL missing in .env")
    parsed = urllib.parse.urlparse(db_url)
    return pg8000.native.Connection(
        user=parsed.username,
        password=parsed.password,
        host=parsed.hostname,
        port=parsed.port or 5432,
        database=parsed.path[1:],
        ssl_context=True,
    )


def print_yield_report():
    conn = get_pg_connection()
    try:
        exists = conn.run(
            "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'serper_yield_log');"
        )[0][0]
        if not exists:
            print("Table 'serper_yield_log' does not exist yet. Run google_serper_harvester.py first.")
            return

        rows = conn.run("""
            SELECT
                trade,
                COUNT(*) AS queries,
                COALESCE(SUM(credits_used), 0) AS credits_used,
                COALESCE(SUM(results_returned), 0) AS results_returned,
                COALESCE(SUM(new_inserted), 0) AS new_leads,
                COALESCE(SUM(skipped_existing), 0) AS skipped_existing,
                COALESCE(SUM(new_with_au_mobile), 0) AS new_with_au_mobile,
                CASE
                    WHEN COALESCE(SUM(credits_used), 0) > 0
                    THEN SUM(new_inserted)::float / SUM(credits_used)
                    ELSE 0.0
                END AS leads_per_credit,
                CASE
                    WHEN COALESCE(SUM(new_inserted), 0) > 0
                    THEN (SUM(new_with_au_mobile)::float * 100.0) / SUM(new_inserted)
                    ELSE 0.0
                END AS mobile_pct
            FROM serper_yield_log
            GROUP BY trade
            ORDER BY leads_per_credit DESC, new_leads DESC;
        """)

        if not rows:
            print("No rows in 'serper_yield_log' yet.")
            return

        header = (
            f"{'Trade':<28} {'Queries':>8} {'Credits':>8} {'New Leads':>10} "
            f"{'Skipped':>8} {'Leads/Credit':>13} {'04 Mobile %':>12}"
        )
        print("=" * len(header))
        print("  SERPER YIELD REPORT (PER TRADE)")
        print("=" * len(header))
        print(header)
        print("-" * len(header))

        tot_q = tot_c = tot_new = tot_skip = tot_mob = 0
        for r in rows:
            trade, q, cred, _res, new_l, skip_l, mob_l, lpc, mob_pct = r
            tot_q += int(q)
            tot_c += int(cred)
            tot_new += int(new_l)
            tot_skip += int(skip_l)
            tot_mob += int(mob_l)
            print(
                f"{str(trade):<28} {int(q):>8} {int(cred):>8} {int(new_l):>10} "
                f"{int(skip_l):>8} {float(lpc):>13.2f} {float(mob_pct):>11.1f}%"
            )

        tot_lpc = (tot_new / tot_c) if tot_c > 0 else 0.0
        tot_mob_pct = (tot_mob * 100.0 / tot_new) if tot_new > 0 else 0.0
        print("-" * len(header))
        print(
            f"{'TOTAL':<28} {tot_q:>8} {tot_c:>8} {tot_new:>10} "
            f"{tot_skip:>8} {tot_lpc:>13.2f} {tot_mob_pct:>11.1f}%"
        )
        print("=" * len(header))
    finally:
        conn.close()


if __name__ == "__main__":
    print_yield_report()
