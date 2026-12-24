import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import enrich_facebook_pages as pages
from scripts import find_facebook_links as links


@pytest.mark.parametrize("html,expected", [
    ('<a href="https://www.facebook.com/smithplumbing/">', "https://www.facebook.com/smithplumbing/"),
    ('<a href="https://m.facebook.com/profile.php?id=123&amp;ref=x">', "https://www.facebook.com/profile.php?id=123"),
    (r'{"sameAs":["https:\/\/www.facebook.com\/smithplumbing"]}', "https://www.facebook.com/smithplumbing/"),
    ('<a href="https://www.facebook.com/sharer/sharer.php?u=x">', None),
    ('<img src="https://www.facebook.com/tr?id=1&ev=PageView">', None),
    ('<a href="https://www.facebook.com/wix">', None),
    ('<html xmlns:fb="http://www.facebook.com/2008/fbml">', None),
    ("", None),
])
def test_find_facebook_link(html, expected):
    assert links.find_facebook_link(html, "Smith Plumbing Pty Ltd") == expected


def test_prefers_the_business_over_its_web_designer():
    html = '<a href="https://facebook.com/coolwebagency"><a href="https://facebook.com/smithplumbing">'
    assert links.find_facebook_link(html, "Smith Plumbing") == "https://www.facebook.com/smithplumbing/"


def test_website_that_is_a_facebook_page_needs_no_request():
    lead = {"business_name": "X", "website": "https://www.facebook.com/brisbanemobilemechanics"}
    assert links.check_site(lead)["facebook_url"] == "https://www.facebook.com/brisbanemobilemechanics/"


def test_link_finder_retries_a_failed_site_once_and_last():
    leads = [{"id": i} for i in (1, 2, 3, 4)]
    history = [{"lead_id": 1, "status": "error"}, {"lead_id": 2, "status": "none"}] + [{"lead_id": 3, "status": "error"}] * 2
    assert [x["id"] for x in links.pending(leads, history)] == [4, 1]


def test_scraper_puts_failed_pages_last_and_gives_up_eventually():
    targets = [{"id": i} for i in (1, 2, 3, 4)]
    history = [{"lead_id": 1, "status": "error"}] + [{"lead_id": 2, "status": "login_wall"}] * 3 + [
        {"lead_id": 3, "status": "blocked"}] * 5
    assert [t["id"] for t in pages.pending(targets, history)] == [3, 4, 1]


def test_scraper_waits_a_day_after_a_block(monkeypatch, tmp_path):
    def row(hours):
        return {"lead_id": 1, "status": "blocked",
                "checked_at": (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()}
    assert pages.paused_until([row(25)]) is None
    assert pages.paused_until([row(25), row(1)]) is not None

    monkeypatch.setattr(pages, "RESULTS_FILE", tmp_path / "r.jsonl")
    pages.append_jsonl(pages.RESULTS_FILE, row(1))
    monkeypatch.setattr(pages, "load_targets", lambda: pytest.fail("must not start"))
    assert not pages.scrape(limit=5, delay=10, headed=False)


def test_a_stuck_job_is_restarted_for_the_leads_that_are_left(monkeypatch, tmp_path):
    progress, limits = tmp_path / "p.jsonl", []

    def fake_call(cmd):
        limits.append(cmd[cmd.index("--limit") + 1])
        for _ in range(4 if len(limits) == 1 else 6):
            pages.append_jsonl(progress, {"lead_id": 1, "status": "none"})
        return pages.STUCK_EXIT_CODE if len(limits) == 1 else 0

    monkeypatch.setattr(pages.subprocess, "call", fake_call)
    assert pages.run_with_restarts("x.py", [], 10, progress) == 0
    assert limits == ["10", "6"]
