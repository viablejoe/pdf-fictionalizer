#!/usr/bin/env python3
"""
dme_deidentify.py  v2.0 — DME Order PHI De-identification Tool
===============================================================
Produces a de-identified PDF that is VISUALLY FAITHFUL to the original.

Strategy (auto-selected per page):
  • Native-text pages  → strip original text layer, redraw ALL text with
                          substitutions applied. Non-text elements (table
                          rules, fills, background colors, images) are
                          preserved verbatim from the original content stream.
  • Image-only pages   → white-rectangle overlay + replacement text drawn on
                          top of the scan. Textract/OCR reads the replacement
                          text from the rendered pixels.

In both cases the output PDF's text layer contains ONLY de-identified text,
making it safe for downstream Textract, Gemini, and BDD pipelines.

Supported document types (auto-detected):
  CMN / DMERC forms  |  Laboratory results  |  Sleep studies (PSG)
  Clinical SOAP notes  |  Discharge summaries  |  Prescriptions

PHI replaced:
  Patient name, DOB, address, phone, member ID, MRN, accession numbers
  Provider names, NPIs, DEA numbers, state license numbers, fax numbers
  Facility / lab / supplier / payor names
  All dates shifted +7-70 days (consistent within one seed)
  ZIP codes -> 58008  |  SSNs -> XXX-XX-XXXX

Usage:
    python3 dme_deidentify.py input.pdf [output.pdf]
            [--seed N] [--manifest] [--phi-json phi.json] [--quiet]

Requirements:  pip install pypdf pdfplumber reportlab
Optional:      pip install pyobjc-framework-Vision pyobjc-framework-Quartz Pillow
               (enables Apple Vision OCR for scanned / fax-to-PDF pages on macOS)
"""

import argparse
import io
import json
import random
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pdfplumber
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject
from reportlab.lib import colors
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

# Apple Vision OCR — optional, macOS only.
# Enables PHI detection on scanned / fax-to-PDF pages that have no text layer.
# Falls back gracefully (HAS_VISION_OCR = False) if pyobjc is not installed.
try:
    import vision_ocr
    HAS_VISION_OCR = vision_ocr.HAS_VISION
except ImportError:
    vision_ocr     = None  # type: ignore[assignment]
    HAS_VISION_OCR = False

# =========================================================================
# 1 . FICTIONAL UNIVERSE DATA
#     All pools live in fictional_universe.py, which also handles SAAB
#     tagging and character selection. Import everything from there.
# =========================================================================

from fictional_universe import (
    PATIENTS_M, PATIENTS_F,
    PROVIDERS_M, PROVIDERS_F,
    FACILITY_POOL, SUPPLIER_POOL, PAYOR_POOL, STREETS,
    SPRINGFIELD_CITY_STATE_ZIP,
    pick_patient, pick_provider, detect_patient_saab, score_patient_saab,
)

# =========================================================================
# 2 . FICTION CONFIG
# =========================================================================

@dataclass
class FictionConfig:
    seed: int
    date_offset_days: int
    patient_first: str
    patient_last: str
    patient_address: str
    patient_city_state_zip: str
    patient_phone: str
    patient_member_id: str
    patient_mrn: str
    provider_name: str
    provider_npi: str
    provider_phone: str
    provider_fax: str
    provider_facility: str
    provider_address: str
    provider_dea: str
    provider_license: str
    ref_provider_name: str
    ref_provider_npi: str
    ancillary_facility: str
    ancillary_address: str
    ancillary_phone: str
    ancillary_fax: str
    ancillary_accession_prefix: str
    supplier_name: str
    supplier_npi: str
    supplier_phone: str
    supplier_fax: str
    supplier_address: str
    payor_name: str
    patient_saab: str = ''     # 'M', 'F', or '' (unknown) — detected from document
    jitter_pct: float = 0.0   # 0 = off; 0.07 = ±7% numeric jitter

    @property
    def patient_full(self):
        return f"{self.patient_first} {self.patient_last}"

    @classmethod
    def generate(cls, seed: Optional[int] = None,
                 patient_saab: str = '') -> "FictionConfig":
        """
        Generate a FictionConfig.
        patient_saab: 'M', 'F', or '' (pick randomly from combined pool).
        Pass the result of detect_patient_saab(full_text) for SAAB-matched
        fictional patients (so Marge doesn't end up in a male patient record).
        """
        if seed is None:
            seed = random.randint(0, 9_999_999)
        rng = random.Random(seed)

        def phone(): return f"(555) {rng.randint(100,999)}-{rng.randint(1000,9999)}"
        def npi():   return "0" + "".join(str(rng.randint(0,9)) for _ in range(9))
        def dea():   return "ZZ" + "".join(str(rng.randint(0,9)) for _ in range(7))
        def lic():   return f"NT-{rng.randint(100000,999999)}"
        def acc():   return f"SF{rng.randint(10000,99999)}-"

        # Patient — SAAB-matched from fictional_universe pools
        saab = patient_saab or rng.choice(['M', 'F'])
        pat_first, pat_last = pick_patient(rng, saab)

        # Providers — we don't try to SAAB-match providers to the patient;
        # Springfield has both male and female physicians in every specialty.
        # We do keep providers internally consistent (ordering ≠ referring).
        prov = pick_provider(rng)
        ref  = pick_provider(rng, exclude_name=prov.name)

        return cls(
            seed=seed, date_offset_days=rng.randint(7, 70),
            patient_saab=saab,
            patient_first=pat_first,
            patient_last=pat_last,
            patient_address=rng.choice(STREETS),
            patient_city_state_zip=SPRINGFIELD_CITY_STATE_ZIP,
            patient_phone=phone(),
            patient_member_id="SF" + "".join(str(rng.randint(0,9)) for _ in range(8)),
            patient_mrn="MRN-SF" + "".join(str(rng.randint(0,9)) for _ in range(6)),
            provider_name=prov.name, provider_npi=prov.npi,
            provider_phone=phone(), provider_fax=phone(),
            provider_facility=rng.choice(FACILITY_POOL),
            provider_address=rng.choice(STREETS),
            provider_dea=dea(), provider_license=lic(),
            ref_provider_name=ref.name, ref_provider_npi=ref.npi,
            ancillary_facility=rng.choice(FACILITY_POOL),
            ancillary_address=rng.choice(STREETS),
            ancillary_phone=phone(), ancillary_fax=phone(),
            ancillary_accession_prefix=acc(),
            supplier_name=rng.choice(SUPPLIER_POOL),
            supplier_npi=npi(),
            supplier_phone=phone(), supplier_fax=phone(),
            supplier_address=rng.choice(STREETS),
            payor_name=rng.choice(PAYOR_POOL),
            jitter_pct=0.0,
        )


# =========================================================================
# 3 . DOCUMENT CLASSIFIER
# =========================================================================

_DOC_PATS = {
    "cmn":          re.compile(r"certificate of medical necessity|CMN|DMERC|power mobility|power wheelchair", re.I),
    "lab":          re.compile(r"laboratory|lab results?|reference range|specimen|accession|CBC|CMP|BMP|lipid panel|CLIA", re.I),
    "sleep":        re.compile(r"sleep study|polysomnography|PSG|apnea.hypopnea index|AHI|oxygen desaturation|RERA|CPAP|BiPAP", re.I),
    "soap":         re.compile(r"\bsubjective\b|\bobjective\b|assessment.*plan|chief complaint|progress note|clinic note", re.I),
    "discharge":    re.compile(r"discharge summary|discharge date|admission date|hospital course", re.I),
    "prescription": re.compile(r"\bRx\b|prescription|sig:|dispense|refills?:|DEA\s*#", re.I),
}

# Matches structural SOAP section headers regardless of separator style:
#   "S: ...", "S — SUBJECTIVE", "S—SUBJECTIVE", "S - ..."
# Requires the full section word to prevent false positives on single letters.
_SOAP_HEADER_RE = re.compile(
    r'^\s*(?:S|O|A|P)\s*[:\-\u2014]\s*(?:SUBJECTIVE|OBJECTIVE|ASSESSMENT|PLAN)\b',
    re.IGNORECASE | re.MULTILINE,
)


def classify_document(text: str) -> str:
    scores = {k: len(p.findall(text)) for k, p in _DOC_PATS.items()}
    best = max(scores, key=scores.get)
    result = best if scores[best] > 0 else "unknown"

    # Tiebreaker (see DECISIONS.md D6): a document with ≥2 structural SOAP
    # section headers is a SOAP note even if sleep keywords outscore soap
    # keywords (e.g. when the note references a sleep study).
    if result == "sleep" and len(_SOAP_HEADER_RE.findall(text)) >= 2:
        return "soap"

    return result


# =========================================================================
# 4 . PHI PATTERNS & DATE SHIFTING
# =========================================================================

_DATE_RE   = re.compile(
    r'\b\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}\b'
    r'|\b(?:January|February|March|April|May|June|July|August|September|'
    r'October|November|December)\s+\d{1,2},?\s+\d{4}\b'
    r'|\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|'
    r'September|October|November|December)\s+\d{4}\b',
    re.IGNORECASE)
_PHONE_RE  = re.compile(r'\(?\d{3}\)?[\s\-\.]\d{3}[\s\-\.]\d{4}')
_NPI_RE    = re.compile(r'\b[1-9]\d{9}\b')
_DEA_RE    = re.compile(r'\b[A-Z]{2}\d{7}\b')
_SSN_RE    = re.compile(r'\b\d{3}-\d{2}-\d{4}\b')
_ZIP_RE    = re.compile(r'\b\d{5}(?:-\d{4})?\b')
_MRN_RE    = re.compile(r'\b(?:MRN|medical record|patient\s*#?)[\s:#]*([A-Z0-9\-]{4,12})\b', re.I)
_MEMBER_RE = re.compile(r'\b(?:member\s*(?:id|#)|subscriber\s*id|policy\s*#?)[\s:#]*([A-Z0-9]{6,14})\b', re.I)
# Labeled accession numbers
_ACCNO_LBL = re.compile(r'\b(?:accession|ACC|specimen\s*#?|order\s*#?)[\s:#]*([A-Z][A-Z0-9\-]{5,18})\b', re.I)
# Bare accession numbers: ≥3 uppercase letters + digits + hyphens, ≥8 chars
# (catches CHI-LAB-20250228-0042 and similar lab/facility IDs)
_ACCNO_BARE= re.compile(r'\b([A-Z]{2,8}-[A-Z0-9]{2,}(?:-[A-Z0-9]+){1,3})\b')
# State license: ST-NNNNNN or ST-NNN-NNNNNN patterns
_LICENSE_RE= re.compile(r'\b[A-Z]{2}-\d{3}-\d{6}\b|\b[A-Z]{2}-\d{6}\b')

# ── Labeled-field extraction patterns (heuristic, for review pre-population) ──
# Each pattern captures the field value as group 1.
# All are IGNORECASE. They stop short of the next "LABEL:" token by matching
# a bounded set of word tokens rather than greedy runs.
#
# _NAME_FRAG: uses [a-zA-Z\'\-]* (not +) in the repeating prefix group so that
# single-letter middle initials like "A." are captured correctly — the + variant
# requires ≥1 letter after the initial capital and stops at the dot.
#
# _STOP: lookahead that prevents grabbing trailing column text.  pdfplumber's
# extract_text() uses two-or-more spaces to separate columns in structured
# forms, and labeled fields end at the next "Word:" pattern or a newline.
_NAME_FRAG  = r'(?:[A-Z][a-zA-Z\'\-]*\.?\s+){0,3}[A-Z][a-zA-Z\'\-]+'
# _ORG_FRAG excludes digits and commas so facility/payor patterns don't
# bleed into street addresses or city/state tokens that follow the org name.
_ORG_FRAG   = r'[A-Z][A-Za-z \&\'\-\.]+'
# _STOP handles both single-word ("Member:") and two-word ("Member ID:") labels.
_STOP       = r'(?=\s{2,}|\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?:|\n|$)'
_EXTRACT_PATS: dict[str, re.Pattern] = {
    "patient_full_name": re.compile(
        r'(?:patient\s*(?:name)?\s*:|name\s*of\s*patient\s*:)\s*'
        r'(' + _NAME_FRAG + r')' + _STOP, re.I),
    "patient_address": re.compile(
        r'(?:(?:patient\s+)?(?:home\s+)?address|mailing\s+address)\s*[:\-]?\s*'
        r'(\d+\s+[A-Za-z0-9 \.\,\#\-]{5,60})' + _STOP, re.I),
    "patient_mrn": re.compile(
        r'(?:MRN|medical\s*record\s*(?:number|no\.?|#?))\s*[:\-]?\s*'
        r'([A-Z0-9\-]{4,16})', re.I),
    "patient_member_id": re.compile(
        r'(?:member\s*(?:id|#|no\.?)|subscriber\s*(?:id|#)|policy\s*(?:no\.?|#?))\s*[:\-]?\s*'
        r'([A-Z0-9\-]{6,16})', re.I),
    "provider_full_name": re.compile(
        r'(?:ordering\s+(?:provider|physician|md)|treating\s+(?:provider|physician)|'
        r'attending\s+(?:physician|provider)|prescribing\s+physician|provider\s*:)\s*'
        r'((?:Dr\.?\s+)?' + _NAME_FRAG + r'(?:\s*,\s*(?:MD|DO|NP|PA|DPM|PharmD))?)' + _STOP, re.I),
    "referring_provider": re.compile(
        r'(?:referring\s+(?:provider|physician)|referred\s+by|'
        r'ref(?:erral)?\s+(?:source|physician))\s*[:\-]?\s*'
        r'((?:Dr\.?\s+)?' + _NAME_FRAG + r'(?:\s*,\s*(?:MD|DO|NP|PA))?)' + _STOP, re.I),
    "facility_name": re.compile(
        r'(?:practice|facility\s*(?:name)?|clinic|hospital)\s*[:\-]\s*'
        r'(' + _ORG_FRAG + r')' + _STOP, re.I),
    "lab_name": re.compile(
        r'(?:(?:ordering\s+)?lab(?:oratory)?|performing\s+(?:lab|facility)|'
        r'testing\s+(?:facility|lab))\s*[:\-]\s*'
        r'(' + _ORG_FRAG + r')' + _STOP, re.I),
    "payor_name": re.compile(
        r'(?:insurance\s*(?:company|plan|carrier|name)?|payor|payer|health\s*plan)\s*[:\-]\s*'
        r'(' + _ORG_FRAG + r')' + _STOP, re.I),
    "supplier_name": re.compile(
        r'(?:supplier|dme\s*(?:company|provider|supplier)|vendor)\s*[:\-]\s*'
        r'(' + _ORG_FRAG + r')' + _STOP, re.I),
}


# Words that commonly appear as trailing fragments when a two-word field label
# (e.g. "Member ID:", "Policy #:") immediately follows an org name in the same
# column row.  Stripped in extract_phi_candidates after regex extraction.
_LABEL_STARTERS = frozenset({
    'Member', 'Subscriber', 'Policy', 'Address', 'License',
    'Phone', 'Fax', 'Date', 'NPI', 'Provider', 'Patient',
    'Referral', 'Auth', 'Group', 'Payor', 'Payer', 'Insurance',
})

def _trim_label_bleed(val: str) -> str:
    """Strip a trailing word that is the start of a two-word field label."""
    parts = val.rsplit(None, 1)
    if len(parts) == 2 and parts[1] in _LABEL_STARTERS:
        return parts[0].rstrip(' ,.;')
    return val


def extract_phi_candidates(full_text: str) -> dict:
    """
    Scan document text and return auto-detected PHI candidates.
    Returns a dict with keys matching known_phi field names (plus
    'doc_type', 'saab', 'saab_m', 'saab_f', 'dates', 'phones', 'npis').
    All values are heuristic — intended for operator confirmation only.
    """
    # Org-type fields (facility, payor, supplier) get the trailing-label trim;
    # name fields do not (a patient name ending in "Member" should stay as-is).
    _ORG_KEYS = {'facility_name', 'lab_name', 'payor_name', 'supplier_name'}

    named: dict[str, str] = {}
    for key, pat in _EXTRACT_PATS.items():
        m = pat.search(full_text)
        if m:
            val = m.group(1).strip().rstrip('.,;')
            if key in _ORG_KEYS:
                val = _trim_label_bleed(val)
            if val:
                named[key] = val

    # Derive first/last from full name when available
    if "patient_full_name" in named:
        parts = named["patient_full_name"].split()
        if len(parts) >= 2:
            named.setdefault("patient_first_name", parts[0])
            named.setdefault("patient_last_name",  parts[-1])

    # Auto-detected pattern matches (shown in summary, not editable fields)
    dates  = list(dict.fromkeys(_DATE_RE.findall(full_text)))[:8]
    phones = list(dict.fromkeys(_PHONE_RE.findall(full_text)))[:6]
    npis   = list(dict.fromkeys(_NPI_RE.findall(full_text)))[:6]

    m_count, f_count, saab = score_patient_saab(full_text)

    return {
        "doc_type":  classify_document(full_text),
        "saab":      saab or '',
        "saab_m":    m_count,
        "saab_f":    f_count,
        "dates":     dates,
        "phones":    phones,
        "npis":      npis,
        "named":     named,
    }


def shift_date(s: str, offset: int) -> str:
    for fmt in ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y",
                "%B %d, %Y", "%B %d %Y", "%d %B %Y"):
        try:
            dt = datetime.strptime(s.strip(), fmt) + timedelta(days=offset)
            return dt.strftime(
                "%m/%d/%Y" if "/" in s else
                "%m-%d-%Y" if ("-" in s and not s[0].isalpha()) else
                "%B %d, %Y")
        except ValueError:
            continue
    return s


# =========================================================================
# 5 . FONT UTILITIES
# =========================================================================

def normalize_font(name: str) -> str:
    n = re.sub(r'^[A-Z]{6}\+', '', name or '')
    if re.search(r'Bold.*(Italic|Oblique)|(Italic|Oblique).*Bold', n, re.I):
        return 'Helvetica-BoldOblique'
    if re.search(r'Bold',           n, re.I): return 'Helvetica-Bold'
    if re.search(r'Italic|Oblique', n, re.I): return 'Helvetica-Oblique'
    if re.search(r'Courier|Mono',   n, re.I): return 'Courier'
    if re.search(r'Times|Serif',    n, re.I): return 'Times-Roman'
    return 'Helvetica'


def fit_text(text: str, font: str, size: float,
             max_w: float) -> tuple[str, float]:
    try:
        w = stringWidth(text, font, size)
        if w > max_w > 0:
            size = max(5.0, size * max_w / w)
    except Exception:
        pass
    return text, size



# =========================================================================
# 5b . NUMERIC RESULT JITTER
#      Nudges clinical result values (lab analytes, sleep indices) by a
#      small random percentage, making the document less re-identifiable
#      when building large training corpora.
#
#      Deliberately NOT applied to:
#        - Reference ranges  (4.0 – 10.5)  — population norms, not patient
#        - 4-digit years                    — not clinical values
#        - Ratios (128/76 BP)               — left to PHI replacement
#        - HCPCS / ICD codes               — never numeric anyway
#        - Percentages in reference ranges  — context-protected
# =========================================================================

# Matches a standalone result value: a number NOT preceded/followed by
# range operators (–, >, <, ≥, ≤) or a slash (ratios).
_RESULT_VAL_RE = re.compile(
    r'(?<![–\-><≥≤/\(])\b(\d+\.?\d*)\b(?!\s*[–\-])',
)

# Units that confirm the preceding token was a result value (not a quantity
# or code).  Expand as needed.
# Word-boundary version for searching within a full line of text
_CLINICAL_UNITS = re.compile(
    r'\b(?:K/uL|M/uL|g/dL|mg/dL|mEq/L|U/L|IU/L|mIU/mL|ng/mL|ug/dL|'
    r'pg|fL|mmol/L|umol/L|mL/min|bpm|cmH2O)'
    r'|(?<![\w])(?:/hr|/min)(?![\w])',
    re.I,
)

def _jitter_val(val_str: str, rng: random.Random, pct: float) -> str:
    """Nudge a numeric string by up to ±pct, preserving decimal places."""
    try:
        v = float(val_str)
        if v == 0:
            return val_str
        jittered = v * (1.0 + rng.uniform(-pct, pct))
        if '.' in val_str:
            decimals = len(val_str.split('.')[1])
            result = f"{jittered:.{decimals}f}"
        else:
            result = str(round(jittered))
        # Never return a negative value or zero for originally-positive values
        if v > 0 and float(result) <= 0:
            return val_str
        return result
    except ValueError:
        return val_str


def apply_jitter_to_spans(spans: list, plumber_page,
                           cfg: "FictionConfig") -> list:
    """
    Return a modified copy of spans where result values in lines that contain
    clinical units have their numeric content nudged.

    We work at the word level: for each text line that contains a clinical
    unit, find the first standalone numeric word (the result value) and add a
    PhiSpan replacing it with its jittered version.
    """
    if cfg.jitter_pct <= 0:
        return spans

    from collections import defaultdict
    page_h = float(plumber_page.height)
    words  = plumber_page.extract_words(
        extra_attrs=['fontname', 'size'],
        keep_blank_chars=False,
        use_text_flow=True,
    )
    if not words:
        return spans

    rng = random.Random(cfg.seed + 77777)   # separate RNG stream from PHI

    # Pre-build set of already-replaced x0 positions (PHI spans) to avoid
    # double-touching values that were already replaced as PHI.
    phi_xs = {round(sp.x0, 1) for sp in spans}

    # Group words into lines
    line_buckets: dict[int, list] = defaultdict(list)
    for w in words:
        key = round(w['top'] / 2) * 2
        line_buckets[key].append(w)

    new_spans = list(spans)

    for key in sorted(line_buckets):
        line_words = sorted(line_buckets[key], key=lambda w: w['x0'])
        line_text  = ' '.join(w['text'] for w in line_words)

        # Does this line contain a clinical unit?
        if not _CLINICAL_UNITS.search(line_text):
            continue

        # Find the first numeric result value
        for i, w in enumerate(line_words):
            token = w['text'].rstrip('%')
            # Skip 4-digit years, ratios, range operators
            if re.fullmatch(r'\d{4}', token):
                continue
            if '/' in w['text']:
                continue
            if i > 0 and line_words[i-1]['text'] in ('–', '-', '>', '<', '≥', '≤', '('):
                continue
            if not re.fullmatch(r'\d+\.?\d*', token):
                continue
            # Confirm prior word is a label (text), not another number
            if i > 0 and re.fullmatch(r'[\d\.%]+', line_words[i-1]['text']):
                continue
            # Skip if already covered by a PHI span
            if round(float(w['x0']), 1) in phi_xs:
                continue

            jv = _jitter_val(token, rng, cfg.jitter_pct)
            if jv == token:
                continue

            # Preserve trailing '%' if present
            replacement = jv + ('%' if w['text'].endswith('%') else '')

            # extract_words gives 'top'/'bottom' in pdfplumber top-left coords;
            # convert to PDF/reportlab bottom-left to match PhiSpan convention.
            x0, yb, x1, yt = (
                float(w['x0']),
                float(page_h - w['bottom']),
                float(w['x1']),
                float(page_h - w['top']),
            )
            fn = normalize_font(w.get('fontname', ''))
            sz = float(w.get('size', 8))
            new_spans.append(PhiSpan(
                x0=x0, y_bottom=yb, x1=x1, y_top=yt,
                replacement=replacement, font=fn, size=sz,
            ))
            break   # only jitter first result value per line

    return new_spans

# =========================================================================
# 6 . PHI SPAN DETECTION
# =========================================================================

@dataclass
class PhiSpan:
    x0:         float
    y_bottom:   float   # reportlab coords (bottom-left origin)
    x1:         float
    y_top:      float
    replacement: str
    font:       str
    size:       float


def _build_lines(words):
    buckets = defaultdict(list)
    for w in words:
        buckets[round(w['top'] / 2) * 2].append(w)
    return [sorted(v, key=lambda w: w['x0']) for _, v in sorted(buckets.items())]


def _union_bbox(words, page_h: float):
    return (
        min(w['x0']     for w in words),
        page_h - max(w['bottom'] for w in words),
        max(w['x1']     for w in words),
        page_h - min(w['top']    for w in words),
    )


def _words_in_span(line_words, start: int, end: int):
    pos, covered = 0, []
    for w in line_words:
        ws, we = pos, pos + len(w['text'])
        if ws < end and we > start:
            covered.append(w)
        pos = we + 1
    return covered


def build_known_map(cfg: FictionConfig, known_phi: dict,
                    full_doc_text: str = "") -> dict:
    """
    Build ordered replacement map {original_string: replacement_string}.
    Sources (in addition to explicit phi fields):
      - Provider name variants (last-name-only, no-credentials)
      - City/state extracted from phi values AND from the document text
      - extra_strings: {"raw": "replacement"} for anything else
    """
    m: dict[str, str] = {}
    def _a(k, v):
        if k and str(k).strip():
            m[str(k).strip()] = v

    # Patient
    _a(known_phi.get("patient_full_name"),  cfg.patient_full)
    _a(known_phi.get("patient_last_name"),  cfg.patient_last)
    _a(known_phi.get("patient_first_name"), cfg.patient_first)
    _a(known_phi.get("patient_address"),    cfg.patient_address)
    _a(known_phi.get("patient_mrn"),        cfg.patient_mrn)

    # Providers — full name + last-name-only + credential-stripped variants
    for phi_key, repl_name in [
        ("provider_full_name",  cfg.provider_name),
        ("referring_provider",  cfg.ref_provider_name),
    ]:
        full = known_phi.get(phi_key, "")
        if not full:
            continue
        _a(full, repl_name)
        bare = re.sub(r'^(?:Dr\.?|MD|DO|NP|PA|RN|DPM|PharmD)\.?\s*', '', full, flags=re.I)
        bare = re.sub(r',?\s*(?:M\.?D\.?|D\.?O\.?|N\.?P\.?|R\.?N\.?|P\.?A\.?|Ph\.?D\.?)$', '', bare, flags=re.I).strip()
        if bare and bare != full:
            _a(bare, repl_name)
        parts = bare.split()
        if len(parts) >= 2 and len(parts[-1]) >= 4:
            _a(parts[-1], repl_name.split()[-1])
        no_cred = re.sub(r',?\s*(?:M\.?D\.?|D\.?O\.?)$', '', full, flags=re.I).strip()
        if no_cred and no_cred != full:
            _a(no_cred, repl_name)

    # Facilities / orgs
    _a(known_phi.get("facility_name"),      cfg.provider_facility)
    _a(known_phi.get("lab_name"),           cfg.ancillary_facility)
    _a(known_phi.get("ancillary_facility"), cfg.ancillary_facility)
    _a(known_phi.get("payor_name"),         cfg.payor_name)
    _a(known_phi.get("supplier_name"),      cfg.supplier_name)

    # City/state: scan phi values AND full document text for "City, ST" tokens.
    # Replace only city+state; ZIP is handled separately by _ZIP_RE.
    _CS_RE = re.compile(r'\b([A-Z][a-zA-Z .]{2,20}),\s*([A-Z]{2})\b')
    FAKE_CITIES = {"springfield", "shelbyville"}   # don't re-map our own fictions
    seen_cs: set[str] = set()
    scan_sources = [v for v in known_phi.values() if isinstance(v, str)]
    if full_doc_text:
        scan_sources.append(full_doc_text)
    for src in scan_sources:
        for cs_m in _CS_RE.finditer(src):
            city  = cs_m.group(1).strip()
            state = cs_m.group(2)
            token = f"{city}, {state}"
            if city.lower() not in FAKE_CITIES and token not in seen_cs:
                seen_cs.add(token)
                _a(token, "Springfield, NT")

    # Extra verbatim strings: {"raw text": "replacement"} — operator escape hatch
    for raw, repl in (known_phi.get("extra_strings") or {}).items():
        _a(raw, repl)

    return dict(sorted(m.items(), key=lambda x: -len(x[0])))

# ICD-10 and HCPCS codes look like accession numbers but must NOT be replaced
_CLINICAL_CODE_RE = re.compile(
    r'^[A-Z]\d{2}(?:\.\d+)?$'          # ICD-10: G35, G82.21
    r'|^[A-Z]\d{4}$'                    # HCPCS: K0856, E2310
    r'|^[A-Z]{3}-\d{1,2}$',            # short codes
)

def _safe_accession(m: re.Match, cfg: FictionConfig,
                    rng: random.Random) -> str:
    """Return a fictional accession, or the original if it looks like a clinical code."""
    val = m.group(0)
    if _CLINICAL_CODE_RE.match(val):
        return val   # keep ICD-10 / HCPCS codes intact
    return cfg.ancillary_accession_prefix + str(rng.randint(1000, 9999))



def find_phi_spans(plumber_page, cfg: FictionConfig,
                   known_map: dict,
                   ocr_words: Optional[list] = None) -> list[PhiSpan]:
    page_h = float(plumber_page.height)
    # ocr_words is supplied for scanned pages where pdfplumber has no text layer.
    # When provided it must be in pdfplumber extract_words() format:
    # {'text', 'x0', 'x1', 'top', 'bottom', 'fontname', 'size'}
    if ocr_words is not None:
        words = ocr_words
    else:
        words = plumber_page.extract_words(
            extra_attrs=['fontname', 'size'],
            keep_blank_chars=False,
            use_text_flow=True,
        )
    if not words:
        return []

    rng_acc = random.Random(cfg.seed)

    def _emit(lw, s, e, repl) -> Optional[PhiSpan]:
        covered = _words_in_span(lw, s, e)
        if not covered:
            return None
        x0, yb, x1, yt = _union_bbox(covered, page_h)
        w0 = covered[0]
        return PhiSpan(x0=x0, y_bottom=yb, x1=x1, y_top=yt,
                       replacement=repl,
                       font=normalize_font(w0.get('fontname', '')),
                       size=float(w0.get('size', 8)))

    spans: list[PhiSpan] = []

    for lw in _build_lines(words):
        line = ' '.join(w['text'] for w in lw)
        occ: list[tuple[int, int]] = []
        def ok(s, e): return not any(a < e and b > s for a, b in occ)

        for orig, repl in known_map.items():
            pos = 0
            while (idx := line.find(orig, pos)) != -1:
                end = idx + len(orig)
                if ok(idx, end):
                    sp = _emit(lw, idx, end, repl)
                    if sp: spans.append(sp); occ.append((idx, end))
                pos = end

        for pat, repl_fn in [
            (_DATE_RE,    lambda m: shift_date(m.group(0), cfg.date_offset_days)),
            (_SSN_RE,     lambda m: "XXX-XX-XXXX"),
            (_NPI_RE,     lambda m: cfg.provider_npi),
            (_DEA_RE,     lambda m: cfg.provider_dea),
            (_LICENSE_RE, lambda m: cfg.provider_license),
            (_MRN_RE,     lambda m: cfg.patient_mrn),
            (_MEMBER_RE,  lambda m: cfg.patient_member_id),
            (_ACCNO_LBL,  lambda m: cfg.ancillary_accession_prefix + str(rng_acc.randint(1000,9999))),
            (_ACCNO_BARE, lambda m: _safe_accession(m, cfg, rng_acc)),
            (_PHONE_RE,   lambda m: cfg.provider_phone),
            (_ZIP_RE,     lambda m: "58008"),
        ]:
            for m in pat.finditer(line):
                if ok(m.start(), m.end()):
                    sp = _emit(lw, m.start(), m.end(), repl_fn(m))
                    if sp: spans.append(sp); occ.append((m.start(), m.end()))

    return spans


# =========================================================================
# 7 . CONTENT STREAM TEXT STRIPPER
# =========================================================================

def strip_text_layer(page) -> bytes:
    """
    Return the page's content stream with all BT...ET text blocks removed.
    Non-text ops (paths, fills, images, color changes, transforms) are kept,
    so the visual layout - table rules, background fills, logos - is preserved.
    """
    try:
        contents = page.get('/Contents')
        if contents is None:
            return b''
        obj = contents.get_object()
        if hasattr(obj, 'get_data'):
            raw = obj.get_data()
        else:
            raw = b''.join(item.get_object().get_data() + b'\n' for item in obj)
    except Exception:
        return b''
    return re.sub(rb'BT\s+.*?ET', b' ', raw, flags=re.DOTALL)


# =========================================================================
# 8 . OVERLAY BUILDERS
# =========================================================================

_NUDGE = 1.5   # pt — baseline nudge so text sits properly in box


def _in_span(x: float, y: float, spans: list[PhiSpan]) -> bool:
    for sp in spans:
        if (sp.x0 - 2 <= x <= sp.x1 + 2 and
                sp.y_bottom - 2 <= y <= sp.y_top + 2):
            return True
    return False


def build_full_redraw_overlay(plumber_page,
                               spans: list[PhiSpan]) -> io.BytesIO:
    """
    For native-text pages.
    Redraws every character from the original page, omitting those that
    fall inside a PHI span.  Then draws the PHI replacement texts.
    The visual result is the original document layout with PHI replaced.
    """
    page_h = float(plumber_page.height)
    page_w = float(plumber_page.width)
    buf = io.BytesIO()
    c   = rl_canvas.Canvas(buf, pagesize=(page_w, page_h))

    cur_font = cur_size = None

    for ch in (plumber_page.chars or []):
        text = ch.get('text', '')
        if not text or text.isspace():
            continue

        fn   = normalize_font(ch.get('fontname', ''))
        sz   = float(ch.get('size', 8))
        x    = float(ch['x0'])
        # ch['y0'] is the BOTTOM of the glyph box in PDF/reportlab coords
        # (origin at bottom-left). This is both the correct draw position
        # AND the correct coord system to compare against PhiSpan.y_bottom.
        y_rl = float(ch['y0'])

        if _in_span(x, y_rl, spans):
            continue   # covered by PHI replacement block below

        if fn != cur_font or sz != cur_size:
            c.setFont(fn, sz)
            cur_font, cur_size = fn, sz

        c.setFillColor(colors.black)
        try:
            c.drawString(x, y_rl, text)
        except Exception:
            pass

    # PHI replacements
    for sp in spans:
        text, size = fit_text(sp.replacement, sp.font, sp.size,
                               sp.x1 - sp.x0)
        c.setFont(sp.font, size)
        c.setFillColor(colors.black)
        c.drawString(sp.x0, sp.y_bottom + _NUDGE, text)

    c.save()
    buf.seek(0)
    return buf


def build_scan_overlay(page_w: float, page_h: float,
                        spans: list[PhiSpan]) -> io.BytesIO:
    """
    For image-only pages.
    Whiteout box + replacement text on top of the scanned image.
    """
    buf = io.BytesIO()
    c   = rl_canvas.Canvas(buf, pagesize=(page_w, page_h))

    for sp in spans:
        bw = sp.x1 - sp.x0 + 2
        bh = sp.y_top - sp.y_bottom + 2
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.white)
        c.rect(sp.x0 - 1, sp.y_bottom - 1, bw, bh, fill=1, stroke=0)
        text, size = fit_text(sp.replacement, sp.font, sp.size, bw)
        c.setFont(sp.font, size)
        c.setFillColor(colors.black)
        c.drawString(sp.x0, sp.y_bottom + _NUDGE, text)

    c.save()
    buf.seek(0)
    return buf


def build_banner(page_w: float, page_h: float,
                 cfg: FictionConfig, doc_type: str) -> io.BytesIO:
    buf = io.BytesIO()
    c   = rl_canvas.Canvas(buf, pagesize=(page_w, page_h))
    bh  = 14
    c.setFillColor(colors.HexColor("#c0392b"))
    c.rect(0, page_h - bh, page_w, bh, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 6.5)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    c.drawString(4, page_h - bh + 3,
        f"DEIDENTIFIED FIXTURE [{doc_type.upper()}]  "
        f"Seed:{cfg.seed}  +{cfg.date_offset_days}d  "
        f"Patient:{cfg.patient_full}  {now}")
    c.save()
    buf.seek(0)
    return buf


# =========================================================================
# 9 . MAIN PDF PROCESSOR
# =========================================================================

def process_pdf(input_path: Path, output_path: Path,
                cfg: FictionConfig, known_phi: dict,
                verbose: bool = True) -> dict:

    full_text = ""
    with pdfplumber.open(str(input_path)) as pdf:
        for p in pdf.pages:
            full_text += (p.extract_text() or "") + "\n"
    doc_type = classify_document(full_text)

    # Detect patient SAAB from the document and update cfg if not already set.
    # This ensures the fictional patient name is SAAB-matched even when cfg
    # was generated before the document was read (e.g. in batch mode where
    # we want one consistent identity per case but may not know SAAB upfront).
    if not cfg.patient_saab:
        detected_saab = detect_patient_saab(full_text)
        if detected_saab:
            # Re-generate with the correct SAAB, preserving the same seed
            # so all other fiction values (dates, provider, supplier) stay the same.
            old_saab = cfg.patient_saab
            cfg = FictionConfig.generate(seed=cfg.seed, patient_saab=detected_saab)
            cfg.jitter_pct = getattr(cfg, 'jitter_pct', 0.0)
            if verbose:
                print(f"  SAAB detected  : {detected_saab} "
                      f"→ patient {cfg.patient_first} {cfg.patient_last}")

    # Build replacement map WITH document text so city/state patterns
    # found in the document (not just the phi.json) are also captured.
    known_map = build_known_map(cfg, known_phi, full_doc_text=full_text)
    if verbose:
        print(f"  Detected type  : {doc_type}")

    reader  = PdfReader(str(input_path))
    writer  = PdfWriter()
    native_pages = scanned_pages = total_phi = 0

    with pdfplumber.open(str(input_path)) as pdf:
        for i, pp in enumerate(pdf.pages):
            pw       = float(pp.width)
            ph       = float(pp.height)
            has_text  = bool(pp.extract_words())
            ocr_words = None
            if not has_text and HAS_VISION_OCR:
                ocr_words = vision_ocr.ocr_pdf_page(reader.pages[i], pw, ph)
                if ocr_words and verbose:
                    print(f"    Vision OCR p{i+1}: {len(ocr_words)} words")
            spans = find_phi_spans(pp, cfg, known_map, ocr_words=ocr_words)
            if cfg.jitter_pct > 0:
                spans = apply_jitter_to_spans(spans, pp, cfg)
            total_phi += len(spans)

            orig = reader.pages[i]

            if has_text:
                native_pages += 1
                # IMPORTANT: strip text layer BEFORE add_page — PdfWriter
                # copies the page object on add_page, so mutations after
                # that call don't propagate to the written file.
                stripped = strip_text_layer(orig)
                if stripped:
                    s = DecodedStreamObject()
                    s.set_data(stripped)
                    orig.replace_contents(s)

                # Now add the stripped page, then merge the redraw overlay
                writer.add_page(orig)
                overlay = build_full_redraw_overlay(pp, spans)
                writer.pages[i].merge_page(PdfReader(overlay).pages[0])
            else:
                scanned_pages += 1
                writer.add_page(orig)
                if spans:
                    overlay = build_scan_overlay(pw, ph, spans)
                    writer.pages[i].merge_page(PdfReader(overlay).pages[0])

            # Banner strip (always last so it's on top)
            writer.pages[i].merge_page(
                PdfReader(build_banner(pw, ph, cfg, doc_type)).pages[0]
            )

    # Scrub metadata
    writer.add_metadata({
        "/Title": "De-identified DME Fixture",
        "/Author": "dme_deidentify v2",
        "/Subject": doc_type,
        "/Creator": "dme_deidentify v2",
        "/Producer": "dme_deidentify v2",
        "/CreationDate": "",
        "/ModDate": "",
    })

    with open(output_path, "wb") as f:
        writer.write(f)

    return {
        "doc_type":           doc_type,
        "pages":              len(reader.pages),
        "native_text_pages":  native_pages,
        "scanned_pages":      scanned_pages,
        "phi_spans_replaced": total_phi,
    }


# =========================================================================
# 10 . MANIFEST
# =========================================================================

def write_manifest(cfg, inp, outp, known_phi, stats):
    mp = outp.with_suffix(".manifest.json")
    with open(mp, "w") as f:
        json.dump({
            "tool": "dme_deidentify", "version": "2.0.0",
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "input_file": inp.name, "output_file": outp.name,
            "stats": stats,
            "fiction_config": asdict(cfg),
            "known_phi_keys_supplied": list(known_phi.keys()),
            "notes": (
                "Records de-id config and substitution keys only — NOT original PHI. "
                "Store in secure internal system."
            ),
        }, f, indent=2)
    return mp


# =========================================================================
# 11 . CLI
# =========================================================================

try:
    import readline as _rl
    _HAS_READLINE_HOOK = hasattr(_rl, 'set_pre_input_hook')
except ImportError:
    _rl = None                   # type: ignore[assignment]
    _HAS_READLINE_HOOK = False


def _prompt(label: str, default: str = '') -> str:
    """
    Prompt for a value.  If readline supports set_pre_input_hook the default
    is pre-filled and editable in-place; otherwise it is shown in [brackets]
    and an empty reply accepts it.  Typing '-' explicitly clears the field.
    """
    if _HAS_READLINE_HOOK and default:
        def _hook():
            _rl.insert_text(default)
            _rl.redisplay()
        _rl.set_pre_input_hook(_hook)
        try:
            val = input(f"  {label}: ").strip()
        finally:
            _rl.set_pre_input_hook(None)
    elif default:
        val = input(f"  {label} [{default}]: ").strip()
        val = val if val else default
    else:
        val = input(f"  {label}: ").strip()

    return '' if val == '-' else val


_W = 62   # screen width constant

def review_phi_interactive(pdf_path: Path) -> tuple[dict, str]:
    """
    Open the PDF, auto-extract PHI candidates, present a structured review
    screen, and return (confirmed_known_phi, confirmed_saab).

    The operator presses Enter to accept any pre-filled value, types a new
    value to override, or types '-' to explicitly clear a field.
    """
    # ── 1. Extract text and candidates ──────────────────────────────────────
    full_text = ''
    with pdfplumber.open(str(pdf_path)) as pdf:
        for p in pdf.pages:
            full_text += (p.extract_text() or '') + '\n'

    c      = extract_phi_candidates(full_text)
    named  = dict(c['named'])    # editable copy

    # ── 2. Header ────────────────────────────────────────────────────────────
    print('\n' + '═' * _W)
    print(f"  DME De-identification — PHI Review")
    print(f"  File : {pdf_path.name}")
    print(f"  Type : {c['doc_type']}")
    print('═' * _W)
    print("  Enter accepts pre-filled value  |  type to replace  |  - to clear")

    # ── 3. Detection summary ─────────────────────────────────────────────────
    print(f"\n{'─' * _W}")
    print("  AUTO-DETECTED (replaced automatically — no action needed)")
    print(f"{'─' * _W}")
    if c['dates']:
        shown = '  '.join(c['dates'][:5])
        extra = f"  (+{len(c['dates'])-5} more)" if len(c['dates']) > 5 else ''
        print(f"  Dates   : {shown}{extra}")
    if c['phones']:
        print(f"  Phones  : {'  '.join(c['phones'][:4])}")
    if c['npis']:
        print(f"  NPIs    : {'  '.join(c['npis'][:4])}")
    if not any([c['dates'], c['phones'], c['npis']]):
        print("  (no text extracted — scanned/image-only PDF)")

    # ── 4. SAAB ──────────────────────────────────────────────────────────────
    print(f"\n{'─' * _W}")
    print("  PATIENT SEX (SAAB)")
    print(f"{'─' * _W}")
    saab_label = {'M': 'Male', 'F': 'Female', '': 'not detected'}[c['saab']]
    print(f"  Signals — M: {c['saab_m']}  F: {c['saab_f']}  → {saab_label}")
    raw = _prompt('Override (M / F / blank to accept)', c['saab']).upper()
    confirmed_saab = raw if raw in ('M', 'F') else c['saab']

    # ── 5. Named PHI fields ──────────────────────────────────────────────────
    phi_fields = [
        ('patient_full_name',  'Patient full name'),
        ('patient_first_name', 'Patient first name'),
        ('patient_last_name',  'Patient last name'),
        ('patient_address',    'Patient street address'),
        ('patient_mrn',        'Patient MRN / chart #'),
        ('provider_full_name', 'Ordering provider'),
        ('referring_provider', 'Referring provider'),
        ('facility_name',      'Primary facility / practice'),
        ('lab_name',           'Lab / ancillary facility'),
        ('payor_name',         'Insurance / payor'),
        ('supplier_name',      'DME supplier'),
    ]
    print(f"\n{'─' * _W}")
    print("  NAMED PHI FIELDS")
    print(f"{'─' * _W}")

    # Warn about likely "Last, First" order
    fn = named.get('patient_full_name', '')
    if fn and ',' in fn.split()[0] if fn.split() else False:
        print("  ⚠  Patient name may be in Last, First order — check carefully")

    result: dict = {}
    for key, label in phi_fields:
        val = _prompt(label, named.get(key, ''))
        if val:
            result[key] = val

    # ── 6. Extra strings ─────────────────────────────────────────────────────
    print(f"\n{'─' * _W}")
    print("  EXTRA STRINGS  (any PHI the patterns might miss)")
    print("  e.g. relative names, unusual abbreviations")
    print("  Blank original = done")
    print(f"{'─' * _W}")
    extra: dict = {}
    while True:
        raw_phi = input('  Original text (blank = done): ').strip()
        if not raw_phi:
            break
        replacement = input('  Replace with               : ').strip()
        if replacement:
            extra[raw_phi] = replacement
    if extra:
        result['extra_strings'] = extra

    # ── 7. Fictional identity preview ────────────────────────────────────────
    preview_cfg = FictionConfig.generate(seed=None, patient_saab=confirmed_saab)
    print(f"\n{'─' * _W}")
    print("  FICTIONAL IDENTITY PREVIEW")
    print(f"{'─' * _W}")
    print(f"  Patient  : {preview_cfg.patient_full}  [{confirmed_saab or '?'}]")
    print(f"  Provider : {preview_cfg.provider_name}  NPI {preview_cfg.provider_npi}")
    print(f"  Supplier : {preview_cfg.supplier_name}")
    print(f"  Payor    : {preview_cfg.payor_name}")
    print(f"  Seed     : {preview_cfg.seed}   Offset: +{preview_cfg.date_offset_days}d")

    # ── 8. Final confirm ─────────────────────────────────────────────────────
    print(f"{'─' * _W}")
    proceed = input('  Proceed? [Y/n]: ').strip().lower()
    if proceed == 'n':
        print('  Restarting review...')
        return review_phi_interactive(pdf_path)

    return result, confirmed_saab


def main():
    parser = argparse.ArgumentParser(
        description="De-identify a DME-adjacent PDF with visual fidelity.")
    parser.add_argument("input")
    parser.add_argument("output", nargs="?")
    parser.add_argument("--seed",     type=int, default=None,
                        help="Seed (use same seed for all docs in one case)")
    parser.add_argument("--manifest", action="store_true")
    parser.add_argument("--phi-json", default=None)
    parser.add_argument("--jitter",   type=float, default=0.0,
                        metavar="PCT",
                        help="Nudge clinical result values by up to PCT (e.g. 0.07 = ±7%%). 0 = off (default).")
    parser.add_argument("--quiet",    action="store_true")
    args = parser.parse_args()

    inp = Path(args.input)
    if not inp.exists():
        print(f"ERROR: {inp} not found", file=sys.stderr); sys.exit(1)

    out = (Path(args.output) if args.output
           else inp.with_stem(inp.stem + "_deid"))

    if args.phi_json:
        with open(args.phi_json) as f:
            known_phi = json.load(f)
        confirmed_saab = known_phi.get('patient_saab', '')
        if not args.quiet:
            print(f"  PHI fields: {len(known_phi)} from {args.phi_json}")
    elif args.quiet:
        known_phi, confirmed_saab = {}, ''
    else:
        known_phi, confirmed_saab = review_phi_interactive(inp)

    cfg = FictionConfig.generate(seed=args.seed, patient_saab=confirmed_saab)
    cfg.jitter_pct = args.jitter
    if not args.quiet:
        print(f"\n  seed={cfg.seed}  offset=+{cfg.date_offset_days}d")
        print(f"  Patient  : {cfg.patient_full}")
        if cfg.jitter_pct > 0:
            print(f"  Jitter   : ±{cfg.jitter_pct*100:.0f}% on clinical values")
        print(f"  Provider : {cfg.provider_name}  NPI {cfg.provider_npi}")
        print(f"  Supplier : {cfg.supplier_name}")
        print(f"  Payor    : {cfg.payor_name}")

    if not args.quiet:
        print(f"\n  Processing {inp.name} ...")

    stats = process_pdf(inp, out, cfg, known_phi, verbose=not args.quiet)

    if not args.quiet:
        print(f"  Pages            : {stats['pages']} "
              f"({stats['native_text_pages']} native / "
              f"{stats['scanned_pages']} scanned)")
        print(f"  PHI spans        : {stats['phi_spans_replaced']}")
        print(f"  Output           : {out}")

    if args.manifest:
        mp = write_manifest(cfg, inp, out, known_phi, stats)
        if not args.quiet:
            print(f"  Manifest         : {mp}")

    if not args.quiet:
        print("\n  Review output before adding to shared fixture sets.\n")


if __name__ == "__main__":
    main()
