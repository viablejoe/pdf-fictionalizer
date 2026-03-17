#!/usr/bin/env python3
"""
batch_deidentify.py — Batch DME PDF De-identification
======================================================
Processes multiple PDFs organized into cases (one seed per case so all
documents share a consistent fictional identity and date offset).

Input: phi_cases.json  (see schema below)
Output:
  - De-identified PDFs in --out-dir
  - fixture_catalog.json  — machine-readable index of every fixture
  - Per-file *.manifest.json audit trail

phi_cases.json schema
─────────────────────
[
  {
    "case_id": "case-001",
    "seed": 42,                          # optional; random if omitted
    "jitter_pct": 0.07,                  # optional; 0 = off
    "notes": "Power wheelchair, moderate OSA, CKD",
    "known_phi": {
      "patient_full_name":  "John A. Doe",
      "patient_first_name": "John",
      "patient_last_name":  "Doe",
      "patient_address":    "1847 Maple Street",
      "patient_mrn":        "CHI-00847291",
      "provider_full_name": "Dr. Sarah M. Brightwell, MD",
      "referring_provider": "Dr. Alan Torres, MD",
      "facility_name":      "Chicago Rehabilitation Associates",
      "lab_name":           "Northwestern Memorial Lab",
      "ancillary_facility": "Springfield Sleep Diagnostics Center",
      "payor_name":         "Blue Cross Blue Shield of Illinois",
      "supplier_name":      "Acme Medical Supply, Inc.",
      "extra_strings": {
        "Rush University Medical Center": "Shelbyville Medical Center"
      }
    },
    "documents": [
      { "path": "inputs/case001_cmn.pdf",   "doc_hint": "cmn"   },
      { "path": "inputs/case001_lab.pdf",   "doc_hint": "lab"   },
      { "path": "inputs/case001_sleep.pdf", "doc_hint": "sleep" },
      { "path": "inputs/case001_soap.pdf",  "doc_hint": "soap"  }
    ]
  }
]

Usage:
    python3 batch_deidentify.py phi_cases.json --out-dir fixtures/
    python3 batch_deidentify.py phi_cases.json --out-dir fixtures/ --jitter 0.07
    python3 batch_deidentify.py phi_cases.json --out-dir fixtures/ --dry-run
"""

import argparse
import hashlib
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Import core processing functions from the sibling module
from dme_deidentify import FictionConfig, process_pdf, write_manifest


# ─────────────────────────────────────────────────────────────────────────────
# Catalog entry schema
# ─────────────────────────────────────────────────────────────────────────────

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _make_catalog_entry(case_id: str, doc: dict, cfg: FictionConfig,
                         input_path: Path, output_path: Path,
                         stats: dict, elapsed: float) -> dict:
    return {
        "case_id":        case_id,
        "seed":           cfg.seed,
        "date_offset_days": cfg.date_offset_days,
        "jitter_pct":     cfg.jitter_pct,
        "doc_hint":       doc.get("doc_hint", ""),
        "doc_type_detected": stats["doc_type"],
        "input_file":     str(input_path),
        "output_file":    str(output_path),
        "output_sha256":  _sha256(output_path),
        "pages":          stats["pages"],
        "native_pages":   stats["native_text_pages"],
        "scanned_pages":  stats["scanned_pages"],
        "phi_spans":      stats["phi_spans_replaced"],
        "fictional_patient": f"{cfg.patient_first} {cfg.patient_last}",
        "fictional_provider": cfg.provider_name,
        "processed_utc":  datetime.now(timezone.utc).isoformat(),
        "elapsed_sec":    round(elapsed, 2),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Core batch runner
# ─────────────────────────────────────────────────────────────────────────────

def run_batch(cases_path: Path, out_dir: Path,
              global_jitter: float = 0.0,
              dry_run: bool = False,
              verbose: bool = True) -> dict:

    out_dir.mkdir(parents=True, exist_ok=True)

    with open(cases_path) as f:
        cases = json.load(f)

    catalog = []
    errors  = []
    total_docs = sum(len(c.get("documents", [])) for c in cases)

    print(f"\nBatch de-identification")
    print(f"  Cases file : {cases_path}")
    print(f"  Output dir : {out_dir}")
    print(f"  Cases      : {len(cases)}")
    print(f"  Documents  : {total_docs}")
    if dry_run:
        print("  MODE       : DRY RUN (no files written)\n")
    print()

    doc_num = 0
    for case in cases:
        case_id   = case.get("case_id", f"case-{random.randint(1000,9999)}")
        seed      = case.get("seed", None)
        jitter    = global_jitter if global_jitter > 0 else case.get("jitter_pct", 0.0)
        known_phi = case.get("known_phi", {})
        notes     = case.get("notes", "")

        # Generate the fiction config once for the whole case
        cfg = FictionConfig.generate(seed=seed)
        cfg.jitter_pct = jitter

        case_out = out_dir / case_id
        if not dry_run:
            case_out.mkdir(parents=True, exist_ok=True)

        print(f"  ┌─ Case: {case_id}")
        if notes:
            print(f"  │  Notes   : {notes}")
        print(f"  │  Seed    : {cfg.seed}  offset +{cfg.date_offset_days}d"
              + (f"  jitter ±{jitter*100:.0f}%" if jitter > 0 else ""))
        print(f"  │  Patient : {cfg.patient_first} {cfg.patient_last}")
        print(f"  │  Provider: {cfg.provider_name}")

        for doc in case.get("documents", []):
            doc_num += 1
            input_path = Path(doc["path"])
            if not input_path.exists():
                msg = f"Input not found: {input_path}"
                print(f"  │  [{doc_num:>3}/{total_docs}] ✗  {msg}")
                errors.append({"case_id": case_id, "file": str(input_path), "error": msg})
                continue

            stem = input_path.stem
            output_path = case_out / f"{stem}_deid.pdf"
            manifest_path = case_out / f"{stem}_deid.manifest.json"

            if dry_run:
                print(f"  │  [{doc_num:>3}/{total_docs}]    {input_path.name}"
                      f" → {output_path}")
                continue

            t0 = time.time()
            try:
                stats = process_pdf(
                    input_path, output_path, cfg, known_phi,
                    verbose=False,
                )
                elapsed = time.time() - t0

                write_manifest(cfg, input_path, output_path, known_phi, stats)

                entry = _make_catalog_entry(
                    case_id, doc, cfg, input_path, output_path, stats, elapsed
                )
                catalog.append(entry)

                print(f"  │  [{doc_num:>3}/{total_docs}] ✓  "
                      f"{input_path.name:30s} → {output_path.name}"
                      f"  [{stats['doc_type']:12s}  "
                      f"{stats['phi_spans_replaced']} spans  "
                      f"{elapsed:.1f}s]")

            except Exception as e:
                elapsed = time.time() - t0
                msg = str(e)
                print(f"  │  [{doc_num:>3}/{total_docs}] ✗  {input_path.name}: {msg}")
                errors.append({"case_id": case_id, "file": str(input_path),
                                "error": msg})

        print(f"  └─ {'done' if not dry_run else 'dry-run complete'}\n")

    # Write fixture catalog
    catalog_path = out_dir / "fixture_catalog.json"
    summary = {
        "generated_utc":  datetime.now(timezone.utc).isoformat(),
        "cases_file":     str(cases_path),
        "out_dir":        str(out_dir),
        "total_cases":    len(cases),
        "total_documents":total_docs,
        "successful":     len(catalog),
        "errors":         len(errors),
        "jitter_pct":     global_jitter,
        "entries":        catalog,
        "error_list":     errors,
    }

    if not dry_run:
        with open(catalog_path, "w") as f:
            json.dump(summary, f, indent=2)
        print(f"Catalog written → {catalog_path}")

    # Summary
    print(f"\n{'DRY RUN — ' if dry_run else ''}Results:")
    print(f"  Successful : {len(catalog)}/{total_docs}")
    if errors:
        print(f"  Errors     : {len(errors)}")
        for e in errors:
            print(f"    ✗ {e['case_id']} / {e['file']}: {e['error']}")
    total_spans = sum(e['phi_spans'] for e in catalog)
    print(f"  PHI spans  : {total_spans} total across all documents")

    return summary


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Batch-de-identify DME case PDFs from a phi_cases.json file."
    )
    parser.add_argument("cases", help="Path to phi_cases.json")
    parser.add_argument("--out-dir", default="fixtures",
                        help="Output directory (default: ./fixtures)")
    parser.add_argument("--jitter", type=float, default=0.0, metavar="PCT",
                        help="Override jitter for all cases (e.g. 0.07 = ±7%%)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be processed without writing files")
    args = parser.parse_args()

    cases_path = Path(args.cases)
    if not cases_path.exists():
        print(f"ERROR: {cases_path} not found", file=sys.stderr)
        sys.exit(1)

    summary = run_batch(
        cases_path=cases_path,
        out_dir=Path(args.out_dir),
        global_jitter=args.jitter,
        dry_run=args.dry_run,
    )

    sys.exit(0 if not summary["error_list"] else 1)


if __name__ == "__main__":
    main()
