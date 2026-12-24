import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.facebook_report import page_stats, warnings

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def rows(**counts):
    out = []
    for status, n in counts.items():
        for _ in range(n):
            r = {"status": status, "phones": [], "emails": []}
            if status == "matched":
                r.update(phones=["0412 345 678"], emails=["a@b.com.au"])
            out.append(r)
    return out


def test_page_stats_counts_contacts_on_matched_pages_only():
    s = page_stats(rows(matched=3, rejected=1, unavailable=2, login_wall=1))
    assert (s["read"], s["loaded"], s["matched"], s["with_mobile"], s["with_email"]) == (7, 4, 3, 3, 3)


def test_healthy_day_has_no_warnings():
    w = [("Last 24 hours", page_stats(rows(matched=40, unavailable=5, rejected=3)))]
    assert warnings(w, NOW - timedelta(hours=2), NOW, 900, None) == []


def test_login_walls_layout_change_and_poor_matching_are_flagged():
    walls = warnings([("Day", page_stats(rows(matched=20, login_wall=30)))], NOW, NOW, 10, None)
    assert any("login wall" in x for x in walls)
    layout = warnings([("Day", page_stats(rows(matched=20, no_intro=10)))], NOW, NOW, 10, None)
    assert any("layout" in x for x in layout)
    poor = warnings([("Day", page_stats(rows(matched=10, rejected=20)))], NOW, NOW, 10, None)
    assert any("matched their lead" in x for x in poor)


def test_stalled_job_is_flagged_unless_paused_after_a_block():
    quiet = warnings([], NOW - timedelta(hours=30), NOW, 500, None)
    assert quiet and "No pages read" in quiet[0]
    paused = warnings([], NOW - timedelta(hours=30), NOW, 500, NOW + timedelta(hours=5))
    assert len(paused) == 1 and "paused" in paused[0]
    assert warnings([], NOW - timedelta(hours=30), NOW, 0, None) == []


def test_small_windows_are_not_judged():
    assert warnings([("Day", page_stats(rows(login_wall=5)))], NOW, NOW, 10, None) == []
