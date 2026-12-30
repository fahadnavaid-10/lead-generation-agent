"""New Zealand Small Business Taxonomy & Commercial Hubs for Parallel NZ Harvester."""

import os
from typing import Dict, List, Optional, Tuple

NZ_REGIONS: Dict[str, str] = {
    "AKL": "Auckland",
    "WGN": "Wellington",
    "CAN": "Canterbury",
    "WKO": "Waikato",
    "BOP": "Bay of Plenty",
    "OTA": "Otago",
    "HKB": "Hawke's Bay",
    "MWT": "Manawatu-Whanganui",
    "TKI": "Taranaki",
    "NTL": "Northland",
    "NSN": "Nelson",
    "MBH": "Marlborough",
    "TAS": "Tasman",
    "STL": "Southland",
    "GIS": "Gisborne",
    "WTC": "West Coast",
}

NZ_EXPANDED_TRADES: List[str] = [
    # Building & Trades
    "electrician",
    "plumber",
    "drainlayer",
    "carpenter",
    "builder",
    "painter",
    "roofer",
    "tiler",
    "concreter",
    "plasterer",
    "glazier",
    "bricklayer",
    "fencing contractor",
    "handyman",
    "waterproofing contractor",

    # Home & Property Services
    "cleaner",
    "commercial cleaning",
    "carpet cleaner",
    "window cleaner",
    "pest control",
    "landscaper",
    "lawn mowing",
    "tree removal",
    "gardener",
    "locksmith",
    "heat pump installer",
    "air conditioning technician",
    "solar installer",
    "security system installer",
    "movers",
    "pool maintenance",

    # Automotive & Transport
    "mechanic",
    "auto electrician",
    "panel beater",
    "tyre shop",
    "car detailing",
    "tow truck",
    "windscreen repair",

    # Health & Allied Care
    "dentist",
    "physiotherapist",
    "chiropractor",
    "podiatrist",
    "optometrist",
    "osteopath",
    "massage therapist",
    "dental clinic",

    # Professional & Business Services
    "accountant",
    "bookkeeper",
    "tax agent",
    "solicitor",
    "property lawyer",
    "mortgage broker",
    "real estate agency",
    "property manager",

    # Wellness, Personal Care & Fitness
    "hair salon",
    "barber shop",
    "beauty salon",
    "nail salon",
    "personal trainer",
    "gym",

    # Hospitality & Food
    "cafe",
    "bakery",
    "catering service",

    # Pet Care
    "vet clinic",
    "dog groomer",
]

# Expansion trades adapted for New Zealand (AU-only terms SMSF accountant & NDIS provider excluded)
_NZ_NEW_TRADES_RAW: List[str] = [
    # Building and outdoor (owner-operator, mobile-heavy)
    "refrigeration mechanic", "gas fitter", "blocked drains", "hot water repair",
    "scaffolder", "demolition contractor", "excavation", "earthmoving", "bobcat hire",
    "asbestos removal", "mould remediation", "water damage restoration",
    "kitchen renovation", "bathroom renovation", "cabinet maker", "joiner",
    "roof restoration", "gutter cleaning", "gutter installer", "skylight installer",
    "pergola builder", "deck builder", "retaining walls", "paving contractor", "stonemason",
    "flooring installer", "floor sanding", "polished concrete", "epoxy flooring",
    "insulation installer", "window tinting", "shutters and blinds", "awnings", "shower screens",
    "aluminium windows and doors",
    "stump grinding", "irrigation", "turf laying", "pool builder", "pool repair", "artificial grass",
    "steel fabricator", "welder", "mobile welder", "rigger", "crane hire",
    "garage door repair", "fire protection", "data cabling", "TV antenna installer", "CCTV installer",
    "EV charger installer", "solar battery installer", "solar panel cleaning",
    "pressure washing", "graffiti removal", "chimney sweep", "junk removal", "rubbish removal", "skip bin hire",
    "removalist", "smash repairs",

    # Vehicles (mobile-heavy)
    "mobile mechanic", "mobile tyre fitter", "diesel mechanic", "truck mechanic",
    "motorcycle mechanic", "auto air conditioning", "wheel alignment", "car audio",
    "paintless dent repair", "mobile car wash", "caravan repair", "boat mechanic",

    # Other trades and services
    "appliance repair", "washing machine repair", "phone repair", "computer repair",
    "upholstery cleaning", "end-of-tenancy cleaning", "mobile dog grooming", "dog trainer", "pet sitter",
    "building inspector", "pest inspector", "surveyor", "draftsperson", "building designer",

    # Professional and B2B
    "immigration adviser", "insurance broker", "financial adviser",
    "IT support", "managed IT services", "web designer", "digital marketing agency",
    "signage", "printing", "photographer", "videographer",
    "disability support", "in-home aged care",
    "psychologist", "speech therapist", "occupational therapist", "remedial massage", "acupuncturist", "naturopath",
    "driving instructor", "tutor", "marriage celebrant", "party hire", "funeral director",
]

_EXISTING_NZ_TRADE_SET = {t.strip().lower() for t in NZ_EXPANDED_TRADES}
NZ_NEW_TRADES: List[str] = []
_seen_new_trades = set()
for _t in _NZ_NEW_TRADES_RAW:
    _norm = _t.strip().lower()
    if _norm and _norm not in _EXISTING_NZ_TRADE_SET and _norm not in _seen_new_trades:
        NZ_NEW_TRADES.append(_t.strip())
        _seen_new_trades.add(_norm)

# 25 high-yield owner-operator / mobile-heavy trades for NZ Pilot Mode
NZ_PILOT_TRADES: List[str] = [
    "heat pump installer",
    "gas fitter",
    "drainlayer",
    "blocked drains",
    "hot water repair",
    "scaffolder",
    "demolition contractor",
    "excavation",
    "earthmoving",
    "asbestos removal",
    "kitchen renovation",
    "bathroom renovation",
    "cabinet maker",
    "roof restoration",
    "gutter cleaning",
    "pergola builder",
    "deck builder",
    "retaining walls",
    "paving contractor",
    "epoxy flooring",
    "garage door repair",
    "solar battery installer",
    "pressure washing",
    "rubbish removal",
    "mobile mechanic",
]


def _loc(city: str, region_code: str) -> Dict[str, str]:
    code = region_code.strip().upper()
    return {
        "city": city.strip(),
        "state": code,
        "region": NZ_REGIONS[code],
    }


NZ_EXPANDED_LOCATIONS: List[Dict[str, str]] = [
    # Auckland (AKL)
    _loc("Auckland CBD", "AKL"),
    _loc("North Shore", "AKL"),
    _loc("Takapuna", "AKL"),
    _loc("Albany", "AKL"),
    _loc("Henderson", "AKL"),
    _loc("New Lynn", "AKL"),
    _loc("Mount Wellington", "AKL"),
    _loc("Penrose", "AKL"),
    _loc("Onehunga", "AKL"),
    _loc("East Tamaki", "AKL"),
    _loc("Manukau", "AKL"),
    _loc("Papakura", "AKL"),
    _loc("Pukekohe", "AKL"),
    _loc("Botany Downs", "AKL"),
    _loc("Silverdale", "AKL"),
    _loc("Mt Eden", "AKL"),
    _loc("Ponsonby", "AKL"),
    _loc("Newmarket", "AKL"),
    _loc("Glenfield", "AKL"),
    _loc("Avondale", "AKL"),

    # Wellington (WGN)
    _loc("Wellington CBD", "WGN"),
    _loc("Lower Hutt", "WGN"),
    _loc("Upper Hutt", "WGN"),
    _loc("Porirua", "WGN"),
    _loc("Petone", "WGN"),
    _loc("Kapiti Coast", "WGN"),
    _loc("Paraparaumu", "WGN"),
    _loc("Masterton", "WGN"),

    # Canterbury (CAN)
    _loc("Christchurch CBD", "CAN"),
    _loc("Riccarton", "CAN"),
    _loc("Hornby", "CAN"),
    _loc("Sydenham", "CAN"),
    _loc("Papanui", "CAN"),
    _loc("Addington", "CAN"),
    _loc("Rolleston", "CAN"),
    _loc("Rangiora", "CAN"),
    _loc("Kaiapoi", "CAN"),
    _loc("Ashburton", "CAN"),
    _loc("Timaru", "CAN"),

    # Waikato (WKO)
    _loc("Hamilton", "WKO"),
    _loc("Frankton", "WKO"),
    _loc("Te Rapa", "WKO"),
    _loc("Cambridge", "WKO"),
    _loc("Te Awamutu", "WKO"),
    _loc("Taupo", "WKO"),
    _loc("Morrinsville", "WKO"),
    _loc("Matamata", "WKO"),

    # Bay of Plenty (BOP)
    _loc("Tauranga", "BOP"),
    _loc("Mount Maunganui", "BOP"),
    _loc("Papamoa", "BOP"),
    _loc("Rotorua", "BOP"),
    _loc("Whakatane", "BOP"),
    _loc("Te Puke", "BOP"),

    # Otago (OTA)
    _loc("Dunedin", "OTA"),
    _loc("Queenstown", "OTA"),
    _loc("Wanaka", "OTA"),
    _loc("Alexandra", "OTA"),
    _loc("Oamaru", "OTA"),

    # Hawke's Bay (HKB)
    _loc("Napier", "HKB"),
    _loc("Hastings", "HKB"),
    _loc("Havelock North", "HKB"),

    # Manawatu-Whanganui (MWT)
    _loc("Palmerston North", "MWT"),
    _loc("Whanganui", "MWT"),
    _loc("Feilding", "MWT"),
    _loc("Levin", "MWT"),

    # Taranaki (TKI)
    _loc("New Plymouth", "TKI"),
    _loc("Hawera", "TKI"),

    # Northland (NTL)
    _loc("Whangarei", "NTL"),
    _loc("Kerikeri", "NTL"),

    # Nelson / Tasman / Marlborough (NSN / TAS / MBH)
    _loc("Nelson", "NSN"),
    _loc("Richmond", "TAS"),
    _loc("Motueka", "TAS"),
    _loc("Blenheim", "MBH"),

    # Southland (STL)
    _loc("Invercargill", "STL"),
    _loc("Gore", "STL"),

    # Gisborne (GIS)
    _loc("Gisborne", "GIS"),

    # West Coast (WTC)
    _loc("Greymouth", "WTC"),
]

_NZ_NEW_LOCATIONS_BY_REGION: Dict[str, List[str]] = {
    "AKL": [
        "Wairau Valley", "Rosebank", "Wiri", "Takanini", "Kumeu", "Orewa",
        "Warkworth", "Whangaparaoa", "Howick", "Pakuranga", "Otahuhu",
        "Mangere", "Drury", "Te Atatu", "Hobsonville",
    ],
    "WGN": [
        "Johnsonville", "Miramar", "Kilbirnie", "Seaview", "Tawa",
    ],
    "CAN": [
        "Sockburn", "Bromley", "Belfast", "Ferrymead", "Lincoln",
        "Prebbleton", "Lyttelton",
    ],
    "BOP": [
        "Greerton", "Te Maunga", "Judea", "Katikati",
    ],
    "WKO": [
        "Tokoroa", "Huntly", "Thames", "Whitianga",
    ],
    "OTA": [
        "Mosgiel", "Cromwell", "Frankton Queenstown",
    ],
    "HKB": [
        "Onekawa", "Taradale",
    ],
    "TKI": [
        "Bell Block", "Waitara",
    ],
    "NTL": [
        "Kamo", "Dargaville",
    ],
    "NSN": [
        "Stoke", "Tahunanui",
    ],
    "MBH": [
        "Picton",
    ],
    "WTC": [
        "Westport",
    ],
}

_EXISTING_NZ_LOC_SET = {
    (c["city"].strip().lower(), c["state"].strip().upper())
    for c in NZ_EXPANDED_LOCATIONS
}
NZ_NEW_LOCATIONS: List[Dict[str, str]] = []
_seen_new_locs = set()
for _reg_code, _cities in _NZ_NEW_LOCATIONS_BY_REGION.items():
    for _c in _cities:
        _key = (_c.strip().lower(), _reg_code.upper())
        if _key not in _EXISTING_NZ_LOC_SET and _key not in _seen_new_locs:
            NZ_NEW_LOCATIONS.append(_loc(_c, _reg_code))
            _seen_new_locs.add(_key)

# Top 20 highest-density NZ commercial / industrial cities & hubs for Pilot Mode
NZ_PILOT_CITIES: List[Dict[str, str]] = [
    _loc("Auckland CBD", "AKL"),
    _loc("North Shore", "AKL"),
    _loc("East Tamaki", "AKL"),
    _loc("Manukau", "AKL"),
    _loc("Henderson", "AKL"),
    _loc("Penrose", "AKL"),
    _loc("Wellington CBD", "WGN"),
    _loc("Lower Hutt", "WGN"),
    _loc("Porirua", "WGN"),
    _loc("Christchurch CBD", "CAN"),
    _loc("Hornby", "CAN"),
    _loc("Riccarton", "CAN"),
    _loc("Hamilton", "WKO"),
    _loc("Tauranga", "BOP"),
    _loc("Mount Maunganui", "BOP"),
    _loc("Dunedin", "OTA"),
    _loc("Palmerston North", "MWT"),
    _loc("Napier", "HKB"),
    _loc("Rotorua", "BOP"),
    _loc("New Plymouth", "TKI"),
]


def get_nz_harvest_grid(mode: Optional[str] = None) -> Tuple[List[str], List[Dict[str, str]], str]:
    """Selects (trades, cities, mode_label) based on mode arg or NZ_HARVEST_MODE env var (default: pilot)."""
    active_mode = (mode or os.getenv("NZ_HARVEST_MODE", "pilot")).strip().lower()
    if active_mode == "legacy":
        return list(NZ_EXPANDED_TRADES), list(NZ_EXPANDED_LOCATIONS), "legacy"
    if active_mode == "full":
        return (
            list(NZ_EXPANDED_TRADES) + list(NZ_NEW_TRADES),
            list(NZ_EXPANDED_LOCATIONS) + list(NZ_NEW_LOCATIONS),
            "full",
        )
    return list(NZ_PILOT_TRADES), list(NZ_PILOT_CITIES), "pilot"
