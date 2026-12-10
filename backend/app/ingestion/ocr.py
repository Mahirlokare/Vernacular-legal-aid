"""OCR support for scanned PDF pages using PyMuPDF rendering and Tesseract OCR."""

from __future__ import annotations

import io
import shutil
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

import pymupdf
import pytesseract
from PIL import Image
from pytesseract import Output

from app.config import get_settings
from app.schemas.document import BoundingBox, ExtractionError, ExtractionMethod


@dataclass
class OcrBlock:
    text: str
    bbox: Optional[BoundingBox]
    confidence: Optional[float]


OcrCallable = Callable[[Image.Image, int], Tuple[List[OcrBlock], Optional[ExtractionError]]]


def is_tesseract_available(tesseract_cmd: str = "") -> bool:
    """Return True if a Tesseract binary is configured or found on PATH."""
    if tesseract_cmd:
        return shutil.which(tesseract_cmd) is not None or bool(tesseract_cmd and __import__("os").path.exists(tesseract_cmd))
    return shutil.which("tesseract") is not None


def _default_tesseract_ocr(image: Image.Image, page_number: int) -> Tuple[List[OcrBlock], Optional[ExtractionError]]:
    settings = get_settings()
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    if not is_tesseract_available(settings.tesseract_cmd):
        return [], ExtractionError(
            page_number=page_number,
            stage="ocr",
            message=(
                "Scanned page requires OCR, but Tesseract binary was not found on PATH. "
                "Install Tesseract OCR or configure TESSERACT_CMD in .env."
            ),
        )

    try:
        data = pytesseract.image_to_data(image, output_type=Output.DICT)
    except Exception as exc:
        return [], ExtractionError(
            page_number=page_number,
            stage="ocr",
            message=f"Tesseract OCR failed on page {page_number}: {exc}",
        )

    lines: dict[tuple[int, int, int], List[tuple[str, float, int, int, int, int]]] = {}
    n_items = len(data.get("text", []))
    for idx in range(n_items):
        word = (data["text"][idx] or "").strip()
        if not word:
            continue
        key = (data["block_num"][idx], data["par_num"][idx], data["line_num"][idx])
        conf_raw = float(data["conf"][idx]) if str(data["conf"][idx]) not in {"-1", ""} else -1.0
        left = int(data["left"][idx])
        top = int(data["top"][idx])
        right = left + int(data["width"][idx])
        bottom = top + int(data["height"][idx])
        lines.setdefault(key, []).append((word, conf_raw, left, top, right, bottom))

    # Group lines by block_num into paragraphs
    blocks_map: dict[int, List[tuple[str, float, int, int, int, int]]] = {}
    for (block_num, _par_num, _line_num), words in sorted(lines.items()):
        line_text = " ".join(w[0] for w in words)
        confs = [w[1] for w in words if w[1] >= 0]
        avg_conf = sum(confs) / len(confs) if confs else -1.0
        x0 = min(w[2] for w in words)
        y0 = min(w[3] for w in words)
        x1 = max(w[4] for w in words)
        y1 = max(w[5] for w in words)
        blocks_map.setdefault(block_num, []).append((line_text, avg_conf, x0, y0, x1, y1))

    results: List[OcrBlock] = []
    for _block_num, block_lines in sorted(blocks_map.items()):
        text = " ".join(item[0] for item in block_lines).strip()
        if not text:
            continue
        confs = [item[1] for item in block_lines if item[1] >= 0]
        mean_conf = round(sum(confs) / len(confs), 2) if confs else None
        bbox = BoundingBox(
            x0=float(min(item[2] for item in block_lines)),
            y0=float(min(item[3] for item in block_lines)),
            x1=float(max(item[4] for item in block_lines)),
            y1=float(max(item[5] for item in block_lines)),
        )
        results.append(OcrBlock(text=text, bbox=bbox, confidence=mean_conf))

    return results, None


def run_ocr_on_page(
    page: pymupdf.Page,
    page_number: int,
    dpi: int = 300,
    ocr_fn: Optional[OcrCallable] = None,
) -> Tuple[List[OcrBlock], ExtractionMethod, Optional[ExtractionError]]:
    """Render a PyMuPDF page to a PIL Image and extract OCR blocks."""
    pix = page.get_pixmap(dpi=dpi)
    image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    fn = ocr_fn or _default_tesseract_ocr
    method = ExtractionMethod.CUSTOM_OCR if ocr_fn is not None else ExtractionMethod.TESSERACT_OCR
    blocks, error = fn(image, page_number)
    return blocks, method, error
