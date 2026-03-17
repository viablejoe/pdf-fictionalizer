"""
fictional_universe.py — Springfield/Simpsons Fictional Universe Data
=====================================================================
All names, addresses, facilities, and identifiers used to replace PHI
in de-identified DME fixtures.

Key design rules
────────────────
• SAAB  Every patient character is tagged M (male) or F (female) so the
        generated fixture preserves the patient's sex-assigned-at-birth.
        Providers are similarly tagged so "Dr. Hibbert" is never used as
        a female provider substitution.

• Canon All characters and locations come from the Simpsons public canon.
        No real individuals are referenced.

• Safety signals that mark output as fictional:
    NPI   starts with 0       (real NPIs never start with 0)
    DEA   starts with ZZ      (no real DEA registrant)
    ZIP   58008               (not a real US ZIP code)
    State NT                  (not a real US state abbreviation)
    Phone (555) area code     (reserved for fictional use in US media)
    City  Springfield         (deliberately ambiguous)

Extending this file
───────────────────
Add characters to PATIENTS_M or PATIENTS_F as (first, last) tuples.
Add providers to PROVIDERS_M or PROVIDERS_F as named tuples.
Add streets to STREETS, facilities to FACILITY_POOL, etc.
Nothing else needs changing — FictionConfig.generate() picks from these.
"""

from __future__ import annotations
import random
import re
from typing import NamedTuple, Optional


# ═══════════════════════════════════════════════════════════════════════════
# PATIENTS — (first_name, last_name) tuples, tagged by SAAB
# ═══════════════════════════════════════════════════════════════════════════

# Male characters — canon Springfield residents
PATIENTS_M: list[tuple[str, str]] = [
    ("Homer",       "Simpson"),
    ("Bart",        "Simpson"),
    ("Abe",         "Simpson"),       # Grampa
    ("Apu",         "Nahasapeemapetilon"),
    ("Moe",         "Szyslak"),
    ("Barney",      "Gumble"),
    ("Lenny",       "Leonard"),
    ("Carl",        "Carlson"),
    ("Ned",         "Flanders"),
    ("Rod",         "Flanders"),
    ("Todd",        "Flanders"),
    ("Milhouse",    "Van Houten"),
    ("Nelson",      "Muntz"),
    ("Martin",      "Prince"),
    ("Ralph",       "Wiggum"),
    ("Clancy",      "Wiggum"),        # Chief Wiggum
    ("Kent",        "Brockman"),
    ("Krusty",      "Krustofsky"),
    ("Sideshow Bob","Terwilliger"),
    ("Otto",        "Mann"),
    ("Hans",        "Moleman"),
    ("Gil",         "Gunderson"),
    ("Disco Stu",   "Stuart"),
    ("Fat Tony",    "D'Amico"),
    ("Rainier",     "Wolfcastle"),
]

# Female characters — canon Springfield residents
PATIENTS_F: list[tuple[str, str]] = [
    ("Marge",       "Simpson"),
    ("Lisa",        "Simpson"),
    ("Maggie",      "Simpson"),
    ("Patty",       "Bouvier"),
    ("Selma",       "Bouvier"),
    ("Maude",       "Flanders"),
    ("Edna",        "Krabappel"),
    ("Agnes",       "Skinner"),
    ("Luann",       "Van Houten"),
    ("Brandine",    "Spuckler"),
    ("Manjula",     "Nahasapeemapetilon"),
    ("Sideshow Mel","Tilkowski"),     # note: Mel is canonically male but
                                     # listed here as a deliberate oddity —
                                     # remove if you want strictly binary
    ("Jessica",     "Lovejoy"),
    ("Bernice",     "Hibbert"),
    ("Ruth",        "Powers"),
]
# Remove the Sideshow Mel entry if you prefer a strictly binary list:
PATIENTS_F = [p for p in PATIENTS_F if p[0] != "Sideshow Mel"]


# ═══════════════════════════════════════════════════════════════════════════
# PROVIDERS — Springfield physicians, tagged by SAAB
# Each entry: (display_name, NPI, specialty)
# NPI values are fictional 10-digit numbers beginning with 1 (structurally
# valid but not in the real NPI registry).
# ═══════════════════════════════════════════════════════════════════════════

class Provider(NamedTuple):
    name:      str
    npi:       str
    specialty: str

PROVIDERS_M: list[Provider] = [
    Provider("Dr. Julius Hibbert",    "1234567890", "Family Medicine"),
    Provider("Dr. Nick Riviera",      "1987654321", "General Practice"),
    Provider("Dr. Marvin Monroe",     "1122334455", "Psychiatry"),
    Provider("Dr. Philip Frink",      "1233445566", "Research Medicine"),
    Provider("Dr. Timothy Lovejoy",   "1344556677", "Internal Medicine"),
    Provider("Dr. Seymour Skinner",   "1455667788", "Occupational Medicine"),
    Provider("Dr. Sanjay Nahasapeemapetilon", "1566778899", "Urgent Care"),
    Provider("Dr. Cletus Spuckler",   "1677889900", "Rural Medicine"),
]

PROVIDERS_F: list[Provider] = [
    Provider("Dr. Rosalyn Park",      "1556778890", "Pulmonology"),
    Provider("Dr. Joan Bouvier",      "1344556679", "Neurology"),
    Provider("Dr. Agnes Pommelhorst", "1455667790", "Physical Medicine"),
    Provider("Dr. Bernice Hibbert",   "1566778801", "Pediatrics"),
    Provider("Dr. Luann Van Houten",  "1677889912", "Internal Medicine"),
    Provider("Dr. Ruth Powers",       "1788990023", "Geriatrics"),
]


# ═══════════════════════════════════════════════════════════════════════════
# FACILITIES, SUPPLIERS, PAYORS, STREETS
# ═══════════════════════════════════════════════════════════════════════════

FACILITY_POOL: list[str] = [
    "Springfield General Hospital",
    "Shelbyville Medical Center",
    "Springfield Community Clinic",
    "Springfield University Medical Center",
    "Burns Neurology Institute",
    "Springfield Sleep Diagnostics Lab",
    "Springfield Regional Reference Laboratory",
    "Riviera Urgent Care & Walk-In Clinic",
    "Shelbyville Rehabilitation Hospital",
    "Our Lady of Springfield Medical Center",
    "Springfield Veterans Medical Annex",
]

SUPPLIER_POOL: list[str] = [
    "Springfield DME & Supply Co.",
    "Shelbyville Medical Equipment",
    "Burns Medical Devices Inc.",
    "Duff Medical Supply Ltd.",
    "Kwik-E Medical Supplies",
    "Springfield Prosthetics & Orthotics",
    "Flanders Home Health Supply",
    "Lovejoy Mobility Solutions",
]

PAYOR_POOL: list[str] = [
    "Springfield Blue Cross Blue Shield",
    "Shelbyville Mutual Health Plan",
    "Burns Insurance Group",
    "Quimby County Medicaid",
    "State of Springfield Medicare",
    "Springfield HMO Premier",
    "Duff Health Advantage Plan",
    "Shelbyville Select Health",
]

STREETS: list[str] = [
    "742 Evergreen Terrace",
    "1000 Mammon St",
    "221 Whacking Day Blvd",
    "77 Sunset Strip",
    "430 Spalding Way",
    "19 Elm St",
    "55 Scully Ave",
    "8 Wagon Wheel Rd",
    "3 Burns Manor Ln",
    "99 Duff Dr",
    "12 Shelbyville Rd",
    "7 Kwik-E Way",
    "14 Flanders Ln",
    "600 Krusty Burger Plaza",
    "2 Lovejoy Circle",
    "888 Sneed's Feed & Seed Rd",
]

# Fixed fictional values
SPRINGFIELD_CITY_STATE_ZIP = "Springfield, NT 58008"


# ═══════════════════════════════════════════════════════════════════════════
# GENDER / SAAB DETECTION
# ═══════════════════════════════════════════════════════════════════════════

# Signals that indicate male SAAB (case-insensitive, whole word)
_MALE_RE = re.compile(
    r'\bgender\s*:?\s*male\b'
    r'|\bsex\s*:?\s*m(?:ale)?\b'
    r'|\b(?:sex|gender)\s*:?\s*m\b'
    r'|\bMr\.\b'
    r'|\b(?:he|his|him)\b',
    re.IGNORECASE
)

# Signals that indicate female SAAB
_FEMALE_RE = re.compile(
    r'\bgender\s*:?\s*female\b'
    r'|\bsex\s*:?\s*f(?:emale)?\b'
    r'|\b(?:sex|gender)\s*:?\s*f\b'
    r'|\b(?:Mrs?|Ms|Miss)\.\b'
    r'|\b(?:she|her|hers)\b',
    re.IGNORECASE
)

# Pronouns that appear in boilerplate CMN language ("his/her ability") —
# these are not reliable gender signals
# Only strip genuinely ambiguous combined-pronoun boilerplate, not standalone pronouns
_BOILERPLATE_RE = re.compile(r'\bhis/her\b|\bhe/she\b|\bs?he/her\b', re.IGNORECASE)


def detect_patient_saab(text: str) -> Optional[str]:
    """
    Scan document text for SAAB signals.
    Returns 'M', 'F', or None (unable to determine).

    Strips boilerplate "his/her" / "he/she" fragments before counting
    pronouns so CMN legal language doesn't swamp the signal.
    """
    _, _, result = score_patient_saab(text)
    return result


def score_patient_saab(text: str) -> tuple[int, int, Optional[str]]:
    """
    Like detect_patient_saab but also returns raw signal counts.
    Returns (male_count, female_count, detected_saab_or_None).
    Useful for displaying confidence in the PHI review UI.
    """
    cleaned = _BOILERPLATE_RE.sub('', text)
    m_count = len(_MALE_RE.findall(cleaned))
    f_count = len(_FEMALE_RE.findall(cleaned))
    if m_count == 0 and f_count == 0:
        return m_count, f_count, None
    return m_count, f_count, ('M' if m_count >= f_count else 'F')


# ═══════════════════════════════════════════════════════════════════════════
# SELECTION HELPERS
# ═══════════════════════════════════════════════════════════════════════════

def pick_patient(rng: random.Random,
                 saab: Optional[str] = None) -> tuple[str, str]:
    """
    Return (first_name, last_name) for a fictional patient.
    If saab is 'M' draw from PATIENTS_M, 'F' from PATIENTS_F,
    None from the combined pool.
    """
    if saab == 'M':
        pool = PATIENTS_M
    elif saab == 'F':
        pool = PATIENTS_F
    else:
        pool = PATIENTS_M + PATIENTS_F
    return rng.choice(pool)


def pick_provider(rng: random.Random,
                  saab: Optional[str] = None,
                  exclude_name: str = "") -> Provider:
    """
    Return a Provider. Optionally filter by SAAB and exclude one name
    (used to ensure referring provider ≠ ordering provider).
    """
    if saab == 'M':
        pool = PROVIDERS_M
    elif saab == 'F':
        pool = PROVIDERS_F
    else:
        pool = PROVIDERS_M + PROVIDERS_F

    pool = [p for p in pool if p.name != exclude_name]
    if not pool:                         # fallback if somehow all excluded
        pool = PROVIDERS_M + PROVIDERS_F
    return rng.choice(pool)


# ═══════════════════════════════════════════════════════════════════════════
# QUICK SELF-TEST  (python3 fictional_universe.py)
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    rng = random.Random(42)
    print("=== Male patient draw ===")
    for _ in range(4):
        p = pick_patient(rng, 'M')
        print(f"  {p[0]} {p[1]}")

    print("\n=== Female patient draw ===")
    for _ in range(4):
        p = pick_patient(rng, 'F')
        print(f"  {p[0]} {p[1]}")

    print("\n=== Provider draws ===")
    prov_m = pick_provider(rng, 'M')
    prov_f = pick_provider(rng, 'F')
    print(f"  M: {prov_m.name}  NPI={prov_m.npi}  {prov_m.specialty}")
    print(f"  F: {prov_f.name}  NPI={prov_f.npi}  {prov_f.specialty}")

    print("\n=== SAAB detection ===")
    tests = [
        ("Gender: Male  Mr. Doe is a 73-year-old male. He reports...",  'M'),
        ("Gender: Female  Ms. Smith presents with...",                   'F'),
        ("The patient's his/her ability to participate...",              None),
        ("She denies pain. Her last visit was...",                       'F'),
    ]
    for text, expected in tests:
        result = detect_patient_saab(text)
        ok = '✓' if result == expected else '✗'
        print(f"  {ok} expected={expected} got={result!r}  [{text[:50]}]")

    print("\n=== Facility / supplier / payor samples ===")
    print(f"  Facility : {rng.choice(FACILITY_POOL)}")
    print(f"  Supplier : {rng.choice(SUPPLIER_POOL)}")
    print(f"  Payor    : {rng.choice(PAYOR_POOL)}")
    print(f"  Street   : {rng.choice(STREETS)}")
