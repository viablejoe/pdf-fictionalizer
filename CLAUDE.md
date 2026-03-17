# CLAUDE.md — DME De-identification Tool

Claude Code reads this file automatically on startup. It covers everything
needed to continue development without re-deriving context.

---

## What this project is

A Python tool that de-identifies PDF medical records (DME orders, lab results,
sleep studies, SOAP notes, discharge summaries) by replacing PHI with
Simpsons-universe fiction and shifting dates by a random offset. Outputs are
used as BDD test fixtures, model-training data, and validation sets for a
platform that helps DME suppliers handle orders.

The de-identified PDFs must be **visually faithful** to the originals so that
layout and font characteristics can be exercised in training/testing loops.

---

## File map

```
fictional_universe.py Springfield character data, SAAB pools, gender detection
dme_deidentify.py     Core tool — all PDF processing logic
batch_deidentify.py   Batch runner — processes phi_cases.json, writes fixture_catalog.json
api_server.py         FastAPI cloud API wrapping the core (Phase 3 of roadmap)
make_samples.py       Generates the four all-fictional sample PDFs (safe to commit)
phi_all.json          Known-PHI fields for the sample documents
phi_cases.json        Multi-case batch input schema + example
fixture_catalog.json  Output of the last batch run (integrity SHAs, span counts)
DECISIONS.md          Architecture decisions and hard-won debugging notes
```

### Sample PDFs (all-fictional, safe to share)

```
sample_cmn.pdf / sample_cmn_deid.pdf     Certificate of Medical Necessity
sample_lab.pdf / sample_lab_deid.pdf     CBC + CMP lab results
sample_sleep.pdf / sample_sleep_deid.pdf Polysomnography report
sample_soap.pdf / sample_soap_deid.pdf   Clinical SOAP progress note
```

---

## Architecture in one paragraph

`process_pdf` opens the input twice: once with **pdfplumber** to extract
character-level coordinates and detect PHI spans, and once with **pypdf** to
manipulate the raw content stream. For native-text pages it (1) strips all
`BT…ET` text blocks from the content stream *before* calling
`writer.add_page()` — order is critical, see DECISIONS.md — then (2) merges a
reportlab overlay that redraws every character at its original position,
substituting replacement text inside PHI bounding boxes. For image-only pages
it draws white rectangles over PHI regions and redraws replacement text on top.
Either way, the output PDF's text layer contains only de-identified text.

---

## Section map of dme_deidentify.py

| Section | Lines | Purpose |
|---------|-------|---------|
| 1 · FICTIONAL UNIVERSE DATA | ~56–80  | Imports from fictional_universe.py |
| 2 · FICTION CONFIG | ~117–208 | `FictionConfig` dataclass + `generate()` |
| 3 · DOCUMENT CLASSIFIER | ~210–212 | `classify_document()` — keyword scoring |
| 4 · PHI PATTERNS | ~214–253 | Compiled regexes + `shift_date()` |
| 5 · FONT UTILITIES | ~255–280 | `normalize_font()`, `fit_text()` |
| 5b · NUMERIC JITTER | ~285–422 | `apply_jitter_to_spans()` for lab/sleep values |
| 6 · PHI SPAN DETECTION | ~424–614 | `build_known_map()`, `find_phi_spans()` |
| 7 · TEXT STRIPPER | ~617–648 | `strip_text_layer()` — removes BT…ET blocks |
| 8 · OVERLAY BUILDERS | ~650–751 | `build_full_redraw_overlay()`, `build_scan_overlay()`, `build_banner()` |
| 9 · MAIN PROCESSOR | ~754–836 | `process_pdf()` — orchestrates everything |
| 10 · MANIFEST | ~840–860 | `write_manifest()` |
| 11 · CLI | ~862–952 | `argparse` entrypoint |

---

## Running the tool

```bash
# Install dependencies (Python 3.11+)
pip install pypdf pdfplumber reportlab

# Single file (interactive PHI prompts)
python3 dme_deidentify.py input.pdf

# Single file (automated, with seed for reproducibility)
python3 dme_deidentify.py input.pdf output.pdf \
    --seed 42 --manifest --phi-json phi_all.json

# With numeric jitter (±7% on clinical result values)
python3 dme_deidentify.py input.pdf output.pdf \
    --seed 42 --jitter 0.07 --phi-json phi_all.json

# Batch (processes phi_cases.json, writes fixtures/)
python3 batch_deidentify.py phi_cases.json --out-dir fixtures/ --jitter 0.07

# Dry run (shows what would be processed without writing)
python3 batch_deidentify.py phi_cases.json --out-dir fixtures/ --dry-run

# API server (requires: pip install fastapi uvicorn python-multipart)
uvicorn api_server:app --reload --port 8000

# Regenerate sample PDFs from scratch
python3 make_samples.py
```

---

## phi.json schema (known_phi fields)

```json
{
  "patient_full_name":   "John A. Doe",
  "patient_first_name":  "John",
  "patient_last_name":   "Doe",
  "patient_address":     "1847 Maple Street",
  "patient_mrn":         "CHI-00847291",
  "provider_full_name":  "Dr. Sarah M. Brightwell, MD",
  "referring_provider":  "Dr. Alan Torres, MD",
  "facility_name":       "Chicago Rehabilitation Associates",
  "lab_name":            "Northwestern Memorial Lab",
  "ancillary_facility":  "Springfield Sleep Diagnostics Center",
  "payor_name":          "Blue Cross Blue Shield of Illinois",
  "supplier_name":       "Acme Medical Supply, Inc.",
  "extra_strings": {
    "Rush University Medical Center": "Shelbyville Medical Center",
    "Jane Doe": "Maude Flanders"
  }
}
```

`extra_strings` is the escape hatch for PHI the heuristics miss: relative
names in social histories, unusual facility abbreviations, etc.

---

## Coordinate system (critical — caused a major bug)

Two coordinate systems are in play. Mixing them up causes PHI spans to be
computed in one system but drawn in another, so the original text is redrawn
unchanged:

| Source | System | Keys |
|--------|--------|------|
| `pdfplumber` words (`extract_words`) | **Top-left** origin | `top`, `bottom`, `x0`, `x1` |
| `pdfplumber` chars (`page.chars`) | **Bottom-left** origin | `y0`, `y1`, `x0`, `x1` |
| reportlab canvas | **Bottom-left** origin | — |
| `PhiSpan.y_bottom`, `PhiSpan.y_top` | **Bottom-left** | — |

**Rule:** use `ch['y0']` from chars for drawing. Convert words with
`page_h - w['bottom']` → `y_bottom` and `page_h - w['top']` → `y_top`.
The `_union_bbox()` function already does this correctly for PHI spans.
The jitter section must do the same (see the comment in `apply_jitter_to_spans`).

---

## Known issues / open items

### 1. SOAP misclassified as `sleep` (cosmetic only)
A SOAP note that references a sleep study recommendation scores higher on
`sleep` keywords than `soap` keywords. The doc_type label in the banner and
manifest is wrong, but processing is identical — the classifier only drives
the banner label, not PHI detection or redraw logic. To fix: weight `soap`
keywords more heavily, or add a tiebreaker that prefers `soap` when `S:`,
`O:`, `A:`, `P:` section headers are present.

### 2. Jitter only fires on the first result value per line
`apply_jitter_to_spans` breaks after the first numeric result value it finds
per line. Lines with multiple result columns (e.g. a flagged CBC result where
the result and a delta both appear) only jitter the first. Extend the `break`
into a `continue` and track multiple values per line if this matters.

### 3. Jitter misses `/hr` sleep values in de-identified output
`_CLINICAL_UNITS` matches `/hr` but the sleep study de-identified output
shows the jittered `/hr` values falling into slightly different y-buckets after
redraw (±1–2pt), so the comparison test shows `—` for them. The values *are*
jittered in the output; the audit script just can't find them by y-key. The fix
is to look up values by x-position rather than y-bucket in the audit.

### 4. Multi-stream content pages not yet handled
`strip_text_layer()` handles both single-stream and array-of-streams
`/Contents`. However, some PDFs (especially those merged from multiple sources)
have content streams that reference Form XObjects (`/XObject` resources) which
themselves contain text operators. These are not stripped. Rare in practice for
fax-to-PDF workflows, but worth adding a recursive XObject stripper for
production hardening.

### 5. Scanned pages: OCR position alignment
For image-only pages the overlay approach (white-box + replacement text) works
visually but the replacement text position is derived from wherever Textract/
pdfplumber detects the PHI in the image. If OCR coordinates are off by more
than ~3pt the white box may not fully cover the original. Test with real scanned
fax documents and adjust `_NUDGE` and box padding as needed.

### 6. `extra_strings` values not yet added as provider name variants
`build_known_map` auto-generates last-name-only and credential-stripped variants
for `provider_full_name` and `referring_provider`, but not for keys in
`extra_strings`. If an `extra_strings` entry is a provider name, its variants
won't be caught. Easy to add: after processing `extra_strings`, run the same
`bare`/`last`/`no_cred` logic on any value that starts with `Dr.`.


### 7. SAAB detection confidence
`detect_patient_saab()` scores male/female signals (Gender: label, Mr./Ms.,
pronouns) and returns the higher-scoring one. It strips boilerplate combined
pronouns (his/her, he/she) before scoring. If both scores are 0 (e.g. a
purely diagnostic lab report with no demographic header), it falls back to
random. If detected SAAB seems wrong for a specific document, use
`--phi-json` with `"patient_saab": "M"` or `"patient_saab": "F"` to
override (add handling in `collect_phi_interactive` and wire into
`FictionConfig.generate(patient_saab=...)`).

---

## Roadmap (from README)

```
Phase 1 (done)   Local CLI — dme_deidentify.py
Phase 2 (next)   Mac app / Automator shortcut — wrap with py2app or shell script
Phase 3 (done)   Cloud API skeleton — api_server.py (needs real auth + storage)
Phase 4 (next)   End-user flagging loop — POST /flag exists; need the UI button
                 and an ops review dashboard (list flagged jobs, re-run deid)
```

**Phase 2 quickstart sketch:**
```bash
# Simple shell wrapper for Automator "Run Shell Script" action
#!/bin/bash
PDF="$1"
PHI_JSON="${PDF%.pdf}_phi.json"
OUT="${PDF%.pdf}_deid.pdf"
cd /path/to/dme_deidentify
python3 dme_deidentify.py "$PDF" "$OUT" --manifest \
    --phi-json "$PHI_JSON" 2>&1 | osascript -e 'display notification "'"$OUT"'" with title "De-id complete"'
```

**Phase 4 ops dashboard needs:**
- `GET /flags` (already exists) — list pending items
- `PATCH /flags/{flag_id}` — mark resolved / needs-rerun
- `POST /flags/{flag_id}/rerun` — re-de-identify with updated phi.json
- Simple HTML page listing flags with inline phi.json editor

---

## Adding a new document type

1. Add a regex to `_DOC_PATS` in Section 3 with distinctive keywords for the
   new type.
2. Add sample document generation to `make_samples.py`.
3. Run the audit script to verify no PHI leaks.
4. If the new type has structured numeric result values (like lab/sleep),
   add its unit strings to `_CLINICAL_UNITS` in Section 5b.

---

## Extending the fictional universe

All name/address pools are in Section 1 (lines ~56–115). They're plain Python
lists — add entries freely. A few constraints:
- No real people (including real Simpsons voice actors, writers, etc.)
- NPI replacements always start with `0` (real NPIs never do) — keep this
- DEA replacements always start with `ZZ` (no real registrant uses this prefix)
- ZIP always `58008` (not a real ZIP code)
- State always `NT` (not a real US state abbreviation)
- City always `Springfield` (deliberately ambiguous across multiple states)

---

## Testing approach

```bash
# Full audit — run after any change to PHI detection or overlay logic
python3 - << 'EOF'
import pdfplumber, json

ORIGINALS = [
    'John A. Doe', 'Brightwell', '1982736450', '1847 Maple',
    'CHI-00847291', 'Chicago, IL', 'BCB00291847', 'BW2847193',
    '60611', '60614', '03/14/2025',
]
for doc in ['cmn', 'lab', 'sleep', 'soap']:
    with pdfplumber.open(f'fixtures/case-001/sample_{doc}_deid.pdf') as pdf:
        text = ' '.join(p.extract_text() or '' for p in pdf.pages)
    leaked = [t for t in ORIGINALS if t in text]
    print(f'{"✓" if not leaked else "✗"} {doc}: {leaked or "clean"}')
EOF
```

```bash
# Batch dry-run
python3 batch_deidentify.py phi_cases.json --out-dir fixtures/ --dry-run

# Rebuild all fixtures
python3 batch_deidentify.py phi_cases.json --out-dir fixtures/ --jitter 0.07
```

---

## Dependencies

```
pypdf>=5.0       PDF read/write + content stream manipulation
pdfplumber>=0.11 Character-level coordinate extraction
reportlab>=4.0   Overlay canvas rendering

# For API server only:
fastapi
uvicorn
python-multipart
pydantic
```
