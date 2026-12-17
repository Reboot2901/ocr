"""
Sample invoice generators (Digital PDF via PyMuPDF + Scanned Paper PNG via Pillow)
so users can test both extraction pipelines immediately inside Streamlit.
"""

from __future__ import annotations

import io
import os
import sys

if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
    _dll_dir = os.path.dirname(sys.executable)
    if os.path.isdir(_dll_dir):
        os.add_dll_directory(_dll_dir)

import pymupdf
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def generate_sample_digital_pdf() -> tuple[str, bytes]:
    """Generate a real single-page digital PDF invoice with embedded text."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    # Header band
    page.draw_rect(pymupdf.Rect(0, 0, 595, 110), color=None, fill=(0.96, 0.97, 0.99))

    page.insert_text((44, 40), "NORTHSTAR CLOUD SYSTEMS INC.", fontsize=16, fontname="hebo", color=(0.06, 0.09, 0.16))
    page.insert_text((44, 58), "450 Mission Street, Suite 1200, San Francisco, CA 94105", fontsize=9.5, fontname="helv", color=(0.28, 0.33, 0.41))
    page.insert_text((44, 73), "billing@northstarcloud.io  |  +1 (415) 555-0194", fontsize=9.5, fontname="helv", color=(0.28, 0.33, 0.41))
    page.insert_text((44, 88), "Tax ID: EIN 94-3829104", fontsize=9.5, fontname="helv", color=(0.28, 0.33, 0.41))

    page.insert_text((425, 40), "TAX INVOICE", fontsize=17, fontname="hebo", color=(0.14, 0.39, 0.92))
    page.insert_text((390, 60), "Invoice Number: INV-2026-0842", fontsize=9.5, fontname="hebo", color=(0.06, 0.09, 0.16))
    page.insert_text((390, 75), "Invoice Date: 2026-12-10", fontsize=9.5, fontname="helv", color=(0.06, 0.09, 0.16))
    page.insert_text((390, 90), "Due Date: 2027-01-09", fontsize=9.5, fontname="helv", color=(0.06, 0.09, 0.16))

    # Bill To & Metadata
    page.insert_text((44, 142), "Bill To:", fontsize=10, fontname="hebo", color=(0.06, 0.09, 0.16))
    page.insert_text((44, 158), "Apex Logistics & Freight Ltd.", fontsize=10.5, fontname="hebo", color=(0.06, 0.09, 0.16))
    page.insert_text((44, 174), "880 Harbor Industrial Pkwy, Seattle, WA 98134", fontsize=9.5, fontname="helv", color=(0.28, 0.33, 0.41))

    page.insert_text((385, 142), "PO Number: PO-77419", fontsize=9.5, fontname="helv", color=(0.06, 0.09, 0.16))
    page.insert_text((385, 158), "Payment Terms: Net 30", fontsize=9.5, fontname="helv", color=(0.06, 0.09, 0.16))
    page.insert_text((385, 174), "Currency: USD", fontsize=9.5, fontname="helv", color=(0.06, 0.09, 0.16))

    # Table Header
    page.draw_rect(pymupdf.Rect(44, 210, 551, 236), color=None, fill=(0.10, 0.14, 0.22))
    page.insert_text((54, 227), "Description", fontsize=10, fontname="hebo", color=(1, 1, 1))
    page.insert_text((322, 227), "Qty", fontsize=10, fontname="hebo", color=(1, 1, 1))
    page.insert_text((385, 227), "Unit Price", fontsize=10, fontname="hebo", color=(1, 1, 1))
    page.insert_text((478, 227), "Amount", fontsize=10, fontname="hebo", color=(1, 1, 1))

    rows = [
        ("Enterprise Cloud Compute Cluster (Monthly)", "3", "$420.00", "$1,260.00"),
        ("Managed PostgreSQL High-Availability Node", "2", "$310.00", "$620.00"),
        ("Dedicated OCR Document Pipeline API Calls", "5", "$85.00", "$425.00"),
        ("24/7 Priority SLA Support Package", "1", "$295.00", "$295.00"),
    ]

    y = 262
    for desc, qty, price, amt in rows:
        page.insert_text((54, y), desc, fontsize=10, fontname="helv", color=(0.06, 0.09, 0.16))
        page.insert_text((328, y), qty, fontsize=10, fontname="helv", color=(0.06, 0.09, 0.16))
        page.insert_text((390, y), price, fontsize=10, fontname="helv", color=(0.06, 0.09, 0.16))
        page.insert_text((478, y), amt, fontsize=10, fontname="helv", color=(0.06, 0.09, 0.16))
        page.draw_line((44, y + 11), (551, y + 11), color=(0.85, 0.88, 0.92), width=0.8)
        y += 32

    # Totals
    sy = 418
    page.insert_text((365, sy), "Subtotal:", fontsize=10.5, fontname="helv", color=(0.06, 0.09, 0.16))
    page.insert_text((474, sy), "$2,600.00", fontsize=10.5, fontname="helv", color=(0.06, 0.09, 0.16))

    page.insert_text((365, sy + 22), "Sales Tax (8.5%):", fontsize=10.5, fontname="helv", color=(0.06, 0.09, 0.16))
    page.insert_text((480, sy + 22), "$221.00", fontsize=10.5, fontname="helv", color=(0.06, 0.09, 0.16))

    page.insert_text((365, sy + 44), "Discount:", fontsize=10.5, fontname="helv", color=(0.06, 0.09, 0.16))
    page.insert_text((486, sy + 44), "$50.00", fontsize=10.5, fontname="helv", color=(0.06, 0.09, 0.16))

    page.draw_rect(pymupdf.Rect(356, sy + 58, 551, sy + 88), color=None, fill=(0.93, 0.96, 1.0))
    page.insert_text((365, sy + 78), "Grand Total:", fontsize=12, fontname="hebo", color=(0.14, 0.39, 0.92))
    page.insert_text((468, sy + 78), "$2,771.00", fontsize=12, fontname="hebo", color=(0.14, 0.39, 0.92))

    page.insert_text((44, 580), "Notes: Please include Invoice Number INV-2026-0842 on your wire/ACH remittance.", fontsize=9.5, fontname="helv", color=(0.35, 0.40, 0.48))
    page.insert_text((44, 598), "Thank you for your business!", fontsize=10, fontname="hebo", color=(0.06, 0.09, 0.16))

    pdf_bytes = doc.tobytes()
    doc.close()
    return "Northstar_Digital_Invoice_0842.pdf", pdf_bytes


def _load_font(size: int, bold: bool = False):
    candidates = []
    if bold:
        candidates = [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    else:
        candidates = [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def generate_sample_scanned_png() -> tuple[str, bytes]:
    """Generate a realistic paper-textured slightly tilted scanned invoice PNG."""
    w, h = 1240, 1620
    img = Image.new("RGB", (w, h), (247, 245, 238))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(40, bold=True)
    f_h1 = _load_font(44, bold=True)
    f_bold = _load_font(24, bold=True)
    f_body = _load_font(22, bold=False)
    f_total = _load_font(28, bold=True)

    # Outer border
    draw.rectangle([52, 52, w - 52, h - 52], outline=(210, 206, 195), width=2)

    # Header
    draw.text((90, 96), "MERIDIAN INDUSTRIAL SUPPLY", fill=(22, 24, 29), font=f_title)
    draw.text((90, 152), "712 Commerce Park Drive, Austin, TX 78701", fill=(64, 68, 76), font=f_body)
    draw.text((90, 184), "Phone: +1 (512) 555-0148  |  ar@meridiansupply.com", fill=(64, 68, 76), font=f_body)
    draw.text((90, 216), "Tax ID: EIN 74-9910283", fill=(64, 68, 76), font=f_body)

    draw.text((930, 96), "INVOICE", fill=(29, 78, 216), font=f_h1)
    draw.text((790, 160), "Invoice #: INV-2026-5519", fill=(22, 24, 29), font=f_bold)
    draw.text((790, 196), "Invoice Date: 12/04/2026", fill=(22, 24, 29), font=f_body)
    draw.text((790, 228), "Due Date: 01/03/2027", fill=(22, 24, 29), font=f_body)
    draw.text((790, 260), "PO Number: PO-30912", fill=(22, 24, 29), font=f_body)

    draw.line([(90, 312), (w - 90, 312)], fill=(165, 165, 175), width=2)

    # Bill To
    draw.text((90, 342), "BILL TO:", fill=(85, 90, 100), font=f_bold)
    draw.text((90, 378), "Horizon Robotics Manufacturing", fill=(22, 24, 29), font=f_bold)
    draw.text((90, 412), "1900 Innovation Blvd, Denver, CO 80202", fill=(64, 68, 76), font=f_body)
    draw.text((790, 378), "Payment Terms: Net 30", fill=(22, 24, 29), font=f_body)

    # Table Header
    draw.rectangle([90, 485, w - 90, 538], fill=(34, 38, 46))
    draw.text((112, 498), "Description", fill=(255, 255, 255), font=f_bold)
    draw.text((685, 498), "Qty", fill=(255, 255, 255), font=f_bold)
    draw.text((800, 498), "Unit Price", fill=(255, 255, 255), font=f_bold)
    draw.text((995, 498), "Amount", fill=(255, 255, 255), font=f_bold)

    items = [
        ("Precision Stepper Motor Assembly M42", "4", "$145.00", "$580.00"),
        ("Industrial Optical Sensor Array Kit", "2", "$320.00", "$640.00"),
        ("CNC Machined Aluminum Mounting Bracket", "10", "$28.50", "$285.00"),
        ("Shielded Power Harness Cable 5m", "6", "$35.00", "$210.00"),
    ]

    y = 570
    for desc, qty, price, amt in items:
        draw.text((112, y), desc, fill=(22, 24, 29), font=f_body)
        draw.text((695, y), qty, fill=(22, 24, 29), font=f_body)
        draw.text((805, y), price, fill=(22, 24, 29), font=f_body)
        draw.text((995, y), amt, fill=(22, 24, 29), font=f_body)
        draw.line([(90, y + 44), (w - 90, y + 44)], fill=(210, 210, 218), width=2)
        y += 66

    # Summary
    ty = 880
    draw.text((755, ty), "Subtotal:", fill=(22, 24, 29), font=f_body)
    draw.text((985, ty), "$1,715.00", fill=(22, 24, 29), font=f_body)

    draw.text((755, ty + 46), "Tax (8.0%):", fill=(22, 24, 29), font=f_body)
    draw.text((998, ty + 46), "$137.20", fill=(22, 24, 29), font=f_body)

    draw.text((755, ty + 92), "Shipping:", fill=(22, 24, 29), font=f_body)
    draw.text((1010, ty + 92), "$45.00", fill=(22, 24, 29), font=f_body)

    draw.line([(745, ty + 132), (w - 90, ty + 132)], fill=(95, 98, 108), width=2)
    draw.rectangle([745, ty + 146, w - 90, ty + 206], fill=(236, 242, 255))
    draw.text((760, ty + 160), "Grand Total:", fill=(29, 78, 216), font=f_total)
    draw.text((972, ty + 160), "$1,897.20", fill=(29, 78, 216), font=f_total)

    draw.text((90, 1410), "Remit payment to Meridian Industrial Supply. Reference INV-2026-5519.", fill=(75, 80, 90), font=f_body)
    draw.text((90, 1448), "Thank you for your prompt payment!", fill=(22, 24, 29), font=f_bold)

    # Slight scanner tilt + subtle paper grain noise
    img = img.rotate(-0.6, resample=Image.Resampling.BICUBIC, fillcolor=(244, 241, 234))
    rng = np.random.default_rng(4219)
    arr = np.asarray(img, dtype=np.int16)
    noise = rng.integers(-7, 8, size=arr.shape, dtype=np.int16)
    noisy = np.clip(arr + noise, 0, 255).astype(np.uint8)
    final_img = Image.fromarray(noisy, mode="RGB")

    buf = io.BytesIO()
    final_img.save(buf, format="PNG")
    return "Meridian_Scanned_Invoice_5519.png", buf.getvalue()
