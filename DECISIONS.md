# DECISIONS.md — Architecture Decisions & Debugging Notes

Hard-won decisions from the development process. Read before changing any of
the core pipeline steps.

---

## D1 · Why overlay/redraw instead of text substitution in the content stream

**Rejected approach:** Find-and-replace PHI tokens directly in the PDF content
stream (the raw `BT … (John Doe) Tj … ET` operators).

**Why rejected:**
- PDF text operators encode strings in font-specific encodings (WinAnsi,
  PDFDocEncoding, or arbitrary CIDFont mappings). Replacement text may have
  different glyph widths, breaking line flow and causing text to overflow or
  overlap.
- Multi-byte CIDFont encodings (common in EHR-generated PDFs) make string
  comparison unreliable without a full font parser.
- The content stream may split a single visual word across multiple `Tj`/`TJ`
  operators with kerning adjustments between them.

**Chosen approach:** Strip all `BT…ET` blocks (removing text entirely), then
redraw every character at its original pixel position using reportlab with the
closest standard font. PHI regions are identified first and skipped during
redraw; replacement text is drawn in their place. Non-text content (table rules,
fills, background colors, images) is preserved verbatim from the original stream.

---

## D2 · The `add_page` ordering constraint (critical)

**Problem encountered:** Calling `replace_contents()` after `writer.add_page()`
had no effect on the written PDF. The original text appeared in the output
alongside the replacement text, causing doubled-up text in the extracted layer.

**Root cause:** `PdfWriter.add_page()` copies the page object's current state
into the writer's internal object table. Mutations to the original `PageObject`
after `add_page()` don't propagate to the copy already held by the writer.

**Fix:** Always call `replace_contents()` *before* `add_page()`. The correct
order is:
```python
# 1. Strip text layer on the ORIGINAL page object
stripped = strip_text_layer(orig)
s = DecodedStreamObject(); s.set_data(stripped)
orig.replace_contents(s)         # mutate before adding

# 2. Now add it — writer captures the stripped state
writer.add_page(orig)

# 3. Merge overlay onto the writer's copy
writer.pages[i].merge_page(PdfReader(overlay_buf).pages[0])
```

---

## D3 · Two coordinate systems in pdfplumber

pdfplumber exposes two different coordinate origins depending on how you access
content, and mixing them up silently produces wrong bounding boxes:

| Access method | Origin | Y increases | Keys |
|---------------|--------|-------------|------|
| `page.extract_words()` | **Top-left** | Downward | `top`, `bottom` |
| `page.chars` | **Bottom-left** (PDF native) | Upward | `y0`, `y1` |
| reportlab canvas | **Bottom-left** | Upward | — |

**The bug this caused:** `apply_jitter_to_spans` was reading `w['y0']` from
word dicts, but words don't have `y0` — only chars do. This raised a `KeyError`.
The fix is: for words, compute `y_bottom = page_h - w['bottom']` and
`y_top = page_h - w['top']`.

**The `_union_bbox` function** in Section 6 already does this correctly.
**The `build_full_redraw_overlay` function** draws chars using `ch['y0']`
directly (correct, since chars use bottom-left). Do not "fix" these to use
`top`/`bottom` — that would break them.

---

## D4 · Why `BT…ET` stripping works for non-text content

A PDF content stream interleaves text operators (`BT…ET` blocks) with graphics
operators (`q`/`Q` save/restore, `cm` transforms, `re`/`f` rectangles, `Do`
image placement, color operators like `rg`/`RG`). Our regex strips only the
`BT…ET` blocks:

```python
re.sub(rb'BT\s+.*?ET', b' ', raw, flags=re.DOTALL)
```

This is safe because:
- `BT`/`ET` are always paired and balanced in well-formed PDFs
- Graphics operators never appear inside `BT…ET` blocks
- The replacement is a single space (not empty) to preserve stream byte offsets
  for any length-dependent stream readers

**Caveat:** Some PDFs embed text in Form XObjects (`/XObject` resources referenced
via `Do` operators). These are not touched by the strip, so text inside XObjects
survives. This is tracked as Known Issue #4 in CLAUDE.md.

---

## D5 · Why `_CLINICAL_UNITS` uses word-boundary anchors, not `^`/`$`

The initial version used `^` and `$` anchors:
```python
re.compile(r'^(?:K/uL|g/dL|...)$', re.I)
```

This was intended for matching individual word tokens, but `apply_jitter_to_spans`
calls `_CLINICAL_UNITS.search(line_text)` where `line_text` is a full
reconstructed line (e.g. `"Hemoglobin 12.8 L 13.5 – 17.5 g/dL Final"`).
With `^`/`$` anchors, this never matched, so jitter never fired.

**Fix:** Changed to `\b` word-boundary anchors for units that are standard
word tokens, and `(?<!\w)…(?!\w)` for `/hr` and `/min` (which start with `/`
and don't have natural word boundaries).

---

## D6 · Document classifier is label-only, not logic-gating

`classify_document()` returns a string (`"cmn"`, `"lab"`, `"sleep"`, etc.) that
is used only for:
1. The red banner text on the output PDF
2. The `doc_type` field in the manifest and catalog

It does **not** affect which PHI patterns are applied or how the overlay is
built. All PHI patterns run on every document regardless of type. This is
intentional — real documents often blur boundaries (a SOAP note referencing a
lab result, a CMN with embedded clinical notes).

**Known misclassification:** SOAP notes that heavily reference sleep studies
are classified as `sleep`. This is cosmetic. To fix without risk, add a
tiebreaker: if the document contains `S:` / `O:` / `A:` / `P:` section headers
*and* scores higher for sleep than soap, prefer soap.

---

## D7 · Seed strategy for multi-document cases

All documents in one patient case should be processed with the same `--seed`
so that:
- The same fictional patient name appears across CMN, lab, sleep, SOAP
- The date offset is the same (+N days, same N) so relative timing is preserved
  (lab drawn before the CMN date, sleep study before the SOAP note, etc.)

`FictionConfig.generate(seed=N)` is deterministic — same seed always produces
the same fictional identity. The `batch_deidentify.py` runner enforces this
automatically by calling `generate()` once per case and reusing the config for
all documents in that case.

---

## D8 · Why fonts collapse to Helvetica/Courier/Times

pdfplumber reports embedded font names like `BCDEEE+ArialMT` (subset prefix +
font name). These embedded fonts are not accessible to reportlab for the
overlay redraw. `normalize_font()` maps everything to the 14 standard PDF fonts
(Helvetica family, Courier family, Times family) which are universally available
without embedding.

This means the de-identified PDF uses standard fonts rather than the original
embedded ones. For fax-to-PDF workflows (Courier-heavy, monospaced) this is
visually very close. For richly-typeset EHR printouts there may be minor
differences in glyph width that cause slight reflow within a line. This is
acceptable for the fixture-building use case.

**If exact visual match is required for a specific document:** identify which
font it uses, register it with `reportlab.pdfbase.ttfonts.TTFont`, and add a
mapping in `normalize_font()`.

---

## D9 · `extra_strings` is the human-in-the-loop safety net

The automated PHI detection covers:
- Names, addresses, phones, ZIPs from `known_phi`
- Provider name variants (last-name-only, credential-stripped)
- City/state tokens auto-extracted from the document text
- All dates (shifted), NPIs, DEAs, licenses, MRNs, member IDs, accession numbers
- ZIP codes

It does NOT cover:
- Relative names in social histories ("daughter Jane Doe")
- Uncommon facility abbreviations not in `facility_name`
- Narrative free text that uniquely identifies a patient without containing
  any of the above structured patterns

The `extra_strings` field in `phi.json` / `phi_cases.json` is the escape hatch.
The product ops specialist should spot-check de-identified output before adding
to fixtures, and add any missed PHI to `extra_strings` for a re-run.

---

## D10 · API server auth is a placeholder

`api_server.py` uses a simple `DME_DEIDENTIFY_SECRET` environment variable as
a bearer token. This is intentionally minimal — replace with your existing
identity provider (Auth0, Okta, AWS Cognito, etc.) before any production use.
The `_check_auth()` function is the single injection point; swap its contents.

Output files are stored on local disk under `DME_DEIDENTIFY_OUT_DIR`. For
cloud deployment, replace the `open()` calls in the `/deidentify` endpoint with
S3/GCS uploads. The job record written to `job.json` becomes a DynamoDB/
Firestore record. The structure is intentionally simple to make this swap easy.

---

## D11 · fictional_universe.py extraction and RNG ordering side-effect

**What changed:** The fictional name/address pools and all selection logic
(`pick_patient`, `pick_provider`, `detect_patient_saab`) were extracted from
`dme_deidentify.py` Section 1 into a standalone `fictional_universe.py` module.
SAAB tagging was added to both patient and provider pools so the generated
fictional identity sex-matches the real patient's document.

**RNG ordering side-effect:** `FictionConfig.generate()` now calls
`pick_patient(rng, saab)` and `pick_provider(rng, ...)` before drawing the
`date_offset_days` value. These calls consume more RNG draws than the old
inline `rng.choice()` calls did, which shifts the `rng.randint(7, 70)` draw
for the date offset. As a result, the same seed produces a different
`date_offset_days` (and therefore different fixture SHAs) compared to the
pre-D11 code.

**What is preserved:** All intra-case consistency guarantees from D7 still
hold — every document in a case shares the same seed, so the same fictional
identity and date offset are used across CMN, lab, sleep, and SOAP files.

**Fixture catalog note:** Any `fixture_catalog.json` entries generated before
this change will have different SHA256 hashes than entries generated after.
Regenerate fixtures with `python3 batch_deidentify.py phi_cases.json
--out-dir fixtures/ --jitter 0.07` after pulling this change.
