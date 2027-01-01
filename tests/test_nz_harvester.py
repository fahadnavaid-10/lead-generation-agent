"""Unit tests for the parallel New Zealand Serper harvester, taxonomy, and utilities."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.nz_utils import (
    calculate_nz_lead_score,
    clean_nz_biz_name,
    extract_nz_domain,
    extract_nz_phones_from_html,
    is_nz_mobile,
    normalize_nz_phone,
    parse_nz_address,
    verify_nz_phone_number,
)
from scripts.google_serper_harvester_nz import SerperLeadHarvesterNZ, build_nz_query
from scripts.nz_taxonomy import (
    NZ_EXPANDED_LOCATIONS,
    NZ_EXPANDED_TRADES,
    NZ_NEW_LOCATIONS,
    NZ_NEW_TRADES,
    NZ_PILOT_CITIES,
    NZ_PILOT_TRADES,
    NZ_REGIONS,
    get_nz_harvest_grid,
)


def test_nz_phone_normalization_and_mobile_detection():
    # Valid NZ mobiles (9, 10, 11 local digits)
    assert normalize_nz_phone("021 123 456") == "+6421123456"
    assert normalize_nz_phone("027 123 4567") == "+64271234567"
    assert normalize_nz_phone("021 0123 4567") == "+642101234567"
    assert normalize_nz_phone("+64 22 456 7890") == "+64224567890"
    assert normalize_nz_phone("029 200 1234") == "+64292001234"

    assert is_nz_mobile("021 123 456") is True
    assert is_nz_mobile("+64271234567") is True
    assert is_nz_mobile("022 456 7890") is True
    assert is_nz_mobile("029 200 1234") is True

    # Valid NZ landlines and toll-free (NOT mobile)
    assert normalize_nz_phone("09 300 1234") == "+6493001234"
    assert normalize_nz_phone("03 366 1234") == "+6433661234"
    assert normalize_nz_phone("04 499 1234") == "+6444991234"
    assert normalize_nz_phone("07 838 1234") == "+6478381234"
    assert normalize_nz_phone("0800 123 456") == "+64800123456"
    assert normalize_nz_phone("0508 123 456") == "+64508123456"

    assert is_nz_mobile("09 300 1234") is False
    assert is_nz_mobile("03 366 1234") is False
    assert is_nz_mobile("04 499 1234") is False
    assert is_nz_mobile("0800 123 456") is False

    # Reject Australian +614 mobile numbers in NZ normalizer
    assert normalize_nz_phone("+61412345678") is None
    assert is_nz_mobile("+61412345678") is False

    ok, norm, ptype = verify_nz_phone_number("021 555 0199")
    assert ok is True
    assert norm == "+64215550199"
    assert ptype == "mobile"

    ok, norm, ptype = verify_nz_phone_number("09 555 0199")
    assert ok is True
    assert norm == "+6495550199"
    assert ptype == "landline"

    ok, norm, ptype = verify_nz_phone_number("0800 555 123")
    assert ok is True
    assert ptype == "toll_free"


def test_extract_nz_phones_from_html_sorts_mobiles_first():
    html = """
    <html><body>
      <a href="tel:+6493001234">Office</a>
      <p>Call free on 0800 123 456 or mobile 021 456 7890</p>
      <a href="tel:0279998888">Direct</a>
    </body></html>
    """
    phones = extract_nz_phones_from_html(html)
    assert "+64214567890" in phones
    assert "+64279998888" in phones
    assert "+6493001234" in phones
    assert "+64800123456" in phones
    # Mobiles must appear before landlines/toll-free
    first_non_mobile = next(i for i, p in enumerate(phones) if not is_nz_mobile(p))
    assert all(is_nz_mobile(p) for p in phones[:first_non_mobile])


def test_parse_nz_address_handles_regions_and_street_numbers():
    sub, reg, pc = parse_nz_address("1234 Great South Road, Penrose, Auckland 1061, New Zealand")
    assert reg == "AKL"
    assert sub == "Penrose"
    assert pc == "1061"  # NOT 1234 street number!

    sub, reg, pc = parse_nz_address("120 Lambton Quay, Wellington Central, Wellington 6011, New Zealand")
    assert reg == "WGN"
    assert pc == "6011"

    sub, reg, pc = parse_nz_address("45 Riccarton Road, Riccarton, Christchurch 8011, New Zealand")
    assert reg == "CAN"
    assert sub == "Riccarton"
    assert pc == "8011"

    sub, reg, pc = parse_nz_address("100 Victoria Street, Hamilton Central, Hamilton 3204, New Zealand")
    assert reg == "WKO"
    assert pc == "3204"

    sub, reg, pc = parse_nz_address("10 Shotover Street, Queenstown 9300, New Zealand")
    assert reg == "OTA"
    assert pc == "9300"


def test_extract_nz_domain_blocklist():
    # Blocked NZ and global directories
    assert extract_nz_domain("https://www.yellow.co.nz/y/test") is None
    assert extract_nz_domain("https://builderscrack.co.nz/tradies/abc") is None
    assert extract_nz_domain("https://www.trademe.co.nz/services") is None
    assert extract_nz_domain("https://www.nocowboys.co.nz/businesses/x") is None
    assert extract_nz_domain("https://finda.co.nz/business") is None
    assert extract_nz_domain("https://facebook.com/myplumber") is None

    # Legitimate NZ business domains allowed
    assert extract_nz_domain("https://www.kiwiplumbing.co.nz/contact") == "kiwiplumbing.co.nz"
    assert extract_nz_domain("http://southernelectrical.nz") == "southernelectrical.nz"


def test_clean_nz_biz_name():
    assert "new zealand" not in clean_nz_biz_name("Kiwi Plumbing New Zealand Limited", trade="plumber")
    assert "auckland" not in clean_nz_biz_name("Auckland Plumbing Services Pty Ltd", trade="plumber")


def test_calculate_nz_lead_score_tiers():
    # Premium A: NZ mobile + verified owner (no AU ABN needed)
    score, tier, breakdown = calculate_nz_lead_score({
        "phone_e164": "+64215551234",
        "phone_valid": True,
        "email_published": "info@kiwiplumbing.co.nz",
        "email_status": "valid",
        "website": "https://kiwiplumbing.co.nz",
        "website_live": True,
        "founder_name": "James Cooper",
        "founder_source_url": "https://kiwiplumbing.co.nz/about",
        "owner_verified": True,
        "nzbn": "9429000123456",
    })
    assert tier == "Premium A"
    assert breakdown["has_mobile"] is True
    assert breakdown["owner_verified"] is True
    assert score == 100

    # Premium B: NZ mobile only
    score, tier, breakdown = calculate_nz_lead_score({
        "phone_e164": "+64271234567",
        "phone_valid": True,
        "website": "https://examplebiz.co.nz",
        "website_live": False,
    })
    assert tier == "Premium B"
    assert breakdown["has_mobile"] is True
    assert breakdown["owner_verified"] is False
    assert score == 40

    # Standard: landline + published email (no mobile)
    score, tier, _ = calculate_nz_lead_score({
        "phone_e164": "+6493001234",
        "phone_valid": True,
        "email_published": "hello@examplebiz.co.nz",
        "email_status": "valid",
        "website": "https://examplebiz.co.nz",
        "website_live": True,
    })
    assert tier == "Standard"
    assert score == 70

    # Low: landline only, no email or website
    score, tier, _ = calculate_nz_lead_score({
        "phone_e164": "+6493001234",
        "phone_valid": True,
    })
    assert tier == "Low"
    assert score == 20


def test_nz_taxonomy_sanity():
    all_trades_lower = {t.lower() for t in NZ_EXPANDED_TRADES + NZ_NEW_TRADES + NZ_PILOT_TRADES}
    assert "smsf accountant" not in all_trades_lower
    assert "ndis provider" not in all_trades_lower
    assert len(NZ_PILOT_TRADES) == 25
    assert len(NZ_PILOT_CITIES) == 20

    # No duplicate (city, region) pairs inside each list
    expanded_keys = [(c["city"].lower(), c["state"].upper()) for c in NZ_EXPANDED_LOCATIONS]
    assert len(expanded_keys) == len(set(expanded_keys))

    new_keys = [(c["city"].lower(), c["state"].upper()) for c in NZ_NEW_LOCATIONS]
    assert len(new_keys) == len(set(new_keys))
    assert set(expanded_keys).isdisjoint(set(new_keys))

    # Every location references a valid NZ region code
    for loc in NZ_EXPANDED_LOCATIONS + NZ_NEW_LOCATIONS + NZ_PILOT_CITIES:
        assert loc["state"] in NZ_REGIONS
        assert loc["region"] == NZ_REGIONS[loc["state"]]

    trades, cities, label = get_nz_harvest_grid("pilot")
    assert label == "pilot"
    assert len(trades) == 25
    assert len(cities) == 20

    assert build_nz_query("plumber", "Hamilton", "Waikato") == "plumber in Hamilton Waikato New Zealand"


def test_harvest_place_inserts_nz_isolation_guards():
    harvester = SerperLeadHarvesterNZ(mode="pilot", connect_db=False)
    executed_sql = []

    def fake_execute(sql, *args, **kwargs):
        executed_sql.append(sql)
        if "SELECT id FROM businesses" in sql:
            return []
        if "RETURNING id" in sql:
            return [[9001]]
        return []

    harvester.execute_sql = MagicMock(side_effect=fake_execute)
    fake_crawl = {
        "website_live": True,
        "pages_crawled": 2,
        "emails": ["office@kiwiheatpumps.co.nz"],
        "phones": ["+64215551234"],
        "social_links": {"facebook": "https://www.facebook.com/kiwiheatpumps"},
        "about_text": "Owned and operated by Sarah Jenkins.",
        "all_text": "Kiwi Heat Pumps Auckland owned and operated by Sarah Jenkins.",
        "footer_texts": [],
        "meta_authors": [],
        "json_ld_persons": [],
        "found_nzbns": [],
        "evidence": [],
    }

    with patch.object(harvester.crawler, "crawl_site", return_value=fake_crawl):
        res = harvester.harvest_place(
            place={
                "title": "Kiwi Heat Pumps",
                "placeId": "ChIJ_NZ_TEST_123",
                "cid": "999888777",
                "phoneNumber": "09 555 0100",
                "website": "https://www.kiwiheatpumps.co.nz",
                "address": "1234 Great South Road, Penrose, Auckland 1061, New Zealand",
            },
            trade="heat pump installer",
            default_city="Penrose",
            default_region="AKL",
        )

    assert res["status"] == "inserted"
    assert res["has_nz_mobile"] is True

    insert_queries = [q for q in executed_sql if "INSERT INTO businesses" in q]
    assert len(insert_queries) == 1
    ins = insert_queries[0]

    # Critical Option B isolation assertions
    assert "'NZ'" in ins
    assert "website_crawled_at" in ins
    assert "gemini_enriched_at" in ins
    assert "NULL, NULL, 'AKL', 'Penrose', '1061'" in ins  # abn=NULL, abn_status=NULL, postcode=1061 (not 1234)
    assert "NZ Mobile Number (+642)" in ins
    assert "+64215551234" in ins
    assert "nz_harvester" in ins
    assert "https://www.facebook.com/kiwiheatpumps" in ins


def test_write_nz_leads_csv(tmp_path):
    import csv
    from datetime import datetime
    from scripts.export_nz_leads_csv import CSV_HEADERS, summarize_nz_leads, write_nz_leads_csv

    sample_rows = [
        {
            "id": 138666,
            "business_name": "Heat Pump Services Ltd",
            "owner_name_full": "Kim Neville",
            "owner_display_name": "Kim Neville",
            "owner_role": "Owner",
            "owner_verified": True,
            "trade": "heat pump installer",
            "phone_e164": "+64212838377",
            "has_mobile": True,
            "email_published": "sales@heatpumpservices.co.nz",
            "website": "https://www.heatpumpservices.co.nz",
            "facebook_url": "https://www.facebook.com/heatpumpservices",
            "address": "10 Queen Street, Auckland CBD, Auckland 1010, New Zealand",
            "suburb": "Auckland CBD",
            "state": "AKL",
            "postcode": "1010",
            "country": "NZ",
            "tier": "Premium A",
            "score": 85,
            "created_at": datetime(2026, 12, 30, 9, 49, 18),
        },
        {
            "id": 139132,
            "business_name": "Kitchen depot ltd",
            "owner_name_full": None,
            "owner_display_name": None,
            "owner_role": None,
            "owner_verified": False,
            "trade": "kitchen renovation",
            "phone_e164": "+64800700220",
            "has_mobile": False,
            "email_published": "sales@kitchendepot.co.nz",
            "website": "https://www.kitchendepot.co.nz",
            "facebook_url": "",
            "address": "20 Shore Road, North Shore, Auckland 0622, New Zealand",
            "suburb": "North Shore",
            "state": "AKL",
            "postcode": "0622",
            "country": "NZ",
            "tier": "Standard",
            "score": 70,
            "created_at": "2026-12-30 10:28:16",
        },
    ]

    csv_path = tmp_path / "nz_leads_test.csv"
    out = write_nz_leads_csv(sample_rows, csv_path, tz_label="NZDT")
    assert out.exists()

    # Verify UTF-8 BOM is present for Excel compatibility
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")

    with open(out, "r", encoding="utf-8-sig", newline="") as f:
        parsed = list(csv.reader(f))

    assert parsed[0] == CSV_HEADERS
    assert len(parsed) == 3

    row1 = dict(zip(CSV_HEADERS, parsed[1]))
    assert row1["ID"] == "138666"
    assert row1["Company Name"] == "Heat Pump Services Ltd"
    assert row1["Contact Name"] == "Kim Neville"
    assert row1["Phone"] == "+64212838377"
    assert row1["Mobile"] == "Yes"
    assert row1["Region"] == "AKL"
    assert row1["Country"] == "NZ"
    assert row1["Timezone"] == "NZDT"
    assert row1["Tier"] == "Premium A"
    assert row1["Score"] == "85"
    assert row1["Created At"] == "2026-12-30 09:49:18"

    row2 = dict(zip(CSV_HEADERS, parsed[2]))
    assert row2["Mobile"] == "No"
    assert row2["Tier"] == "Standard"

    stats = summarize_nz_leads(sample_rows)
    assert stats["total"] == 2
    assert stats["with_mobile"] == 1
    assert stats["with_email"] == 2
    assert stats["with_owner"] == 1
    assert stats["tier_counts"]["Premium A"] == 1
    assert stats["tier_counts"]["Standard"] == 1

