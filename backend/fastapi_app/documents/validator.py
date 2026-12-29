"""Strict file size, extension, MIME, and magic-byte validation before saving uploads."""

from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import re

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from config import Config

from ..core.errors import AppError, BusinessValidationError

ALLOWED_MIME_BY_EXT: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
}


@dataclass(frozen=True)
class ValidatedUpload:
    """Verified file payload safe to write into private non-public storage."""

    safe_filename: str
    ext: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    data: bytes


def sanitize_filename(raw_name: str | None) -> str:
    """Strip directory traversal paths and unsafe characters for display metadata only."""
    base = Path(raw_name or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return (cleaned or "document")[:200]


def validate_upload_bytes(
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    max_bytes: int | None = None,
) -> ValidatedUpload:
    """Validate upload size, extension, MIME header, magic bytes, and structural integrity."""
    size_limit = int(max_bytes if max_bytes is not None else Config.MAX_UPLOAD_BYTES)
    if not raw_bytes:
        raise BusinessValidationError("Uploaded file is empty.", code="empty_file", status_code=400)

    if len(raw_bytes) > size_limit:
        max_mb = round(size_limit / (1024 * 1024), 2)
        raise AppError(
            f"File exceeds maximum allowed size of {max_mb} MB.",
            status_code=413,
            code="file_too_large",
        )

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        raise BusinessValidationError(
            "Unsupported file extension. Only PDF, PNG, and JPEG files are allowed.",
            code="unsupported_file_type",
            status_code=400,
        )

    norm_mime = (content_type or "").split(";")[0].strip().lower()
    if norm_mime and norm_mime != "application/octet-stream" and norm_mime not in ALLOWED_MIME_BY_EXT[ext]:
        raise BusinessValidationError(
            f"Content type '{norm_mime}' does not match file extension '{ext}'.",
            code="mime_mismatch",
            status_code=400,
        )

    # Verify actual binary magic header + structural parsing (blocks renamed .exe or scripts)
    canonical_mime = "application/pdf" if ext == ".pdf" else ("image/png" if ext == ".png" else "image/jpeg")

    if ext == ".pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise BusinessValidationError(
                "Invalid PDF header signature. Malicious or non-PDF content rejected.",
                code="invalid_file_signature",
                status_code=400,
            )
        try:
            reader = PdfReader(io.BytesIO(raw_bytes), strict=False)
            if len(reader.pages) < 1:
                raise BusinessValidationError("PDF contains zero readable pages.", code="corrupt_file", status_code=400)
        except BusinessValidationError:
            raise
        except (PdfReadError, Exception) as exc:
            raise BusinessValidationError(
                "Corrupt or unreadable PDF file.",
                code="corrupt_file",
                status_code=400,
            ) from exc

    elif ext == ".png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise BusinessValidationError(
                "Invalid PNG header signature.",
                code="invalid_file_signature",
                status_code=400,
            )
        _verify_image(raw_bytes, expected_format="PNG")

    else:
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise BusinessValidationError(
                "Invalid JPEG header signature.",
                code="invalid_file_signature",
                status_code=400,
            )
        _verify_image(raw_bytes, expected_format="JPEG")

    digest = hashlib.sha256(raw_bytes).hexdigest()
    return ValidatedUpload(
        safe_filename=safe_name,
        ext=ext,
        mime_type=canonical_mime,
        file_size_bytes=len(raw_bytes),
        sha256_hash=digest,
        data=raw_bytes,
    )


_MAX_IMAGE_PIXELS = 25_000_000


def _verify_image(raw_bytes: bytes, *, expected_format: str) -> None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if (img.format or "").upper() != expected_format:
                raise BusinessValidationError(
                    f"Image payload format does not match {expected_format}.",
                    code="invalid_file_signature",
                    status_code=400,
                )
            w, h = img.size
            if w <= 0 or h <= 0 or (w * h) > _MAX_IMAGE_PIXELS:
                raise BusinessValidationError(
                    "Image dimensions exceed the maximum safe pixel limit (25 MP).",
                    code="image_dimensions_too_large",
                    status_code=400,
                )
            img.verify()
        # Re-open and decode pixel buffer safely to catch truncated image bodies
        with Image.open(io.BytesIO(raw_bytes)) as img2:
            w2, h2 = img2.size
            if w2 <= 0 or h2 <= 0 or (w2 * h2) > _MAX_IMAGE_PIXELS:
                raise BusinessValidationError(
                    "Image dimensions exceed the maximum safe pixel limit (25 MP).",
                    code="image_dimensions_too_large",
                    status_code=400,
                )
            img2.load()
    except BusinessValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Exception) as exc:
        raise BusinessValidationError(
            "Corrupt or unreadable image file.",
            code="corrupt_file",
            status_code=400,
        ) from exc
