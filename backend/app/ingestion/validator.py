"""Upload file validation for PDF ingestion."""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from app.config import get_settings


class FileValidationError(ValueError):
    """Raised when an uploaded file fails safety, type, size, or PDF integrity checks."""


def sanitize_filename(filename: str) -> str:
    """Return a safe single-segment filename preserving the .pdf extension."""
    base = Path(filename or "document.pdf").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    if not cleaned:
        cleaned = "document.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned


def validate_pdf_bytes(content: bytes, filename: str, max_bytes: int | None = None) -> str:
    """Validate uploaded PDF bytes for type, size, emptiness, and readability.

    Returns the sanitized filename if valid; otherwise raises FileValidationError.
    """
    settings = get_settings()
    limit = max_bytes if max_bytes is not None else settings.max_upload_bytes

    if not filename or not filename.lower().endswith(".pdf"):
        raise FileValidationError("Unsupported file type. Only PDF (.pdf) files are accepted.")

    if not content:
        raise FileValidationError("Uploaded file is empty.")

    if len(content) > limit:
        max_mb = limit / (1024 * 1024)
        raise FileValidationError(f"File exceeds the maximum allowed size of {max_mb:.1f} MB.")

    if not content.lstrip().startswith(b"%PDF-"):
        raise FileValidationError("Invalid PDF signature. The file does not appear to be a valid PDF.")

    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.page_count == 0:
                raise FileValidationError("The PDF contains zero pages.")
            if doc.is_encrypted:
                raise FileValidationError("Password-protected or encrypted PDFs are not supported.")
    except FileValidationError:
        raise
    except Exception as exc:
        raise FileValidationError(f"Corrupted or unreadable PDF document: {exc}") from exc

    return sanitize_filename(filename)
