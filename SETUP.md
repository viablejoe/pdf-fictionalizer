# DME De-identification Tool — Operator Setup Guide

---

## Why this tool exists

Healthcare platforms that process medical documents — DME orders, lab results,
prior authorizations, clinical notes — need large libraries of realistic example
documents for testing, model training, and building new features. The documents
that flow through these systems are detailed and varied: a Certificate of Medical
Necessity for a wheelchair, a sleep study supporting a CPAP order, a SOAP note
from the ordering physician.

The problem is that real medical documents are full of protected health
information — patient names, addresses, dates of birth, diagnosis codes tied to
a real person. Using real documents for testing would be a serious privacy
violation, even internally. HIPAA (the federal law governing medical records)
requires that patient information be protected, and "we're just using it for
testing" is not an exception.

**This tool solves that problem.** It takes a real document and swaps out every
piece of identifying information — names, dates, phone numbers, addresses,
provider IDs — with made-up Simpsons-universe equivalents. The result looks and
reads exactly like a real clinical document, but there is no real patient behind
it. Engineers and data teams can use these freely for testing and training
without any privacy risk.

Your role as the operator is to review each document before it gets fictionalized
and confirm that the tool found all the identifying information. You're the
last line of defense — the automated detection catches most things, but a human
spot-check catches the rest.

---

---

## Requirements

- **Python 3.9 or later**
- A terminal (Terminal.app on Mac, or any shell)
- The PDF you want to de-identify

To check your Python version:
```bash
python3 --version
```

---

## One-time setup

Run this once to install the required libraries:

```bash
pip3 install pypdf pdfplumber reportlab
```

You should see output ending in something like:
```
Successfully installed pypdf-x.x.x pdfplumber-x.x.x reportlab-x.x.x
```

---

## Where to keep your documents

**Do not save real patient documents inside the `pdf-fictionalizer` folder.**
That folder is a code repository and its contents can be shared with the
engineering team. Keep real documents in a separate working folder on your
machine — for example `~/Documents/dme-work/` — and point the tool at them
from there.

The `output/` folder inside `pdf-fictionalizer` is provided as a convenience
for saving finished de-identified PDFs only (never originals). Those files are
excluded from version control automatically.

---

## De-identifying a single PDF

From the folder where `dme_deidentify.py` lives, pass the full path to the
document:

```bash
python3 dme_deidentify.py ~/Documents/dme-work/patient_cmn.pdf
```

If you want the output saved to the `output/` folder:

```bash
python3 dme_deidentify.py ~/Documents/dme-work/patient_cmn.pdf output/patient_cmn_deid.pdf
```

The tool will:

1. **Show you what it found** — dates, phone numbers, NPIs detected automatically
2. **Walk you through each PHI field** with a pre-filled suggestion
   - Press **Enter** to accept the suggestion
   - Type a new value and press Enter to override it
   - Type **`-`** and press Enter to clear a field entirely
3. **Ask about patient sex** (used to pick an appropriately-gendered fictional name)
4. **Show you the fictional identity** it will assign (patient name, provider, etc.)
5. **Ask "Proceed? [Y/n]"** — press Enter to run, or `n` to restart the review

The de-identified file is saved next to the original with `_deid` added to the
filename. For example:

```
patient_cmn_2025.pdf  →  patient_cmn_2025_deid.pdf
```

---

## Tips for filling in PHI fields

**Most fields will be pre-filled.** The tool reads the document and tries to
extract values automatically. For a typical structured DME form you may only
need to correct 1–2 fields.

**What the tool catches automatically (no action needed):**
- All dates (shifted forward by a consistent random offset)
- All phone and fax numbers
- NPIs, DEA numbers, state license numbers
- MRN, member ID, accession numbers
- ZIP codes

**What you need to provide or confirm:**
- Patient full name, address
- Ordering and referring provider names
- Facility, lab, supplier, and payor names

**Extra strings** — use this at the end of the review to catch anything the
tool might miss. Common examples:
- A relative mentioned by name ("daughter Jane Doe")
- An unusual facility abbreviation not in the main fields

---

## Processing multiple documents for the same patient

When de-identifying a set of documents that belong to one patient (e.g. a CMN,
a lab result, and a SOAP note), use the same `--seed` value for all of them.
This ensures the same fictional name, provider, and date offset appear across
all documents.

```bash
python3 dme_deidentify.py cmn.pdf        --seed 1234
python3 dme_deidentify.py lab_result.pdf --seed 1234
python3 dme_deidentify.py soap_note.pdf  --seed 1234
```

Pick any number for the seed — just use the same one for the whole case.

---

## Mac app (drag-and-drop)

If you prefer not to use the terminal for every document, you can set up a
drag-and-drop app using Automator. Once built, you drop a PDF onto the icon
and a Terminal window opens automatically with the review flow ready to go.

**One-time setup (takes about 2 minutes):**

1. Open **Automator** (search for it in Spotlight)
2. Choose **New Document**, then select **Application**
3. In the search bar at the top-left, type `run shell script`
4. Double-click **Run Shell Script** to add it to the workflow
5. Set the two dropdowns to:
   - **Shell:** `/bin/zsh`
   - **Pass input:** `as arguments`
6. Replace the placeholder text in the script box with this one line
   (replacing the path with the actual location of your `pdf-fictionalizer` folder):
   ```
   /path/to/pdf-fictionalizer/deid_droplet.sh "$@"
   ```
   For example, if the folder is on your Desktop:
   ```
   ~/Desktop/pdf-fictionalizer/deid_droplet.sh "$@"
   ```
7. Choose **File → Save**, name it `De-identify PDF`, and save it to your
   Desktop or Applications folder

**To use it:** drag one or more PDFs onto the `De-identify PDF` app icon.
A Terminal window opens for each document. Work through the review, press
Enter to confirm, and a macOS notification appears when the file is saved.

The de-identified file is saved alongside the original with `_deid` added:
```
patient_cmn_2025.pdf  →  patient_cmn_2025_deid.pdf
```

---

## Spot-checking the output

Always open the de-identified PDF and scan it before marking it as done.
Look for:

- The patient's real name anywhere in the document
- The real facility or provider name
- Any real phone numbers or addresses

If you find something that wasn't replaced, re-run with the missed text added
to the **Extra strings** section during review.

---

## Batch processing (advanced)

If you have a JSON file describing multiple cases, you can process them all at
once without the interactive review:

```bash
python3 batch_deidentify.py phi_cases.json --out-dir output/ --jitter 0.07
```

See `phi_cases.json` for the expected format. This path is intended for
automated fixture generation and skips the interactive review screen.

---

## Getting help

If the tool produces an error, check:

1. Python version is 3.9 or later (`python3 --version`)
2. Dependencies are installed (`pip3 install pypdf pdfplumber reportlab`)
3. The PDF path is correct and the file exists

For questions or issues, contact the engineering team.
