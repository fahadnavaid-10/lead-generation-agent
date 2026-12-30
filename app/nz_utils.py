"""Standalone New Zealand utilities for the parallel NZ Serper harvester.

Imports read-only helpers from existing app/ modules without modifying any AU files.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

import httpx
import phonenumbers
from bs4 import BeautifulSoup
from phonenumbers import PhoneNumberType

from app.enrich.contact_extract import extract_emails_from_html, extract_social_links
from app.enrich.founder_extract import validate_person_name
from app.enrich.website_crawler import PAGE_KEYWORDS, WebsiteCrawler, is_challenge_page
from app.resolve.entity_match import PLATFORM_DOMAIN_BLOCKLIST, clean_biz_name

logger = logging.getLogger(__name__)

# NZ mobile regex: 02x followed by 7–9 digits (covering 9, 10, 11 local digit NZ mobiles)
# or +64 2x / +64 (0) 2x formats.
NZ_MOBILE_REGEX = re.compile(
    r"(?:\+?64\s?\(?0?\)?\s*2|02)[0-9](?:[ -]?[0-9]){6,8}\b"
)

# NZ general phone regex: landlines (03/04/06/07/09), toll-free (0800/0508), and mobiles (02x).
NZ_PHONE_REGEX = re.compile(
    r"(?:\+?64\s?\(?0?\)?\s*|0)[34679](?:[ -]?[0-9]){7}\b|"
    r"\b0(?:800|508)(?:[ -]?[0-9]){6,7}\b|"
    r"(?:\+?64\s?\(?0?\)?\s*2|02)[0-9](?:[ -]?[0-9]){6,8}\b"
)

NZ_PLATFORM_DOMAIN_BLOCKLIST: Set[str] = set(PLATFORM_DOMAIN_BLOCKLIST) | {
    "google.co.nz",
    "yellow.co.nz",
    "finda.co.nz",
    "builderscrack.co.nz",
    "nocowboys.co.nz",
    "trademe.co.nz",
    "neighbourly.co.nz",
    "nzdirectory.co.nz",
    "yelp.co.nz",
    "whitepages.co.nz",
    "zenbu.co.nz",
    "hotfrog.co.nz",
    "fyple.co.nz",
    "localist.co.nz",
}

# Region / major city keyword -> NZ region code lookup (longer phrases matched first)
_NZ_REGION_KEYWORDS: List[Tuple[str, str]] = [
    ("manawatu-whanganui", "MWT"),
    ("manawatu", "MWT"),
    ("palmerston north", "MWT"),
    ("whanganui", "MWT"),
    ("wanganui", "MWT"),
    ("feilding", "MWT"),
    ("levin", "MWT"),
    ("bay of plenty", "BOP"),
    ("mount maunganui", "BOP"),
    ("mt maunganui", "BOP"),
    ("tauranga", "BOP"),
    ("papamoa", "BOP"),
    ("rotorua", "BOP"),
    ("whakatane", "BOP"),
    ("te puke", "BOP"),
    ("hawke's bay", "HKB"),
    ("hawkes bay", "HKB"),
    ("havelock north", "HKB"),
    ("napier", "HKB"),
    ("hastings", "HKB"),
    ("west coast", "WTC"),
    ("greymouth", "WTC"),
    ("westport", "WTC"),
    ("hokitika", "WTC"),
    ("new plymouth", "TKI"),
    ("taranaki", "TKI"),
    ("hawera", "TKI"),
    ("stratford", "TKI"),
    ("waitara", "TKI"),
    ("auckland", "AKL"),
    ("north shore", "AKL"),
    ("takapuna", "AKL"),
    ("albany", "AKL"),
    ("henderson", "AKL"),
    ("new lynn", "AKL"),
    ("manukau", "AKL"),
    ("east tamaki", "AKL"),
    ("papakura", "AKL"),
    ("pukekohe", "AKL"),
    ("onehunga", "AKL"),
    ("penrose", "AKL"),
    ("mount wellington", "AKL"),
    ("mt wellington", "AKL"),
    ("botany downs", "AKL"),
    ("silverdale", "AKL"),
    ("orewa", "AKL"),
    ("warkworth", "AKL"),
    ("kumeu", "AKL"),
    ("wellington", "WGN"),
    ("lower hutt", "WGN"),
    ("upper hutt", "WGN"),
    ("porirua", "WGN"),
    ("petone", "WGN"),
    ("kapiti", "WGN"),
    ("paraparaumu", "WGN"),
    ("masterton", "WGN"),
    ("canterbury", "CAN"),
    ("christchurch", "CAN"),
    ("riccarton", "CAN"),
    ("hornby", "CAN"),
    ("rolleston", "CAN"),
    ("rangiora", "CAN"),
    ("kaiapoi", "CAN"),
    ("ashburton", "CAN"),
    ("timaru", "CAN"),
    ("waikato", "WKO"),
    ("hamilton", "WKO"),
    ("cambridge", "WKO"),
    ("te awamutu", "WKO"),
    ("taupo", "WKO"),
    ("morrinsville", "WKO"),
    ("matamata", "WKO"),
    ("tokoroa", "WKO"),
    ("huntly", "WKO"),
    ("thames", "WKO"),
    ("otago", "OTA"),
    ("dunedin", "OTA"),
    ("queenstown", "OTA"),
    ("wanaka", "OTA"),
    ("alexandra", "OTA"),
    ("cromwell", "OTA"),
    ("oamaru", "OTA"),
    ("mosgiel", "OTA"),
    ("northland", "NTL"),
    ("whangarei", "NTL"),
    ("kerikeri", "NTL"),
    ("dargaville", "NTL"),
    ("marlborough", "MBH"),
    ("blenheim", "MBH"),
    ("picton", "MBH"),
    ("tasman", "TAS"),
    ("motueka", "TAS"),
    ("richmond", "TAS"),
    ("nelson", "NSN"),
    ("stoke", "NSN"),
    ("southland", "STL"),
    ("invercargill", "STL"),
    ("gore", "STL"),
    ("gisborne", "GIS"),
]


def normalize_nz_phone(raw_phone: Optional[str]) -> Optional[str]:
    """Normalizes a New Zealand phone number into E.164 (+64...) format.

    Strictly rejects non-NZ country codes (e.g. AU +61 numbers).
    """
    if not raw_phone:
        return None
    text = str(raw_phone).strip()
    if not text:
        return None
    try:
        parsed = phonenumbers.parse(text, "NZ")
        if parsed.country_code != 64:
            return None
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        pass
    return None


def is_nz_mobile(raw_or_norm_phone: Optional[str]) -> bool:
    """Returns True only if the phone number is a valid New Zealand mobile (+642...)."""
    if not raw_or_norm_phone:
        return False
    text = str(raw_or_norm_phone).strip()
    if not text:
        return False
    try:
        parsed = phonenumbers.parse(text, "NZ")
        if parsed.country_code != 64:
            return False
        if not phonenumbers.is_valid_number(parsed):
            return False
        num_type = phonenumbers.number_type(parsed)
        if num_type in (PhoneNumberType.MOBILE, PhoneNumberType.FIXED_LINE_OR_MOBILE):
            return True
        e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        return e164.startswith("+642") and num_type == PhoneNumberType.MOBILE
    except Exception:
        return False


def verify_nz_phone_number(raw_phone: Optional[str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Verifies and categorizes a New Zealand phone number.

    Returns: (is_valid, normalized_e164, phone_type)
    Phone types: 'mobile', 'landline', 'toll_free', 'shared_cost', 'voip', 'other'
    """
    if not raw_phone or not str(raw_phone).strip():
        return False, None, None
    try:
        parsed = phonenumbers.parse(str(raw_phone).strip(), "NZ")
        if parsed.country_code != 64 or not phonenumbers.is_valid_number(parsed):
            return False, None, None

        formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        num_type = phonenumbers.number_type(parsed)

        if num_type in (PhoneNumberType.MOBILE, PhoneNumberType.FIXED_LINE_OR_MOBILE):
            type_str = "mobile"
        elif num_type == PhoneNumberType.FIXED_LINE:
            type_str = "landline"
        elif num_type == PhoneNumberType.TOLL_FREE:
            type_str = "toll_free"
        elif num_type == PhoneNumberType.SHARED_COST:
            type_str = "shared_cost"
        elif num_type == PhoneNumberType.VOIP:
            type_str = "voip"
        else:
            type_str = "other"

        return True, formatted, type_str
    except Exception:
        return False, None, None


def extract_nz_phones_from_html(html_text: str) -> List[str]:
    """Extracts and normalizes NZ phone numbers from HTML/text, sorting mobiles first."""
    if not html_text:
        return []
    candidates: Set[str] = set()

    # 1. tel: links
    for t in re.findall(r'href=[\'"]tel:([^"\'?]+)', html_text, re.I):
        clean = re.sub(r"[^\d+]", "", t)
        if clean:
            candidates.add(clean)

    # 2. Dedicated NZ mobile scan
    for match in NZ_MOBILE_REGEX.findall(html_text):
        candidates.add(match)

    # 3. General NZ phone scan
    for match in NZ_PHONE_REGEX.findall(html_text):
        candidates.add(match)

    normalized: List[str] = []
    for raw in candidates:
        norm = normalize_nz_phone(raw)
        if norm and norm not in normalized:
            normalized.append(norm)

    normalized.sort(key=lambda p: 0 if is_nz_mobile(p) else 1)
    return normalized


def parse_nz_address(
    raw_address: Optional[str],
    default_region: str = "AKL",
    default_city: str = "",
) -> Tuple[str, str, Optional[str]]:
    """Parses a Google Maps NZ address into (suburb_or_city, region_code, postcode).

    Anchors postcode extraction near the end of the address (before ', New Zealand'
    or end-of-string) so 4-digit street numbers like '1234 Great South Road' are
    never mistaken for postcodes.
    """
    if not raw_address:
        return default_city, default_region.upper(), None

    addr = str(raw_address).strip()
    # Strip trailing ", New Zealand" / ", NZ" for cleaner anchoring
    addr_no_country = re.sub(r",?\s*(?:new\s+zealand|nz)\s*$", "", addr, flags=re.I).strip()

    # 1. Anchored 4-digit postcode at the end of the address (or last comma-segment)
    postcode: Optional[str] = None
    m_end_pc = re.search(r"\b(\d{4})\s*$", addr_no_country)
    if m_end_pc:
        postcode = m_end_pc.group(1)
    else:
        segments = [s.strip() for s in addr_no_country.split(",") if s.strip()]
        if len(segments) >= 2:
            # Inspect last segment only (never the street number segment!)
            m_last_pc = re.search(r"\b(\d{4})\b", segments[-1])
            if m_last_pc:
                postcode = m_last_pc.group(1)

    # 2. Region code lookup from address text
    lower_addr = addr_no_country.lower()
    region = default_region.upper()
    for kw, code in _NZ_REGION_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", lower_addr):
            region = code
            break

    # 3. Suburb / locality extraction from comma-separated segments
    suburb = default_city
    segments = [s.strip() for s in addr_no_country.split(",") if s.strip()]
    if len(segments) >= 2:
        # Take the segment right before the final city+postcode segment if 3+ parts exist,
        # otherwise take the final segment without the postcode.
        if len(segments) >= 3:
            cand = re.sub(r"\b\d{4}\b", "", segments[-2]).strip()
        else:
            cand = re.sub(r"\b\d{4}\b", "", segments[-1]).strip()
        if cand and len(cand) < 40 and not cand.isdigit():
            suburb = cand

    return suburb, region, postcode


def extract_nz_domain(url: Optional[str]) -> Optional[str]:
    """Extracts clean domain without protocol/www, blocking NZ + global directory/social platforms."""
    if not url:
        return None
    try:
        candidate = str(url).strip()
        if not (candidate.startswith("http://") or candidate.startswith("https://")):
            candidate = f"https://{candidate}"
        parsed = urlparse(candidate)
        domain = parsed.netloc.lower()
        domain = re.sub(r"^www\.", "", domain)
        if not domain or domain in NZ_PLATFORM_DOMAIN_BLOCKLIST:
            return None
        for blocked in NZ_PLATFORM_DOMAIN_BLOCKLIST:
            if domain == blocked or domain.endswith("." + blocked):
                return None
        return domain
    except Exception:
        return None


def clean_nz_biz_name(name: str, trade: str = "") -> str:
    """Normalizes NZ business names for fuzzy matching/deduplication."""
    base = clean_biz_name(name, trade=trade)
    if not base:
        return ""
    cleaned = re.sub(
        r"\b(new\s+zealand|nz|aotearoa|auckland|wellington|christchurch|limited)\b",
        "",
        base,
        flags=re.I,
    )
    return re.sub(r"\s+", " ", cleaned).strip()


class NZWebsiteCrawler(WebsiteCrawler):
    """Website crawler variant tailored for New Zealand businesses.

    Reuses throttling, robots.txt checking, challenge detection, email extraction,
    and social link extraction from WebsiteCrawler without modifying the AU base class.
    """

    def crawl_site(self, base_url: str) -> Dict[str, Any]:
        empty = {
            "website_live": False,
            "emails": [],
            "phones": [],
            "social_links": {},
            "about_text": "",
            "all_text": "",
            "pages_crawled": 0,
            "footer_texts": [],
            "meta_authors": [],
            "json_ld_persons": [],
            "found_nzbns": [],
            "evidence": [],
        }
        if not base_url:
            return empty

        parsed_url = urlparse(base_url)
        if not parsed_url.scheme:
            base_url = f"https://{base_url}"
            parsed_url = urlparse(base_url)

        domain = parsed_url.netloc.lower()
        clean_dom = re.sub(r"^www\.", "", domain)
        if any(clean_dom == b or clean_dom.endswith("." + b) for b in NZ_PLATFORM_DOMAIN_BLOCKLIST):
            logger.info(f"Skipping {base_url}: platform/directory domain blocked.")
            return {"base_url": base_url, **empty}

        pages_to_visit = [base_url]
        visited_urls: Set[str] = set()

        all_emails: Set[str] = set()
        all_phones: List[str] = []
        seen_phones: Set[str] = set()
        all_social: Dict[str, str] = {}
        about_snippets: List[str] = []
        full_text_corpus: List[str] = []
        footer_texts: List[str] = []
        meta_authors: List[str] = []
        json_ld_persons: List[Dict[str, Any]] = []
        found_nzbns: Set[str] = set()
        is_live = False
        evidence_list: List[Dict[str, Any]] = []

        timeout_cfg = httpx.Timeout(float(self.timeout_sec), connect=2.5, read=3.5, write=2.5, pool=2.5)
        with httpx.Client(
            timeout=timeout_cfg,
            headers=self.headers,
            follow_redirects=True,
        ) as client:
            while pages_to_visit and len(visited_urls) < self.max_pages_per_site:
                current_url = pages_to_visit.pop(0)
                if current_url in visited_urls:
                    continue
                visited_urls.add(current_url)

                if not self.can_fetch(current_url, client):
                    continue

                self._throttle(domain)

                try:
                    resp = client.get(current_url)
                    if resp.status_code != 200:
                        continue
                    is_live = True
                    content_type = resp.headers.get("content-type", "")
                    if "text/html" not in content_type and "text/plain" not in content_type:
                        continue

                    html = resp.text
                    if is_challenge_page(html):
                        logger.warning(f"Anti-bot/CAPTCHA challenge detected on {current_url}. Stopping crawl for {domain}.")
                        break

                    soup = BeautifulSoup(html, "html.parser")

                    # 1. JSON-LD Person / founder data
                    for s_tag in soup.find_all("script", type="application/ld+json"):
                        try:
                            if s_tag.string:
                                ld_data = json.loads(s_tag.string)
                                items = [ld_data] if isinstance(ld_data, dict) else (ld_data if isinstance(ld_data, list) else [])
                                for item in items:
                                    if not isinstance(item, dict):
                                        continue
                                    t = item.get("@type", "")
                                    if t in ("Person", "founder", "author") and isinstance(item.get("name"), str):
                                        json_ld_persons.append({
                                            "name": item["name"].strip(),
                                            "role": item.get("jobTitle") or t,
                                            "source_url": current_url,
                                        })
                                    founder_attr = item.get("founder")
                                    if isinstance(founder_attr, dict) and founder_attr.get("name"):
                                        json_ld_persons.append({
                                            "name": str(founder_attr["name"]).strip(),
                                            "role": "Founder",
                                            "source_url": current_url,
                                        })
                        except Exception:
                            pass

                    # 2. Meta Author
                    meta_auth = soup.find("meta", attrs={"name": re.compile(r"^author$", re.I)})
                    if meta_auth and meta_auth.get("content"):
                        auth_val = meta_auth["content"].strip()
                        if auth_val and len(auth_val) < 60:
                            meta_authors.append(auth_val)

                    # 3. Footer text
                    for f in soup.find_all("footer"):
                        f_text = f.get_text(separator=" ", strip=True)
                        if f_text:
                            footer_texts.append(f_text)

                    # 4. Optional 13-digit NZBN
                    for nzbn_match in re.findall(r"\bNZBN\s*:?\s*(\d{13})\b", html, re.I):
                        found_nzbns.add(nzbn_match)

                    # 5. Emails
                    for em in extract_emails_from_html(html, source_domain=domain):
                        if em not in all_emails:
                            all_emails.add(em)
                            evidence_list.append({
                                "field": "email_published",
                                "value": em,
                                "source_name": "website_crawl",
                                "source_url": current_url,
                                "confidence": 0.95,
                            })

                    # 6. NZ Phones (mobiles prioritized)
                    for ph in extract_nz_phones_from_html(html):
                        if ph not in seen_phones:
                            seen_phones.add(ph)
                            all_phones.append(ph)
                            evidence_list.append({
                                "field": "phone",
                                "value": ph,
                                "source_name": "website_crawl",
                                "source_url": current_url,
                                "confidence": 0.90,
                            })

                    # 7. Social links
                    all_social.update(extract_social_links(html))

                    # 8. Clean text
                    page_text = self.clean_text(soup)
                    full_text_corpus.append(page_text)

                    if any(kw in current_url.lower() for kw in PAGE_KEYWORDS):
                        about_snippets.append(page_text[:3000])

                    # Discover internal About/Contact/Team links
                    for a in soup.find_all("a", href=True):
                        abs_link = urljoin(current_url, a["href"].strip())
                        parsed_link = urlparse(abs_link)
                        if parsed_link.netloc.lower() == domain:
                            path_lower = parsed_link.path.lower()
                            if any(path_lower.endswith(ext) for ext in (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".zip", ".exe", ".docx", ".svg", ".mp4", ".mp3")):
                                continue
                            if any(kw in path_lower for kw in PAGE_KEYWORDS):
                                if abs_link not in visited_urls and abs_link not in pages_to_visit:
                                    pages_to_visit.append(abs_link)

                except Exception as e:
                    logger.debug(f"Failed to crawl {current_url}: {e}")

        # Keep NZ mobiles at the front of the list
        all_phones.sort(key=lambda p: 0 if is_nz_mobile(p) else 1)

        combined_about = "\n\n".join(about_snippets)
        if not combined_about and full_text_corpus:
            combined_about = full_text_corpus[0][:3000]

        if is_live:
            evidence_list.append({
                "field": "website_live",
                "value": "true",
                "source_name": "website_crawl",
                "source_url": base_url,
                "confidence": 1.0,
            })

        return {
            "website_live": is_live,
            "pages_crawled": len(visited_urls),
            "emails": list(all_emails),
            "phones": all_phones,
            "social_links": all_social,
            "about_text": combined_about,
            "all_text": " ".join(full_text_corpus),
            "footer_texts": footer_texts,
            "meta_authors": meta_authors,
            "json_ld_persons": json_ld_persons,
            "found_nzbns": list(found_nzbns),
            "evidence": evidence_list,
        }


def check_nz_owner_verified(business: Dict[str, Any]) -> bool:
    """Returns True only when a valid human founder/owner name has deterministic evidence."""
    founder = business.get("founder_name") or business.get("owner_name_full")
    if not founder or not validate_person_name(str(founder)):
        return False

    if business.get("evidence_quote") or business.get("founder_source_url") or business.get("owner_verified"):
        return True
    return False


def calculate_nz_lead_score(business: Dict[str, Any]) -> Tuple[int, str, Dict[str, Any]]:
    """Computes an NZ lead quality score (0–100) and honest tier without AU ABN penalty.

    Weights (100 max):
      - Valid published email: +25
      - Verified phone present: +20
      - Authentic NZ mobile (+642...): +20
      - Live website: +15
      - Trade keyword / active site with email: +10
      - Verified owner / founder found: +5
      - NZBN found (if present): +5

    Tiers:
      - Premium A: has_mobile AND owner_verified
      - Premium B: has_mobile only
      - Standard: published email or website (live or present), no mobile
      - Low: everything else
    """
    breakdown: Dict[str, Any] = {}
    score = 0

    # 1. Valid published email (+25)
    email_status = (business.get("email_status") or "").lower()
    if email_status == "valid" or email_status.startswith("valid"):
        score += 25
        breakdown["email_valid"] = 25
    else:
        breakdown["email_valid"] = 0

    # 2. Verified phone present (+20)
    raw_phone = str(business.get("phone_e164") or business.get("phone") or "").strip()
    phone_valid = bool(business.get("phone_valid")) or bool(normalize_nz_phone(raw_phone))
    if phone_valid and raw_phone:
        score += 20
        breakdown["phone_verified"] = 20
    else:
        breakdown["phone_verified"] = 0

    # 3. Authentic NZ mobile (+20)
    has_mobile = bool(raw_phone and is_nz_mobile(raw_phone))
    breakdown["has_mobile"] = has_mobile
    if has_mobile:
        score += 20
        breakdown["personal_mobile"] = 20
    else:
        breakdown["personal_mobile"] = 0

    # 4. Live website (+15)
    website_live = bool(business.get("website_live"))
    if website_live:
        score += 15
        breakdown["website_live"] = 15
    else:
        breakdown["website_live"] = 0

    # 5. Trade keyword / active site with published email (+10)
    if business.get("trade_keyword_on_site") or (website_live and business.get("email_published")):
        score += 10
        breakdown["trade_keyword_on_site"] = 10
    else:
        breakdown["trade_keyword_on_site"] = 0

    # 6. Verified owner / founder (+5)
    owner_verified = check_nz_owner_verified(business)
    breakdown["owner_verified"] = owner_verified
    if owner_verified:
        score += 5
        breakdown["founder_found"] = 5
    else:
        breakdown["founder_found"] = 0

    # 7. Optional NZBN (+5)
    nzbn = re.sub(r"\D", "", str(business.get("nzbn") or ""))
    if len(nzbn) == 13:
        score += 5
        breakdown["nzbn_found"] = 5
    else:
        breakdown["nzbn_found"] = 0

    score = min(100, max(0, score))

    website_val = str(business.get("website") or "").strip()
    has_web_or_email = bool(
        (business.get("email_published") or "").strip()
        or website_live
        or (website_val and website_val != "#")
    )

    if has_mobile and owner_verified:
        tier = "Premium A"
    elif has_mobile:
        tier = "Premium B"
    elif has_web_or_email:
        tier = "Standard"
    else:
        tier = "Low"

    return score, tier, breakdown
