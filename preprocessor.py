"""
Image preprocessing & OCR bounding-box visualization utilities for scanned invoices.
Uses Pillow + NumPy with zero external system binary dependencies.
"""

from __future__ import annotations

from typing import Iterable
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps


def normalize_image(
    image: Image.Image,
    rotation_deg: int = 0,
    min_width: int = 1400,
    max_width: int = 2400,
) -> Image.Image:
    """Apply EXIF orientation, optional user rotation, and smart OCR scaling."""
    img = ImageOps.exif_transpose(image).convert("RGB")

    rot = rotation_deg % 360
    if rot:
        # PIL rotates counter-clockwise; negate for clockwise UI rotation
        img = img.rotate(-rot, expand=True, fillcolor=(255, 255, 255))

    w, h = img.size
    scale = 1.0
    if w < min_width:
        scale = min(2.5, min_width / max(1, w))
    elif w > max_width:
        scale = max_width / w

    if abs(scale - 1.0) > 0.02:
        new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    return img


def _otsu_threshold(gray_arr: np.ndarray) -> int:
    """Compute Otsu's optimal binary threshold on a uint8 grayscale array."""
    hist, _ = np.histogram(gray_arr.ravel(), bins=256, range=(0, 256))
    total = gray_arr.size
    if total == 0:
        return 160

    bins = np.arange(256, dtype=np.float64)
    weight_bg = np.cumsum(hist)
    weight_fg = total - weight_bg

    sum_total = np.dot(hist, bins)
    sum_bg = np.cumsum(hist * bins)

    valid = (weight_bg > 0) & (weight_fg > 0)
    mean_bg = np.zeros(256, dtype=np.float64)
    mean_fg = np.zeros(256, dtype=np.float64)
    mean_bg[valid] = sum_bg[valid] / weight_bg[valid]
    mean_fg[valid] = (sum_total - sum_bg[valid]) / weight_fg[valid]

    between_var = np.zeros(256, dtype=np.float64)
    between_var[valid] = weight_bg[valid] * weight_fg[valid] * (mean_bg[valid] - mean_fg[valid]) ** 2
    return int(np.argmax(between_var))


def preprocess_for_ocr(image: Image.Image, mode: str = "auto") -> Image.Image:
    """
    Enhance scanned/photographed invoices prior to OCR.
    Modes:
      - 'none': return original RGB
      - 'auto': grayscale + percentile contrast stretch + mild unsharp + paper white lift
      - 'grayscale': grayscale + contrast stretch + stronger sharpen
      - 'binarize': grayscale + contrast stretch + Otsu high-contrast B&W
    """
    if mode == "none":
        return image.convert("RGB")

    gray_img = image.convert("L")
    arr = np.asarray(gray_img, dtype=np.float32)

    # Percentile auto-levels contrast stretch (1%..98%)
    p_low = float(np.percentile(arr, 1))
    p_high = float(np.percentile(arr, 98))
    span = max(12.0, p_high - p_low)
    stretched = np.clip((arr - p_low) * 255.0 / span, 0, 255).astype(np.uint8)

    enhanced = Image.fromarray(stretched, mode="L")
    enhanced = enhanced.filter(
        ImageFilter.UnsharpMask(
            radius=1.4,
            percent=125 if mode == "auto" else 160,
            threshold=3,
        )
    )

    out_arr = np.asarray(enhanced, dtype=np.uint8).copy()

    if mode == "binarize":
        thresh = max(70, min(235, _otsu_threshold(out_arr) - 6))
        out_arr = np.where(out_arr >= thresh, 255, 0).astype(np.uint8)
    else:
        white_lift = 232 if mode == "auto" else 245
        out_arr[out_arr > white_lift] = 255

    return Image.fromarray(out_arr, mode="L").convert("RGB")


def draw_ocr_boxes(image: Image.Image, words: Iterable[dict]) -> Image.Image:
    """
    Draw semi-transparent color-coded bounding boxes over detected OCR words/lines.
      - Green: >= 85% confidence
      - Amber: 60% - 84% confidence
      - Red:   < 60% confidence
    """
    base = image.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    for w in words:
        bbox = w.get("bbox")
        if not bbox:
            continue
        x0, y0, x1, y1 = bbox["x0"], bbox["y0"], bbox["x1"], bbox["y1"]
        conf = float(w.get("confidence", 0))

        if conf >= 85:
            fill = (16, 185, 129, 36)
            outline = (5, 150, 105, 185)
        elif conf >= 60:
            fill = (245, 158, 11, 44)
            outline = (217, 119, 6, 200)
        else:
            fill = (239, 68, 68, 48)
            outline = (220, 38, 38, 210)

        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=2)

    combined = Image.alpha_composite(base, overlay)
    return combined.convert("RGB")
