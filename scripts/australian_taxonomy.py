# Expanded Australian Small Business Taxonomy & High-Density Commercial Suburbs

EXPANDED_TRADES = [
    # Building & Trades
    "electrician",
    "plumber",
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
    "air conditioning technician",
    "solar installer",
    "security system installer",
    "removalist",
    "pool maintenance",

    # Automotive & Transport
    "mechanic",
    "auto electrician",
    "panel beater",
    "smash repairs",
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
    "conveyancer",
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

EXPANDED_LOCATIONS = [
    # Greater Sydney & NSW Commercial Hubs
    {"city": "Sydney CBD", "state": "NSW"},
    {"city": "Parramatta", "state": "NSW"},
    {"city": "Bondi", "state": "NSW"},
    {"city": "Manly", "state": "NSW"},
    {"city": "Chatswood", "state": "NSW"},
    {"city": "North Sydney", "state": "NSW"},
    {"city": "Ryde", "state": "NSW"},
    {"city": "Penrith", "state": "NSW"},
    {"city": "Liverpool", "state": "NSW"},
    {"city": "Campbelltown", "state": "NSW"},
    {"city": "Cronulla", "state": "NSW"},
    {"city": "Castle Hill", "state": "NSW"},
    {"city": "Blacktown", "state": "NSW"},
    {"city": "Alexandria", "state": "NSW"},
    {"city": "Surry Hills", "state": "NSW"},
    {"city": "Brookvale", "state": "NSW"},
    {"city": "Newcastle", "state": "NSW"},
    {"city": "Central Coast", "state": "NSW"},
    {"city": "Wollongong", "state": "NSW"},
    {"city": "Byron Bay", "state": "NSW"},
    {"city": "Coffs Harbour", "state": "NSW"},
    {"city": "Port Macquarie", "state": "NSW"},
    {"city": "Wagga Wagga", "state": "NSW"},
    {"city": "Albury", "state": "NSW"},
    {"city": "Orange", "state": "NSW"},
    {"city": "Dubbo", "state": "NSW"},
    {"city": "Tamworth", "state": "NSW"},

    # Greater Melbourne & VIC Commercial Hubs
    {"city": "Melbourne CBD", "state": "VIC"},
    {"city": "Richmond", "state": "VIC"},
    {"city": "South Yarra", "state": "VIC"},
    {"city": "St Kilda", "state": "VIC"},
    {"city": "Brunswick", "state": "VIC"},
    {"city": "Carlton", "state": "VIC"},
    {"city": "Footscray", "state": "VIC"},
    {"city": "Box Hill", "state": "VIC"},
    {"city": "Dandenong", "state": "VIC"},
    {"city": "Frankston", "state": "VIC"},
    {"city": "Werribee", "state": "VIC"},
    {"city": "Preston", "state": "VIC"},
    {"city": "Moorabbin", "state": "VIC"},
    {"city": "Ringwood", "state": "VIC"},
    {"city": "Geelong", "state": "VIC"},
    {"city": "Ballarat", "state": "VIC"},
    {"city": "Bendigo", "state": "VIC"},
    {"city": "Shepparton", "state": "VIC"},
    {"city": "Mildura", "state": "VIC"},
    {"city": "Warrnambool", "state": "VIC"},
    {"city": "Traralgon", "state": "VIC"},

    # Greater Brisbane & QLD Commercial Hubs
    {"city": "Brisbane CBD", "state": "QLD"},
    {"city": "Fortitude Valley", "state": "QLD"},
    {"city": "South Brisbane", "state": "QLD"},
    {"city": "Chermside", "state": "QLD"},
    {"city": "Indooroopilly", "state": "QLD"},
    {"city": "Carindale", "state": "QLD"},
    {"city": "Mount Gravatt", "state": "QLD"},
    {"city": "Southport", "state": "QLD"},
    {"city": "Surfers Paradise", "state": "QLD"},
    {"city": "Burleigh Heads", "state": "QLD"},
    {"city": "Maroochydore", "state": "QLD"},
    {"city": "Caloundra", "state": "QLD"},
    {"city": "Noosa", "state": "QLD"},
    {"city": "Toowoomba", "state": "QLD"},
    {"city": "Townsville", "state": "QLD"},
    {"city": "Cairns", "state": "QLD"},
    {"city": "Mackay", "state": "QLD"},
    {"city": "Rockhampton", "state": "QLD"},
    {"city": "Bundaberg", "state": "QLD"},
    {"city": "Hervey Bay", "state": "QLD"},

    # Perth & WA Commercial Hubs
    {"city": "Perth CBD", "state": "WA"},
    {"city": "Fremantle", "state": "WA"},
    {"city": "Joondalup", "state": "WA"},
    {"city": "Osborne Park", "state": "WA"},
    {"city": "Midland", "state": "WA"},
    {"city": "Mandurah", "state": "WA"},
    {"city": "Rockingham", "state": "WA"},
    {"city": "Bunbury", "state": "WA"},
    {"city": "Geraldton", "state": "WA"},
    {"city": "Kalgoorlie", "state": "WA"},

    # Adelaide & SA Commercial Hubs
    {"city": "Adelaide CBD", "state": "SA"},
    {"city": "Norwood", "state": "SA"},
    {"city": "Glenelg", "state": "SA"},
    {"city": "Prospect", "state": "SA"},
    {"city": "Marion", "state": "SA"},
    {"city": "Salisbury", "state": "SA"},
    {"city": "Mount Gambier", "state": "SA"},
    {"city": "Victor Harbor", "state": "SA"},

    # Canberra & ACT
    {"city": "Canberra City", "state": "ACT"},
    {"city": "Belconnen", "state": "ACT"},
    {"city": "Gungahlin", "state": "ACT"},
    {"city": "Woden", "state": "ACT"},
    {"city": "Tuggeranong", "state": "ACT"},

    # Tasmania
    {"city": "Hobart", "state": "TAS"},
    {"city": "Sandy Bay", "state": "TAS"},
    {"city": "Glenorchy", "state": "TAS"},
    {"city": "Launceston", "state": "TAS"},
    {"city": "Devonport", "state": "TAS"},

    # Northern Territory
    {"city": "Darwin", "state": "NT"},
    {"city": "Palmerston", "state": "NT"},
    {"city": "Alice Springs", "state": "NT"},
]

# ---------------------------------------------------------------------------
# Expansion Taxonomy (New Trades, New Locations, and Pilot Subset)
# Existing EXPANDED_TRADES and EXPANDED_LOCATIONS above are preserved unchanged.
# ---------------------------------------------------------------------------

NEW_TRADES_RAW = [
    # Building and outdoor (owner-operator, mobile-heavy)
    "refrigeration mechanic", "gas fitter", "blocked drains", "hot water repair", "drainer",
    "scaffolder", "demolition contractor", "excavation", "earthmoving", "bobcat hire",
    "asbestos removal", "mould remediation", "water damage restoration",
    "kitchen renovation", "bathroom renovation", "cabinet maker", "joiner",
    "roof restoration", "gutter cleaning", "gutter installer", "skylight installer",
    "pergola builder", "deck builder", "retaining walls", "paving contractor", "stonemason",
    "flooring installer", "floor sanding", "polished concrete", "epoxy flooring",
    "insulation installer", "window tinting", "shutters and blinds", "awnings", "shower screens", "aluminium windows and doors",
    "stump grinding", "irrigation", "turf laying", "pool builder", "pool repair", "artificial grass",
    "steel fabricator", "welder", "mobile welder", "rigger", "crane hire",
    "garage door repair", "fire protection", "data cabling", "TV antenna installer", "CCTV installer",
    "EV charger installer", "solar battery installer", "solar panel cleaning",
    "pressure washing", "graffiti removal", "chimney sweep", "junk removal", "rubbish removal", "skip bin hire",

    # Vehicles (mobile-heavy)
    "mobile mechanic", "mobile tyre fitter", "diesel mechanic", "truck mechanic",
    "motorcycle mechanic", "auto air conditioning", "wheel alignment", "car audio",
    "paintless dent repair", "mobile car wash", "caravan repair", "boat mechanic",

    # Other trades and services
    "appliance repair", "washing machine repair", "phone repair", "computer repair",
    "upholstery cleaning", "end-of-lease cleaning", "mobile dog grooming", "dog trainer", "pet sitter",
    "building inspector", "pest inspector", "building certifier", "surveyor", "draftsperson", "building designer",

    # Professional and B2B
    "migration agent", "insurance broker", "financial planner", "SMSF accountant",
    "IT support", "managed IT services", "web designer", "digital marketing agency",
    "signage", "printing", "photographer", "videographer",
    "NDIS provider", "disability support", "in-home aged care",
    "psychologist", "speech pathologist", "occupational therapist", "remedial massage", "acupuncturist", "naturopath",
    "driving instructor", "tutor", "wedding celebrant", "party hire", "funeral director",
]

_EXISTING_TRADE_SET = {t.strip().lower() for t in EXPANDED_TRADES}
NEW_TRADES = []
_seen_new_trades = set()
for _t in NEW_TRADES_RAW:
    _norm = _t.strip().lower()
    if _norm and _norm not in _EXISTING_TRADE_SET and _norm not in _seen_new_trades:
        NEW_TRADES.append(_t.strip())
        _seen_new_trades.add(_norm)

# 25 high-yield mobile / owner-operator trades for Pilot Mode
PILOT_TRADES = [
    "refrigeration mechanic",
    "gas fitter",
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
    "diesel mechanic",
]

_NEW_LOCATIONS_BY_STATE = {
    "NSW": [
        # Sydney industrial and commercial
        "Wetherill Park", "Smithfield", "Silverwater", "Villawood", "Yennora", "Auburn",
        "Bankstown", "Fairfield", "Prestons", "Moorebank", "Ingleburn", "Minto",
        "Mascot", "Botany", "Arncliffe", "Seven Hills", "St Marys", "Mount Druitt",
        "Rouse Hill", "Kellyville", "Hornsby", "Dee Why", "Mona Vale", "Frenchs Forest",
        "Hurstville", "Sutherland", "Miranda", "Marrickville", "Strathfield", "Burwood",
        "Macquarie Park", "Gladesville", "Camden", "Narellan",
        # Regional NSW
        "Nowra", "Bega", "Goulburn", "Bathurst", "Lismore", "Ballina", "Grafton",
        "Armidale", "Taree", "Forster", "Nelson Bay", "Maitland", "Cessnock",
        "Singleton", "Muswellbrook", "Lithgow", "Queanbeyan", "Griffith",
        "Broken Hill", "Moree", "Mudgee", "Batemans Bay", "Ulladulla", "Kiama", "Windsor",
    ],
    "VIC": [
        # Melbourne
        "Sunshine", "Laverton", "Tullamarine", "Broadmeadows", "Thomastown", "Epping",
        "Reservoir", "Heidelberg", "Doncaster", "Croydon", "Lilydale", "Boronia",
        "Knoxfield", "Springvale", "Clayton", "Oakleigh", "Cheltenham", "Braeside",
        "Keysborough", "Cranbourne", "Narre Warren", "Pakenham", "Berwick", "Craigieburn",
        "Sunbury", "Melton", "Point Cook", "Hoppers Crossing", "Williamstown",
        "Essendon", "Coburg", "Mornington", "Hastings",
        # Regional VIC
        "Bairnsdale", "Sale", "Wodonga", "Wangaratta", "Horsham", "Swan Hill",
        "Echuca", "Warragul", "Wonthaggi", "Colac", "Portland", "Hamilton",
        "Seymour", "Kyneton", "Castlemaine", "Torquay",
    ],
    "QLD": [
        # Brisbane and South East QLD
        "Capalaba", "Cleveland", "Redcliffe", "Caboolture", "Strathpine", "North Lakes",
        "Ipswich", "Springfield", "Browns Plains", "Beenleigh", "Slacks Creek",
        "Acacia Ridge", "Archerfield", "Rocklea", "Eagle Farm", "Northgate",
        "Wynnum", "Sunnybank", "Underwood", "Springwood", "Murarrie", "Yatala",
        "Coomera", "Nerang", "Robina", "Tweed Heads",
        # Regional QLD
        "Gladstone", "Emerald", "Mount Isa", "Gympie", "Warwick", "Dalby",
        "Roma", "Airlie Beach", "Mareeba", "Innisfail", "Bowen", "Yeppoon", "Kingaroy",
    ],
    "WA": [
        # Perth
        "Malaga", "Canning Vale", "Welshpool", "Kewdale", "Bayswater", "Belmont",
        "Armadale", "Cockburn", "Kwinana", "Baldivis", "Wangara", "Balcatta",
        "Stirling", "Cannington", "Morley", "Ellenbrook", "Butler",
        # Regional WA
        "Albany", "Busselton", "Broome", "Karratha", "Port Hedland", "Esperance", "Northam",
    ],
    "SA": [
        # Adelaide
        "Elizabeth", "Mawson Lakes", "Pooraka", "Regency Park", "Wingfield",
        "Edwardstown", "Mile End", "Port Adelaide", "Noarlunga", "Christies Beach",
        "Mount Barker", "Gawler", "Modbury", "Burnside",
        # Regional SA
        "Whyalla", "Port Augusta", "Port Pirie", "Port Lincoln", "Murray Bridge", "Berri",
    ],
    "TAS": [
        "Burnie", "Ulverstone", "Kingston",
    ],
    "NT": [
        "Katherine",
    ],
}

_EXISTING_LOC_SET = {(c["city"].strip().lower(), c["state"].strip().upper()) for c in EXPANDED_LOCATIONS}
NEW_LOCATIONS = []
_seen_new_locs = set()
for _st, _cities in _NEW_LOCATIONS_BY_STATE.items():
    for _c in _cities:
        _key = (_c.strip().lower(), _st.upper())
        if _key not in _EXISTING_LOC_SET and _key not in _seen_new_locs:
            NEW_LOCATIONS.append({"city": _c.strip(), "state": _st.upper()})
            _seen_new_locs.add(_key)

# Top 20 cities by existing lead count in Neon DB for Pilot Mode
PILOT_CITIES = [
    {"city": "Port Macquarie", "state": "NSW"},
    {"city": "Melbourne CBD", "state": "VIC"},
    {"city": "Penrith", "state": "NSW"},
    {"city": "Sydney CBD", "state": "NSW"},
    {"city": "Parramatta", "state": "NSW"},
    {"city": "Liverpool", "state": "NSW"},
    {"city": "Wollongong", "state": "NSW"},
    {"city": "Coffs Harbour", "state": "NSW"},
    {"city": "Campbelltown", "state": "NSW"},
    {"city": "Southport", "state": "QLD"},
    {"city": "Orange", "state": "NSW"},
    {"city": "Dandenong", "state": "VIC"},
    {"city": "Dubbo", "state": "NSW"},
    {"city": "Burleigh Heads", "state": "QLD"},
    {"city": "Shepparton", "state": "VIC"},
    {"city": "Maroochydore", "state": "QLD"},
    {"city": "Blacktown", "state": "NSW"},
    {"city": "Castle Hill", "state": "NSW"},
    {"city": "Warrnambool", "state": "VIC"},
    {"city": "Osborne Park", "state": "WA"},
]

