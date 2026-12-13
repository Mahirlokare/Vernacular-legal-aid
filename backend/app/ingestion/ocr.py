"""OCR support for scanned PDF pages using image preprocessing, Tesseract OCR, and offline RapidOCR fallback."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Tuple

import pymupdf
import pytesseract
from PIL import Image, ImageFilter, ImageOps
from pytesseract import Output

from app.config import get_settings
from app.schemas.document import BoundingBox, ExtractionError, ExtractionMethod


@dataclass
class OcrBlock:
    text: str
    bbox: Optional[BoundingBox]
    confidence: Optional[float]


OcrCallable = Callable[[Image.Image, int], Tuple[List[OcrBlock], Optional[ExtractionError]]]

_RAPIDOCR_ENGINE: Any = None


def is_tesseract_available(tesseract_cmd: str = "") -> bool:
    """Return True if a Tesseract binary is configured or found on PATH."""
    if tesseract_cmd:
        return shutil.which(tesseract_cmd) is not None or os.path.exists(tesseract_cmd)
    return shutil.which("tesseract") is not None


def is_rapidocr_available() -> bool:
    """Return True if offline rapidocr_onnxruntime is installed."""
    return bool(importlib.util.find_spec("rapidocr_onnxruntime"))


def _get_rapidocr_engine() -> Any:
    global _RAPIDOCR_ENGINE
    if _RAPIDOCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _RAPIDOCR_ENGINE = RapidOCR()
    return _RAPIDOCR_ENGINE


def _preprocess_for_ocr(image: Image.Image) -> Image.Image:
    """Normalize contrast and sharpness on faded/skewed legal scans before OCR."""
    gray = ImageOps.grayscale(image)
    contrasted = ImageOps.autocontrast(gray, cutoff=1)
    sharpened = contrasted.filter(ImageFilter.SHARPEN)
    return sharpened.convert("RGB")


def _rapidocr_fallback(image: Image.Image, page_number: int) -> Tuple[List[OcrBlock], Optional[ExtractionError]]:
    try:
        import numpy as np

        engine = _get_rapidocr_engine()
        arr = np.array(image)
        result, _elapse = engine(arr)
    except Exception as exc:
        return [], ExtractionError(
            page_number=page_number,
            stage="ocr",
            message=f"Offline RapidOCR failed on page {page_number}: {exc}",
        )

    if not result:
        return [], None

    # Sort detected OCR lines top-to-bottom, left-to-right and group closely-spaced lines into paragraphs
    lines_with_coords: List[Tuple[float, float, float, float, str, float]] = []
    for item in result:
        box, txt, score = item[0], str(item[1] or "").strip(), float(item[2] or 0.0)
        if not txt or not box:
            continue
        xs = [float(pt[0]) for pt in box]
        ys = [float(pt[1]) for pt in box]
        lines_with_coords.append((min(ys), min(xs), max(xs), max(ys), txt, round(score * 100.0, 2)))

    lines_with_coords.sort(key=lambda r: (round(r[0] / 12.0), r[1]))
    blocks: List[OcrBlock] = []
    cur_lines: List[str] = []
    cur_confs: List[float] = []
    cur_box = [1e9, 1e9, 0.0, 0.0]
    prev_y: Optional[float] = None

    def _flush() -> None:
        if not cur_lines:
            return
        avg_c = round(sum(cur_confs) / len(cur_confs), 2) if cur_confs else None
        blocks.append(
            OcrBlock(
                text=" ".join(cur_lines).strip(),
                bbox=BoundingBox(x0=cur_box[0], y0=cur_box[1], x1=cur_box[2], y1=cur_box[3]),
                confidence=avg_c,
            )
        )
        cur_lines.clear()
        cur_confs.clear()
        cur_box[0], cur_box[1], cur_box[2], cur_box[3] = 1e9, 1e9, 0.0, 0.0

    for y0, x0, x1, y1, txt, conf in lines_with_coords:
        line_h = max(8.0, y1 - y0)
        if prev_y is not None and (y0 - prev_y) > line_h * 1.9:
            _flush()
        cur_lines.append(txt)
        cur_confs.append(conf)
        cur_box[0] = min(cur_box[0], x0)
        cur_box[1] = min(cur_box[1], y0)
        cur_box[2] = max(cur_box[2], x1)
        cur_box[3] = max(cur_box[3], y1)
        prev_y = y1
    _flush()

    return blocks, None


def _default_tesseract_ocr(image: Image.Image, page_number: int) -> Tuple[List[OcrBlock], Optional[ExtractionError]]:
    settings = get_settings()
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    if not is_tesseract_available(settings.tesseract_cmd):
        return [], ExtractionError(
            page_number=page_number,
            stage="ocr",
            message=(
                "Scanned page requires OCR, and neither Tesseract nor RapidOCR succeeded. "
                "Install Tesseract OCR or rapidocr-onnxruntime."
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
    dpi: int = 250,
    ocr_fn: Optional[OcrCallable] = None,
) -> Tuple[List[OcrBlock], ExtractionMethod, Optional[ExtractionError]]:
    """Render a PyMuPDF page, preprocess scan contrast, and extract OCR blocks via Tesseract or RapidOCR."""
    pix = page.get_pixmap(dpi=dpi)
    raw_img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    if ocr_fn is not None:
        blocks, error = ocr_fn(raw_img, page_number)
        return blocks, ExtractionMethod.CUSTOM_OCR, error

    proc_img = _preprocess_for_ocr(raw_img)
    settings = get_settings()
    if is_tesseract_available(settings.tesseract_cmd):
        blocks, error = _default_tesseract_ocr(proc_img, page_number)
        return blocks, ExtractionMethod.TESSERACT_OCR, error

    if is_rapidocr_available():
        blocks, error = _rapidocr_fallback(proc_img, page_number)
        return blocks, ExtractionMethod.RAPIDOCR, error

    blocks, error = _default_tesseract_ocr(proc_img, page_number)
    return blocks, ExtractionMethod.TESSERACT_OCR, error
