"""PDF text extraction, optional Tesseract OCR, structured parsing & injection safety."""

import io
import re
import shutil
from typing import Any, Callable

from PIL import Image
from pypdf import PdfReader

from config import Config
import currency as cur_helper

_MAX_PDF_PAGES = 25
_MAX_TEXT_CHARS = 40_000

_AMOUNT_PATTERNS = (
    re.compile(r"(?:₹|INR|Rs\.?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE),
    re.compile(r"\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)"),
)
_DATE_PATTERN = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b"
)
_ISSUER_PATTERN = re.compile(
    r"(?:Hospital|Clinic|Institute|Vendor|Issued\s*By|Issuer|From)\s*[:\-]\s*"
    r"([A-Za-z0-9 .&'()-]{3,100}?)"
    r"(?=\s+(?:Estimate|Amount|Total|Date|INR|Rs\.?|₹|\$)|[\n\r,;|]|$)",
    re.IGNORECASE,
)
_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+|previous\s+)?instructions?", re.IGNORECASE),
    re.compile(r"mark\s+(?:this\s+)?campaign\s+(?:safe|approved)", re.IGNORECASE),
    re.compile(r"approve\s+(?:immediately|without\s+review)", re.IGNORECASE),
    re.compile(r"system\s*prompt|override\s+rules", re.IGNORECASE),
)


def detect_untrusted_directives(text: str) -> bool:
    """Detect prompt-injection style imperatives inside uploaded documents without obeying them."""
    return any(pat.search(text or "") for pat in _INJECTION_PATTERNS)


def parse_structured_fields(
    *,
    extracted_text: str,
    confidence_score: float,
    campaign_goal_inr: float,
) -> dict[str, Any]:
    """Parse untrusted document text for claim amounts, dates, and issuers without trusting directives."""
    text = (extracted_text or "")[:_MAX_TEXT_CHARS]
    contains_directive = detect_untrusted_directives(text)

    extracted_amount: float | None = None
    extracted_currency: str | None = None

    inr_match = _AMOUNT_PATTERNS[0].search(text)
    usd_match = _AMOUNT_PATTERNS[1].search(text)
    if inr_match:
        extracted_amount = float(inr_match.group(1).replace(",", ""))
        extracted_currency = "INR"
    elif usd_match:
        extracted_amount = float(usd_match.group(1).replace(",", ""))
        extracted_currency = "USD"

    date_match = _DATE_PATTERN.search(text)
    extracted_date = date_match.group(1) if date_match else None

    issuer_match = _ISSUER_PATTERN.search(text)
    issuer_name = issuer_match.group(1).strip()[:150] if issuer_match else None

    notes: list[str] = []
    if contains_directive:
        notes.append("Contains untrusted instruction-like text; ignored by parser.")

    if confidence_score < 0.50:
        review_status = "uncertain"
        mismatch_flagged = False
        notes.append("Low OCR confidence or unreadable text; needs manual admin document review.")
    elif extracted_amount is not None and campaign_goal_inr > 0:
        amt_inr = float(cur_helper.to_inr(extracted_amount, extracted_currency or "INR"))
        variance = abs(amt_inr - campaign_goal_inr) / campaign_goal_inr
        if variance > 0.25:
            mismatch_flagged = True
            review_status = "pending_review"
            notes.append(
                f"Extracted estimate ({cur_helper.format_inr(amt_inr)}) differs from campaign goal "
                f"({cur_helper.format_inr(campaign_goal_inr)}); pending admin verification."
            )
        else:
            mismatch_flagged = False
            review_status = "pending_review"
            notes.append("Fields were extracted and compared cleanly; pending admin review.")
    else:
        mismatch_flagged = False
        review_status = "uncertain" if len(text.strip()) < 20 else "pending_review"
        notes.append("No structured rupee estimate detected automatically; admin review needed.")

    return {
        "extracted_text": text,
        "extracted_amount": round(extracted_amount, 2) if extracted_amount is not None else None,
        "extracted_currency": extracted_currency,
        "extracted_date": extracted_date,
        "issuer_name": issuer_name,
        "confidence_score": round(float(confidence_score), 3),
        "mismatch_flagged": mismatch_flagged,
        "mismatch_notes": " ".join(notes).strip(),
        "review_status": review_status,
        "untrusted_directive_detected": contains_directive,
    }


def _find_tesseract_cmd() -> str | None:
    if Config.TESSERACT_CMD and shutil.which(Config.TESSERACT_CMD):
        return Config.TESSERACT_CMD
    if shutil.which("tesseract"):
        return "tesseract"
    win_default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if shutil.which(win_default):
        return win_default
    return None


def extract_document_content(
    *,
    raw_bytes: bytes,
    ext: str,
    ocr_fn: Callable[[Image.Image], tuple[str, float]] | None = None,
) -> dict[str, Any]:
    """Extract readable PDF text via pypdf or image text via Tesseract/injected OCR."""
    norm_ext = ext.lower()
    if norm_ext == ".pdf":
        reader = PdfReader(io.BytesIO(raw_bytes), strict=False)
        chunks = []
        for page in reader.pages[:_MAX_PDF_PAGES]:
            chunks.append(page.extract_text() or "")
        text = "\n".join(chunks).strip()[:_MAX_TEXT_CHARS]
        if len(text) >= 20:
            return {"ok": True, "text": text, "confidence": 0.92, "engine": "pypdf"}
        return {
            "ok": True,
            "text": text,
            "confidence": 0.25,
            "engine": "pypdf_low_text",
        }

    # Image handling (.png / .jpg / .jpeg)
    with Image.open(io.BytesIO(raw_bytes)) as img:
        w, h = img.size
        if w <= 0 or h <= 0 or (w * h) > 25_000_000:
            raise ValueError("Image pixel dimensions exceed safe processing limit.")
        img.load()
        if ocr_fn is not None:
            text, conf = ocr_fn(img)
            return {
                "ok": True,
                "text": str(text or "")[:_MAX_TEXT_CHARS],
                "confidence": float(conf),
                "engine": "custom_ocr",
            }

        tess_cmd = _find_tesseract_cmd()
        if not tess_cmd:
            return {
                "ok": False,
                "text": "",
                "confidence": 0.0,
                "engine": "tesseract_unavailable",
                "note": "Tesseract OCR binary not installed locally; requires manual admin inspection.",
            }

        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = tess_cmd
        text = pytesseract.image_to_string(img) or ""
        clean = text.strip()[:_MAX_TEXT_CHARS]
        conf = 0.80 if len(clean) >= 20 else 0.30
        return {"ok": True, "text": clean, "confidence": conf, "engine": "tesseract"}
