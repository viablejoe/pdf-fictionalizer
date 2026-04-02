"""
vision_ocr.py — Apple Vision OCR wrapper for scanned PDF pages
===============================================================
Extracts text and word-level bounding boxes from a scanned page image using
the macOS Vision framework (VNRecognizeTextRequest), and returns words in
pdfplumber extract_words() format so they slot directly into find_phi_spans()
without any changes to the PHI detection logic.

Coordinate systems
──────────────────
Vision returns bounding boxes as CGRects in normalised coordinates (0–1) with
the origin at the BOTTOM-LEFT of the image — the same convention as PDF/
reportlab. pdfplumber's extract_words() uses TOP-LEFT origin ('top', 'bottom').
The conversion is:

    pdfplumber top    = page_h_pts - (vision_y + vision_h) * page_h_pts
    pdfplumber bottom = page_h_pts - vision_y * page_h_pts

Word-level bounding boxes
─────────────────────────
Vision returns one VNRecognizedTextObservation per text line. Word-level boxes
are obtained by calling boundingBoxForRange:error: on the top candidate for
each whitespace-delimited token within the line. This gives accurate per-word
boxes rather than a single coarse line box, which is what find_phi_spans()
needs for tight PHI region replacement.

Requirements
────────────
    pip install pyobjc-framework-Vision pyobjc-framework-Quartz Pillow

macOS 13 Ventura or later is recommended (recognition accuracy improvements).
VNRecognizeTextRequest is available from macOS 10.15 onwards.

If pyobjc is not installed, HAS_VISION is False and every public function
returns an empty list — callers fall back to the existing no-OCR behaviour.
"""

from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import PIL.Image

log = logging.getLogger(__name__)

# ── Optional dependency guard ────────────────────────────────────────────────

try:
    import Vision                          # pyobjc-framework-Vision
    from Foundation import NSData, NSMakeRange  # pyobjc-framework-Foundation
    import PIL.Image
    HAS_VISION = True
except ImportError:
    HAS_VISION = False


# ── Image extraction ─────────────────────────────────────────────────────────

def extract_page_pil(pypdf_page) -> "PIL.Image.Image | None":
    """
    Extract the raster image embedded in a scanned PDF page.

    For a typical fax-to-PDF document there is one full-page JPEG or TIFF
    image. Multi-image pages (e.g. a letterhead logo + body scan) are not
    composited; only the first image is returned, which covers the body text
    in practice.

    Returns None if no images are found or if extraction fails.
    """
    if not HAS_VISION:
        return None
    try:
        images = list(pypdf_page.images)
    except Exception as exc:
        log.debug("pypdf image extraction failed: %s", exc)
        return None
    if not images:
        return None
    if len(images) > 1:
        log.debug(
            "Page has %d embedded images; using the largest one only.", len(images)
        )
        # Pick the image with the most bytes — usually the page body
        images = sorted(images, key=lambda img: len(img.data), reverse=True)
    try:
        return PIL.Image.open(io.BytesIO(images[0].data)).convert("RGB")
    except Exception as exc:
        log.debug("PIL could not decode embedded image: %s", exc)
        return None


# ── Vision OCR ───────────────────────────────────────────────────────────────

def _bbox_to_plumber(bbox, page_w_pts: float, page_h_pts: float) -> dict:
    """
    Convert a Vision normalised CGRect (bottom-left origin) to pdfplumber
    word-dict coordinates (top-left origin, in PDF points).
    """
    x0 = bbox.origin.x * page_w_pts
    x1 = (bbox.origin.x + bbox.size.width) * page_w_pts
    # Vision y increases upward; pdfplumber 'top' increases downward from top
    y_bottom_pt = bbox.origin.y * page_h_pts
    y_top_pt    = (bbox.origin.y + bbox.size.height) * page_h_pts
    return {
        "x0":     x0,
        "x1":     x1,
        "top":    page_h_pts - y_top_pt,    # pdfplumber top-left
        "bottom": page_h_pts - y_bottom_pt, # pdfplumber top-left
        # Estimate font size from glyph-box height (Vision has no font metadata)
        "size":     max(6.0, y_top_pt - y_bottom_pt),
        "fontname": "Helvetica",
    }


def _observation_to_words(
    obs,
    page_w_pts: float,
    page_h_pts: float,
) -> list[dict]:
    """
    Convert one VNRecognizedTextObservation into a list of pdfplumber-format
    word dicts with per-word bounding boxes.
    """
    candidates = obs.topCandidates_(1)
    if not candidates:
        return []

    candidate  = candidates[0]
    full_text  = candidate.string()
    if not full_text or not full_text.strip():
        return []

    words      = []
    char_pos   = 0

    for token in full_text.split():
        # Find the token's byte position in the full string
        start = full_text.find(token, char_pos)
        if start == -1:
            char_pos += len(token) + 1
            continue
        end = start + len(token)

        # Ask Vision for the precise bounding box of this character range.
        # boundingBoxForRange:error: returns a VNRectangleObservation whose
        # boundingBox is the tight hull around the requested characters.
        word_obs, err = candidate.boundingBoxForRange_error_(
            NSMakeRange(start, len(token)), None
        )
        if err or word_obs is None:
            char_pos = end + 1
            continue

        bbox = word_obs.boundingBox()
        w    = _bbox_to_plumber(bbox, page_w_pts, page_h_pts)
        w["text"] = token
        words.append(w)

        char_pos = end + 1

    return words


def ocr_page(
    pil_image: "PIL.Image.Image",
    page_w_pts: float,
    page_h_pts: float,
) -> list[dict]:
    """
    Run Vision OCR on a PIL image and return words in pdfplumber format.

    Recognition level is set to Accurate (slower but correct for medical text).
    Language correction is enabled to help with DME-domain terminology.
    """
    if not HAS_VISION:
        return []

    buf = io.BytesIO()
    pil_image.save(buf, format="PNG")
    ns_data = NSData.dataWithBytes_length_(buf.getvalue(), len(buf.getvalue()))

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(True)

    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
        ns_data, {}
    )

    ok = handler.performRequests_error_([request], None)
    if not ok:
        log.warning("Vision OCR request failed")
        return []

    words: list[dict] = []
    for obs in (request.results() or []):
        words.extend(_observation_to_words(obs, page_w_pts, page_h_pts))

    log.debug("Vision OCR: %d words extracted", len(words))
    return words


# ── Public API ────────────────────────────────────────────────────────────────

def ocr_pdf_page(
    pypdf_page,
    page_w_pts: float,
    page_h_pts: float,
) -> list[dict]:
    """
    OCR a scanned PDF page and return words in pdfplumber extract_words() format.

    Returns an empty list if:
    - pyobjc / Vision is not installed (HAS_VISION is False)
    - The page contains no extractable embedded image
    - Vision OCR returns no results

    Callers should treat an empty return as a signal to fall back to the
    existing no-OCR scanned-page behaviour (white-box overlay with no PHI spans).
    """
    pil = extract_page_pil(pypdf_page)
    if pil is None:
        log.debug("No raster image found on scanned page — OCR skipped")
        return []
    return ocr_page(pil, page_w_pts, page_h_pts)
