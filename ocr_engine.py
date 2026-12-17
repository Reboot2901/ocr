"""
Hybrid Invoice OCR Engine for Streamlit.
- Digital PDFs: Instant native text-layer extraction with word coordinates via PyMuPDF (fitz).
- Scanned PDFs & Scanned Images: High-DPI rasterization + preprocessing + RapidOCR (ONNX Runtime)
  with optional Tesseract (pytesseract) engine support.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import os
import sys
import time
from typing import Callable, List, Optional

if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
    _dll_dir = os.path.dirname(sys.executable)
    if os.path.isdir(_dll_dir):
        os.add_dll_directory(_dll_dir)

import pymupdf
import numpy as np
from PIL import Image

from preprocessor import normalize_image, preprocess_for_ocr

_RAPID_OCR_INSTANCE = None


def _get_rapid_ocr():
    global _RAPID_OCR_INSTANCE
    if _RAPID_OCR_INSTANCE is None:
        from rapidocr_onnxruntime import RapidOCR

        _RAPID_OCR_INSTANCE = RapidOCR()
    return _RAPID_OCR_INSTANCE


@dataclass
class PageExtraction:
    page_number: int
    width: int
    height: int
    original_image: Image.Image
    preprocessed_image: Image.Image
    text: str
    words: List[dict] = field(default_factory=list)
    confidence: int = 0
    method: str = "OCR"


@dataclass
class DocumentExtraction:
    pages: List[PageExtraction]
    full_text: str
    avg_confidence: int
    extraction_method: str
    duration_ms: int


def _reconstruct_lines_from_tokens(tokens: List[dict]) -> str:
    """
    Group word/span tokens into horizontal text lines sorted top-to-bottom, left-to-right,
    preserving wide column gaps so invoice tables & two-column headers parse accurately.
    """
    if not tokens:
        return ""

    sorted_tokens = sorted(tokens, key=lambda t: (t["mid_y"], t["x0"]))
    lines: List[dict] = []

    for tok in sorted_tokens:
        tolerance = max(8.0, tok["height"] * 0.55)
        placed = False
        if lines and abs(tok["mid_y"] - lines[-1]["avg_y"]) <= tolerance:
            line = lines[-1]
            line["items"].append(tok)
            n = len(line["items"])
            line["avg_y"] = (line["avg_y"] * (n - 1) + tok["mid_y"]) / n
            placed = True

        if not placed:
            lines.append({"avg_y": tok["mid_y"], "items": [tok]})

    output_lines: List[str] = []
    for line in lines:
        items = sorted(line["items"], key=lambda t: t["x0"])
        parts: List[str] = []
        prev_x1: Optional[float] = None
        for tok in items:
            if prev_x1 is not None:
                gap = tok["x0"] - prev_x1
                if gap > tok["height"] * 1.6:
                    parts.append("   ")
                elif gap > tok["height"] * 0.12:
                    parts.append(" ")
            parts.append(tok["text"])
            prev_x1 = tok["x1"]
        output_lines.append("".join(parts).strip())

    return "\n".join(l for l in output_lines if l)


def _extract_native_pdf_page(page: pymupdf.Page, scale: float) -> tuple[str, List[dict], int]:
    """Extract embedded text & bounding boxes from a digital PDF page."""
    raw_words = page.get_text("words")  # (x0, y0, x1, y1, word, block, line, word_no)
    if not raw_words:
        return "", [], 0

    tokens = []
    words = []
    for x0, y0, x1, y1, word, *_ in raw_words:
        w_str = str(word).strip()
        if not w_str:
            continue
        sx0, sy0, sx1, sy1 = x0 * scale, y0 * scale, x1 * scale, y1 * scale
        h = max(8.0, sy1 - sy0)
        tokens.append(
            {
                "text": w_str,
                "x0": sx0,
                "y0": sy0,
                "x1": sx1,
                "y1": sy1,
                "mid_y": (sy0 + sy1) / 2.0,
                "height": h,
            }
        )
        words.append(
            {
                "text": w_str,
                "confidence": 99.0,
                "bbox": {"x0": sx0, "y0": sy0, "x1": sx1, "y1": sy1},
            }
        )

    text = _reconstruct_lines_from_tokens(tokens)
    char_count = len("".join(text.split()))
    return text, words, char_count


def _run_rapidocr(image: Image.Image) -> tuple[str, List[dict], int]:
    """Run RapidOCR (PaddleOCR ONNX) on a preprocessed PIL image."""
    engine = _get_rapid_ocr()
    img_np = np.asarray(image.convert("RGB"))
    result, _ = engine(img_np)

    if not result:
        return "", [], 0

    tokens = []
    words = []
    confidences = []

    for item in result:
        box, text, score = item[0], str(item[1]).strip(), float(item[2])
        if not text:
            continue
        xs = [pt[0] for pt in box]
        ys = [pt[1] for pt in box]
        x0, x1 = float(min(xs)), float(max(xs))
        y0, y1 = float(min(ys)), float(max(ys))
        conf_pct = round(score * 100.0, 1)
        confidences.append(conf_pct)

        tokens.append(
            {
                "text": text,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "mid_y": (y0 + y1) / 2.0,
                "height": max(8.0, y1 - y0),
            }
        )
        words.append(
            {
                "text": text,
                "confidence": conf_pct,
                "bbox": {"x0": x0, "y0": y0, "x1": x1, "y1": y1},
            }
        )

    full_text = _reconstruct_lines_from_tokens(tokens)
    avg_conf = int(round(sum(confidences) / len(confidences))) if confidences else 0
    return full_text, words, avg_conf


def _run_tesseract(image: Image.Image, lang: str = "eng") -> tuple[str, List[dict], int]:
    """Optional Tesseract OCR backend (requires pytesseract + system Tesseract binary)."""
    try:
        import pytesseract
    except ImportError as exc:
        raise RuntimeError(
            "pytesseract is not installed. Use 'RapidOCR (Built-in)' or install pytesseract + Tesseract OCR."
        ) from exc

    data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)
    tokens = []
    words = []
    confs = []

    n = len(data["text"])
    for i in range(n):
        txt = str(data["text"][i]).strip()
        if not txt:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = 0.0
        if conf < 0:
            conf = 0.0

        x0 = float(data["left"][i])
        y0 = float(data["top"][i])
        w = float(data["width"][i])
        h = float(data["height"][i])
        x1 = x0 + w
        y1 = y0 + h

        confs.append(conf)
        tokens.append(
            {
                "text": txt,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "mid_y": (y0 + y1) / 2.0,
                "height": max(8.0, h),
            }
        )
        words.append(
            {
                "text": txt,
                "confidence": round(conf, 1),
                "bbox": {"x0": x0, "y0": y0, "x1": x1, "y1": y1},
            }
        )

    full_text = _reconstruct_lines_from_tokens(tokens)
    avg_conf = int(round(sum(confs) / len(confs))) if confs else 0
    return full_text, words, avg_conf


def _run_ocr_backend(image: Image.Image, engine_name: str, lang: str) -> tuple[str, List[dict], int]:
    if engine_name == "tesseract":
        return _run_tesseract(image, lang=lang)
    return _run_rapidocr(image)


def extract_invoice_document(
    file_bytes: bytes,
    filename: str,
    *,
    ocr_engine: str = "rapidocr",
    preprocess_mode: str = "auto",
    force_ocr: bool = False,
    rotation_deg: int = 0,
    tesseract_lang: str = "eng",
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> DocumentExtraction:
    """
    Process a PDF (digital or scanned, single or multi-page) or scanned image invoice.
    """
    t0 = time.perf_counter()
    is_pdf = filename.lower().endswith(".pdf") or file_bytes[:5] == b"%PDF-"
    pages: List[PageExtraction] = []

    def report(pct: float, msg: str):
        if progress_callback:
            progress_callback(min(1.0, max(0.0, pct)), msg)

    if is_pdf:
        report(0.05, "Opening PDF document...")
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        num_pages = len(doc)
        render_scale = 2.4  # ~173 DPI crisp rendering

        try:
            for idx in range(num_pages):
                page_num = idx + 1
                report((idx / max(1, num_pages)) * 0.85 + 0.05, f"Processing PDF page {page_num} of {num_pages}...")
                page = doc[idx]

                # Render page to PIL image
                mat = pymupdf.Matrix(render_scale, render_scale).prerotate(rotation_deg)
                pix = page.get_pixmap(matrix=mat, alpha=False)
                orig_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                pre_img = preprocess_for_ocr(orig_img, mode=preprocess_mode)

                # Native text layer check (only when rotation == 0 and force_ocr is False)
                native_text, native_words, char_count = ("", [], 0)
                if not force_ocr and rotation_deg % 360 == 0:
                    native_text, native_words, char_count = _extract_native_pdf_page(page, render_scale)

                if char_count >= 35:
                    pages.append(
                        PageExtraction(
                            page_number=page_num,
                            width=orig_img.width,
                            height=orig_img.height,
                            original_image=orig_img,
                            preprocessed_image=pre_img,
                            text=native_text,
                            words=native_words,
                            confidence=99,
                            method="PDF Text Layer",
                        )
                    )
                else:
                    report(
                        (idx / max(1, num_pages)) * 0.85 + 0.12,
                        f"Running OCR on scanned PDF page {page_num}/{num_pages}...",
                    )
                    ocr_text, ocr_words, conf = _run_ocr_backend(pre_img, ocr_engine, tesseract_lang)
                    pages.append(
                        PageExtraction(
                            page_number=page_num,
                            width=orig_img.width,
                            height=orig_img.height,
                            original_image=orig_img,
                            preprocessed_image=pre_img,
                            text=ocr_text,
                            words=ocr_words,
                            confidence=conf,
                            method="Scanned PDF OCR",
                        )
                    )
        finally:
            doc.close()
    else:
        report(0.10, "Loading & enhancing scanned image...")
        raw_img = Image.open(io.BytesIO(file_bytes))
        orig_img = normalize_image(raw_img, rotation_deg=rotation_deg)
        pre_img = preprocess_for_ocr(orig_img, mode=preprocess_mode)

        report(0.35, f"Running OCR ({'RapidOCR' if ocr_engine == 'rapidocr' else 'Tesseract'})...")
        ocr_text, ocr_words, conf = _run_ocr_backend(pre_img, ocr_engine, tesseract_lang)

        pages.append(
            PageExtraction(
                page_number=1,
                width=orig_img.width,
                height=orig_img.height,
                original_image=orig_img,
                preprocessed_image=pre_img,
                text=ocr_text,
                words=ocr_words,
                confidence=conf,
                method="Image OCR",
            )
        )

    report(0.95, "Parsing structured invoice fields...")

    if len(pages) > 1:
        full_text = "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in pages).strip()
    else:
        full_text = pages[0].text.strip() if pages else ""

    avg_conf = int(round(sum(p.confidence for p in pages) / len(pages))) if pages else 0
    methods = sorted({p.method for p in pages})
    extraction_method = methods[0] if len(methods) == 1 else "Hybrid PDF + OCR"
    duration_ms = int(round((time.perf_counter() - t0) * 1000))

    report(1.0, "Extraction complete!")

    return DocumentExtraction(
        pages=pages,
        full_text=full_text,
        avg_confidence=avg_conf,
        extraction_method=extraction_method,
        duration_ms=duration_ms,
    )
