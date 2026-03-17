#!/usr/bin/env python3
"""
api_server.py — DME De-identification Cloud API
================================================
FastAPI wrapper around dme_deidentify.py for Phase 3 of the roadmap.
Exposes the same processing logic as the CLI as HTTP endpoints.

Endpoints:
  POST /deidentify   — de-identify a PDF, returns de-identified PDF + manifest
  POST /flag         — flag an unexpected result for ops review
  GET  /cases/{id}   — retrieve catalog entries for a case
  GET  /health       — liveness check

Install:
    pip install fastapi uvicorn python-multipart

Run locally:
    uvicorn api_server:app --reload --port 8000

Production (example):
    gunicorn api_server:app -k uvicorn.workers.UvicornWorker -w 2 -b 0.0.0.0:8000

Environment variables:
    DME_DEIDENTIFY_OUT_DIR   — where to store outputs (default: ./api_outputs)
    DME_DEIDENTIFY_FLAGS_DIR — where to store flagged cases (default: ./flagged)
    DME_DEIDENTIFY_SECRET    — simple bearer token for auth (optional)
    DME_DEIDENTIFY_MAX_MB    — max PDF upload size in MB (default: 20)
"""

import base64
import hashlib
import json
import logging
import os
import random
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Optional

# ── FastAPI (gracefully unavailable at import time if not installed) ──────────
try:
    from fastapi import (FastAPI, File, Form, Header, HTTPException,
                         Request, UploadFile, status)
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, Response
    from pydantic import BaseModel, Field
    _FASTAPI_AVAILABLE = True
except ImportError:
    _FASTAPI_AVAILABLE = False
    # Stub so the module can still be imported for testing the helper functions
    class _Stub:
        def __getattr__(self, n): raise ImportError("fastapi not installed")
    FastAPI = _Stub()

from dme_deidentify import FictionConfig, process_pdf, write_manifest

# ─────────────────────────────────────────────────────────────────────────────
# Config from environment
# ─────────────────────────────────────────────────────────────────────────────

OUT_DIR   = Path(os.getenv("DME_DEIDENTIFY_OUT_DIR",   "api_outputs"))
FLAGS_DIR = Path(os.getenv("DME_DEIDENTIFY_FLAGS_DIR", "flagged"))
SECRET    = os.getenv("DME_DEIDENTIFY_SECRET", "")
MAX_MB    = int(os.getenv("DME_DEIDENTIFY_MAX_MB", "20"))

OUT_DIR.mkdir(parents=True, exist_ok=True)
FLAGS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("dme_api")


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models
# ─────────────────────────────────────────────────────────────────────────────

class DeidentifyRequest(BaseModel):
    """
    All fields except pdf_b64 are optional.
    - known_phi:  same structure as phi.json
    - seed:       omit for random; supply the same seed for related docs
    - jitter_pct: 0 = off, 0.07 = ±7% on clinical result values
    """
    pdf_b64:    str  = Field(..., description="Base64-encoded source PDF")
    known_phi:  dict = Field(default_factory=dict)
    seed:       Optional[int]   = None
    jitter_pct: float           = 0.0
    filename:   Optional[str]   = None   # for audit trail only


class DeidentifyResponse(BaseModel):
    job_id:          str
    pdf_b64:         str
    manifest:        dict
    doc_type:        str
    pages:           int
    phi_spans:       int
    fictional_patient: str
    fictional_provider: str
    seed:            int
    date_offset_days: int
    sha256:          str
    elapsed_sec:     float


class FlagRequest(BaseModel):
    """Flag a job for ops review when an unexpected result is observed."""
    job_id:         str
    reason:         str = Field(..., min_length=5)
    operator_note:  Optional[str] = None
    step:           Optional[str] = None   # e.g. "ocr", "extraction", "completion_check"


class FlagResponse(BaseModel):
    flag_id: str
    job_id:  str
    status:  str


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _job_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + \
           "-" + hex(random.randint(0, 0xFFFFFF))[2:].upper().zfill(6)


def _check_auth(authorization: Optional[str]):
    """Very simple bearer-token check. Replace with your IdP/SSO in prod."""
    if not SECRET:
        return   # auth disabled
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Missing Authorization header")
    if authorization[7:] != SECRET:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Invalid token")


# ─────────────────────────────────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="DME De-identification API",
    description=(
        "De-identifies DME order PDFs and supporting clinical documents "
        "(lab results, sleep studies, SOAP notes) for BDD fixture and "
        "model-training use. All output is fictionalized Springfield-universe "
        "data with dates shifted by a random offset."
    ),
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # tighten in production
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    t0 = time.time()
    response = await call_next(request)
    log.info(f"{request.method} {request.url.path} → {response.status_code}"
             f" ({time.time()-t0:.2f}s)")
    return response


# ─────────────────────────────────────────────────────────────────────────────
# POST /deidentify
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/deidentify", response_model=DeidentifyResponse)
async def deidentify(
    body: DeidentifyRequest,
    authorization: Annotated[Optional[str], Header()] = None,
):
    """
    De-identify a PDF.

    Accepts base64-encoded PDF + known PHI fields.
    Returns base64-encoded de-identified PDF, manifest, and processing stats.

    Use the same `seed` for all documents in one patient case so they share
    a consistent fictional identity and date offset.
    """
    _check_auth(authorization)

    # Decode PDF
    try:
        pdf_bytes = base64.b64decode(body.pdf_b64)
    except Exception:
        raise HTTPException(status_code=400, detail="pdf_b64 is not valid base64")

    if len(pdf_bytes) > MAX_MB * 1024 * 1024:
        raise HTTPException(status_code=413,
                            detail=f"PDF exceeds {MAX_MB} MB limit")

    job_id = _job_id()
    job_dir = OUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # Write input to temp file
    filename = body.filename or "upload.pdf"
    input_path  = job_dir / f"input_{filename}"
    output_path = job_dir / f"deid_{filename}"

    with open(input_path, "wb") as f:
        f.write(pdf_bytes)

    t0 = time.time()
    try:
        cfg = FictionConfig.generate(seed=body.seed)
        cfg.jitter_pct = body.jitter_pct

        stats = process_pdf(
            input_path, output_path, cfg, body.known_phi,
            verbose=False,
        )
        mp = write_manifest(cfg, input_path, output_path, body.known_phi, stats)

        elapsed = time.time() - t0

        with open(output_path, "rb") as f:
            out_bytes = f.read()

        with open(mp) as f:
            manifest = json.load(f)

        sha = _sha256_bytes(out_bytes)

        # Save a job record for /cases lookup and flag correlation
        job_record = {
            "job_id":          job_id,
            "case_id":         body.known_phi.get("case_id", ""),
            "filename":        filename,
            "doc_type":        stats["doc_type"],
            "seed":            cfg.seed,
            "date_offset_days":cfg.date_offset_days,
            "phi_spans":       stats["phi_spans_replaced"],
            "fictional_patient": f"{cfg.patient_first} {cfg.patient_last}",
            "sha256":          sha,
            "processed_utc":   datetime.now(timezone.utc).isoformat(),
            "elapsed_sec":     round(elapsed, 2),
            "flags":           [],
        }
        with open(job_dir / "job.json", "w") as f:
            json.dump(job_record, f, indent=2)

        log.info(f"job={job_id} doc={stats['doc_type']} "
                 f"spans={stats['phi_spans_replaced']} "
                 f"patient={cfg.patient_first} {cfg.patient_last} "
                 f"elapsed={elapsed:.2f}s")

        return DeidentifyResponse(
            job_id=job_id,
            pdf_b64=base64.b64encode(out_bytes).decode(),
            manifest=manifest,
            doc_type=stats["doc_type"],
            pages=stats["pages"],
            phi_spans=stats["phi_spans_replaced"],
            fictional_patient=f"{cfg.patient_first} {cfg.patient_last}",
            fictional_provider=cfg.provider_name,
            seed=cfg.seed,
            date_offset_days=cfg.date_offset_days,
            sha256=sha,
            elapsed_sec=round(elapsed, 2),
        )

    except Exception as e:
        log.error(f"job={job_id} error: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────────────────────────────────────
# POST /flag
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/flag", response_model=FlagResponse)
async def flag(
    body: FlagRequest,
    authorization: Annotated[Optional[str], Header()] = None,
):
    """
    Flag a job for ops review.

    When a prescriber, supplier, or ops user observes an unexpected result
    from a de-identified fixture (wrong field extraction, missed PHI, bad
    date shift, etc.), they POST here to queue it for the product ops
    specialist to review, re-annotate, and potentially re-de-identify.

    This is the "end-user flagging loop" from the Phase 4 roadmap.
    """
    _check_auth(authorization)

    flag_id = "FLAG-" + _job_id()

    # Locate the job record to annotate
    job_dir = OUT_DIR / body.job_id
    job_file = job_dir / "job.json"

    flag_record = {
        "flag_id":       flag_id,
        "job_id":        body.job_id,
        "reason":        body.reason,
        "operator_note": body.operator_note,
        "step":          body.step,
        "flagged_utc":   datetime.now(timezone.utc).isoformat(),
        "status":        "pending_review",
    }

    # Write to flagged directory
    flag_path = FLAGS_DIR / f"{flag_id}.json"
    with open(flag_path, "w") as f:
        json.dump(flag_record, f, indent=2)

    # Annotate the job record if it exists
    if job_file.exists():
        try:
            with open(job_file) as f:
                job = json.load(f)
            job["flags"].append(flag_record)
            with open(job_file, "w") as f:
                json.dump(job, f, indent=2)
        except Exception:
            pass   # flag was still written; job annotation is best-effort

    log.info(f"flag={flag_id} job={body.job_id} reason={body.reason!r}")

    return FlagResponse(
        flag_id=flag_id,
        job_id=body.job_id,
        status="pending_review",
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /cases/{case_id}  — list all jobs for a case
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/cases/{case_id}")
async def get_case_jobs(
    case_id: str,
    authorization: Annotated[Optional[str], Header()] = None,
):
    """Return all de-identification jobs associated with a given case_id."""
    _check_auth(authorization)

    jobs = []
    for job_file in sorted(OUT_DIR.glob("*/job.json")):
        try:
            with open(job_file) as f:
                job = json.load(f)
            if job.get("case_id") == case_id:
                jobs.append(job)
        except Exception:
            continue

    return {"case_id": case_id, "jobs": jobs, "count": len(jobs)}


# ─────────────────────────────────────────────────────────────────────────────
# GET /flags  — list pending flags for ops review
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/flags")
async def list_flags(
    status_filter: Optional[str] = "pending_review",
    authorization: Annotated[Optional[str], Header()] = None,
):
    """List flagged jobs queued for ops review."""
    _check_auth(authorization)

    flags = []
    for flag_file in sorted(FLAGS_DIR.glob("FLAG-*.json")):
        try:
            with open(flag_file) as f:
                flag = json.load(f)
            if status_filter is None or flag.get("status") == status_filter:
                flags.append(flag)
        except Exception:
            continue

    return {"flags": flags, "count": len(flags), "status_filter": status_filter}


# ─────────────────────────────────────────────────────────────────────────────
# GET /health
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "version": "2.0.0",
        "utc": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Multipart file-upload alternative (for clients that can't base64)
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/deidentify/upload", response_model=DeidentifyResponse)
async def deidentify_upload(
    file:       UploadFile = File(..., description="PDF file"),
    known_phi:  str  = Form(default="{}", description="JSON string of known PHI fields"),
    seed:       Optional[int]   = Form(default=None),
    jitter_pct: float           = Form(default=0.0),
    authorization: Annotated[Optional[str], Header()] = None,
):
    """
    Multipart form-data alternative to POST /deidentify for clients that
    prefer file uploads over base64 encoding.
    """
    _check_auth(authorization)

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files accepted")

    pdf_bytes = await file.read()

    try:
        phi_dict = json.loads(known_phi)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400,
                            detail="known_phi is not valid JSON")

    req = DeidentifyRequest(
        pdf_b64=base64.b64encode(pdf_bytes).decode(),
        known_phi=phi_dict,
        seed=seed,
        jitter_pct=jitter_pct,
        filename=file.filename,
    )
    return await deidentify(req, authorization=authorization)


# ─────────────────────────────────────────────────────────────────────────────
# Dev entrypoint
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        import uvicorn
        uvicorn.run("api_server:app", host="0.0.0.0", port=8000, reload=True)
    except ImportError:
        print("Install uvicorn to run the dev server:  pip install uvicorn")
