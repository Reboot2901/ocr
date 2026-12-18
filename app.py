"""
LedgerDesk — Accounts Payable Document Intake & Invoice OCR (Streamlit).
Extracts structured invoice fields, line items, and totals from digital PDFs,
multi-page scanned PDFs, and scanned invoice images.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
import sys
from typing import Any, Dict

if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
    _dll_dir = os.path.dirname(sys.executable)
    if os.path.isdir(_dll_dir):
        os.add_dll_directory(_dll_dir)

import pandas as pd
import streamlit as st

from charts import render_analytics_dashboard
from exporter import build_invoice_dict, export_batch_csv, export_batch_excel, export_single_json
from invoice_parser import parse_invoice_text, parse_money, validate_invoice
from ocr_engine import extract_invoice_document
from preprocessor import draw_ocr_boxes
from sample_generator import generate_sample_digital_pdf, generate_sample_scanned_png

# ---------------------------------------------------------------------------
# Page Config & Editorial Financial Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="LedgerDesk — Invoice OCR",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

      html, body, [class*="css"], .stApp {
        font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        color: #18181B;
      }

      .stApp {
        background-color: #F6F5F1;
      }

      .block-container {
        padding-top: 2.4rem;
        padding-bottom: 2.5rem;
        max-width: 1440px;
      }

      /* Sidebar — crisp white ledger rail */
      section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #E4E2DC;
      }
      section[data-testid="stSidebar"] .block-container {
        padding-top: 1.5rem;
      }

      .brand-lockup {
        padding-bottom: 14px;
        margin-bottom: 14px;
        border-bottom: 1px solid #E4E2DC;
      }
      .brand-title {
        font-size: 18px;
        font-weight: 700;
        letter-spacing: -0.025em;
        color: #18181B;
        margin: 0;
        line-height: 1.2;
      }
      .brand-subtitle {
        font-size: 12px;
        color: #63625C;
        margin-top: 3px;
      }

      .rail-label {
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #78756E;
        margin: 14px 0 6px 0;
      }

      /* Turn top horizontal radio into a clean underlined tab nav bar */
      div[data-testid="stRadio"][aria-label="Workspace View"] > div {
        gap: 20px;
        border-bottom: 1px solid #E4E2DC;
        padding-bottom: 0;
        margin-bottom: 18px;
      }
      div[data-testid="stRadio"][aria-label="Workspace View"] label {
        background: transparent !important;
        padding: 6px 2px 10px 2px !important;
        margin: 0 !important;
        border-bottom: 2px solid transparent;
        border-radius: 0 !important;
        cursor: pointer;
      }
      div[data-testid="stRadio"][aria-label="Workspace View"] label > div:first-child {
        display: none !important;
      }
      div[data-testid="stRadio"][aria-label="Workspace View"] label:has(input:checked) {
        border-bottom: 2px solid #18181B !important;
      }
      div[data-testid="stRadio"][aria-label="Workspace View"] label p {
        font-size: 14px !important;
        font-weight: 500 !important;
        color: #63625C !important;
      }
      div[data-testid="stRadio"][aria-label="Workspace View"] label:has(input:checked) p {
        font-weight: 600 !important;
        color: #18181B !important;
      }

      /* Restrained flat hairline metric cards */
      div[data-testid="stMetric"] {
        background: #FFFFFF;
        border: 1px solid #E4E2DC;
        border-radius: 6px;
        padding: 13px 16px;
        box-shadow: none;
      }
      div[data-testid="stMetricLabel"] p {
        font-size: 11px !important;
        font-weight: 600 !important;
        text-transform: uppercase;
        letter-spacing: 0.055em;
        color: #78756E !important;
      }
      div[data-testid="stMetricValue"] {
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 1.28rem !important;
        font-weight: 600 !important;
        color: #18181B !important;
      }

      /* Crisp flat buttons */
      .stButton > button, .stDownloadButton > button {
        border-radius: 5px !important;
        border: 1px solid #D6D3CB !important;
        background-color: #FFFFFF !important;
        color: #18181B !important;
        font-weight: 500 !important;
        font-size: 13px !important;
        padding: 0.42rem 0.85rem !important;
        box-shadow: none !important;
        transition: border-color 0.12s ease, background-color 0.12s ease;
      }
      .stButton > button:hover, .stDownloadButton > button:hover {
        border-color: #18181B !important;
        background-color: #FAFAF8 !important;
      }
      .stButton > button[kind="primary"] {
        background-color: #1C1917 !important;
        border-color: #1C1917 !important;
        color: #FFFFFF !important;
      }
      .stButton > button[kind="primary"]:hover {
        background-color: #292524 !important;
        border-color: #292524 !important;
      }

      /* Clean form inputs */
      .stTextInput input, .stTextArea textarea, .stSelectbox div[data-baseweb="select"] > div {
        background-color: #FFFFFF !important;
        border: 1px solid #D6D3CB !important;
        border-radius: 5px !important;
        font-size: 13.5px !important;
      }
      .stTextInput input:focus, .stTextArea textarea:focus {
        border-color: #18181B !important;
        box-shadow: none !important;
      }
      .stTextInput label p, .stTextArea label p, .stSelectbox label p {
        font-size: 12px !important;
        font-weight: 500 !important;
        color: #57534E !important;
      }

      /* Tabs */
      .stTabs [data-baseweb="tab-list"] {
        gap: 16px;
        border-bottom: 1px solid #E4E2DC;
      }
      .stTabs [data-baseweb="tab"] {
        padding: 8px 2px;
        font-size: 13.5px;
        font-weight: 500;
        color: #63625C;
      }
      .stTabs [aria-selected="true"] {
        color: #18181B !important;
        font-weight: 600 !important;
      }

      /* Document header & typographic status pills */
      .doc-header {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
        margin-bottom: 6px;
      }
      .doc-title {
        font-size: 19px;
        font-weight: 600;
        letter-spacing: -0.02em;
        color: #18181B;
        margin: 0;
      }
      .meta-tag {
        display: inline-block;
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11px;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        padding: 2px 8px;
        border-radius: 3px;
        background: #ECEAE3;
        color: #44403C;
        border: 1px solid #D6D3CB;
      }
      .meta-tag.ok {
        background: #ECFDF5;
        color: #065F46;
        border-color: #A7F3D0;
      }
      .meta-tag.warn {
        background: #FFFBEB;
        color: #92400E;
        border-color: #FDE68A;
      }

      .section-kicker {
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #78756E;
        padding-bottom: 6px;
        margin: 10px 0 10px 0;
        border-bottom: 1px solid #E4E2DC;
      }

      .legend-row {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11px;
        color: #63625C;
        margin-top: 6px;
      }

      .intake-panel {
        background: #FFFFFF;
        border: 1px solid #E4E2DC;
        border-radius: 6px;
        padding: 28px 30px;
        margin-top: 8px;
      }
      .intake-panel h2 {
        font-size: 20px;
        font-weight: 600;
        letter-spacing: -0.02em;
        margin: 0 0 8px 0;
        color: #18181B;
      }
      .intake-panel p {
        font-size: 14px;
        color: #57534E;
        line-height: 1.55;
        margin: 0 0 18px 0;
        max-width: 680px;
      }
      .spec-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 16px;
        padding-top: 16px;
        border-top: 1px solid #E4E2DC;
      }
      .spec-label {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #78756E;
        margin-bottom: 4px;
      }
      .spec-val {
        font-size: 13px;
        color: #292524;
        line-height: 1.45;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Session State Helpers
# ---------------------------------------------------------------------------
if "docs" not in st.session_state:
    st.session_state.docs: Dict[str, Dict[str, Any]] = {}
if "doc_order" not in st.session_state:
    st.session_state.doc_order: list[str] = []
if "active_doc_id" not in st.session_state:
    st.session_state.active_doc_id: str | None = None
if "ingested_hashes" not in st.session_state:
    st.session_state.ingested_hashes: set[str] = set()
if "form_revision" not in st.session_state:
    st.session_state.form_revision: int = 0
if "main_view" not in st.session_state:
    st.session_state.main_view = "Documents"


def _process_and_store(
    filename: str,
    file_bytes: bytes,
    *,
    ocr_engine: str,
    preprocess_mode: str,
    force_ocr: bool,
    rotation_deg: int,
    tesseract_lang: str,
    existing_doc_id: str | None = None,
) -> str:
    doc_id = (
        existing_doc_id
        or hashlib.sha1(f"{filename}:{len(file_bytes)}:{datetime.now().timestamp()}".encode()).hexdigest()[:12]
    )

    progress_bar = st.progress(0.0, text=f"Processing {filename}...")

    def on_progress(pct: float, msg: str):
        progress_bar.progress(pct, text=f"{filename} — {msg}")

    try:
        result = extract_invoice_document(
            file_bytes,
            filename,
            ocr_engine=ocr_engine,
            preprocess_mode=preprocess_mode,
            force_ocr=force_ocr,
            rotation_deg=rotation_deg,
            tesseract_lang=tesseract_lang,
            progress_callback=on_progress,
        )
        parsed = parse_invoice_text(result.full_text)

        st.session_state.docs[doc_id] = {
            "id": doc_id,
            "name": filename,
            "file_bytes": file_bytes,
            "pages": result.pages,
            "full_text": result.full_text,
            "avg_confidence": result.avg_confidence,
            "extraction_method": result.extraction_method,
            "duration_ms": result.duration_ms,
            "fields": parsed["fields"],
            "line_items": parsed["line_items"],
            "validation": parsed["validation"],
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "rotation_deg": rotation_deg,
        }

        if doc_id not in st.session_state.doc_order:
            st.session_state.doc_order.insert(0, doc_id)

        st.session_state.active_doc_id = doc_id
        st.session_state.form_revision += 1
    finally:
        progress_bar.empty()

    return doc_id


def _load_batch_test_invoices(
    *,
    ocr_engine: str,
    preprocess_mode: str,
    force_ocr: bool,
    rotation_deg: int,
    tesseract_lang: str,
    switch_to_analytics: bool = True,
) -> None:
    demo_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_invoices")
    if not os.path.isdir(demo_dir):
        return
    demo_files = sorted(
        f for f in os.listdir(demo_dir) if f.lower().endswith((".pdf", ".png", ".jpg", ".jpeg"))
    )
    for df_name in demo_files:
        dpath = os.path.join(demo_dir, df_name)
        with open(dpath, "rb") as fh:
            b = fh.read()
        _process_and_store(
            df_name,
            b,
            ocr_engine=ocr_engine,
            preprocess_mode=preprocess_mode,
            force_ocr=force_ocr,
            rotation_deg=rotation_deg,
            tesseract_lang=tesseract_lang,
        )
    if switch_to_analytics:
        st.session_state.main_view = "Analytics"


# ---------------------------------------------------------------------------
# Sidebar: Document Intake, Engine Controls, Queue & Exports
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        """
        <div class="brand-lockup">
          <div class="brand-title">LedgerDesk</div>
          <div class="brand-subtitle">Accounts Payable &middot; Invoice OCR</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="rail-label">Upload Documents</div>', unsafe_allow_html=True)
    uploaded_files = st.file_uploader(
        "Upload invoices",
        type=["pdf", "png", "jpg", "jpeg", "webp", "tiff", "tif", "bmp"],
        accept_multiple_files=True,
        label_visibility="collapsed",
        help="PDF (digital or scanned) and raster images (PNG, JPG, WEBP, TIFF, BMP).",
    )

    st.markdown('<div class="rail-label">Test Fixtures</div>', unsafe_allow_html=True)
    sc1, sc2 = st.columns(2)
    load_pdf_sample = sc1.button("Digital PDF", width="stretch")
    load_scan_sample = sc2.button("Scanned PNG", width="stretch")
    load_batch_demo = st.button("Load 4-invoice batch", width="stretch")

    test_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_invoices")
    if os.path.isdir(test_dir):
        test_files = sorted(
            f for f in os.listdir(test_dir) if f.lower().endswith((".pdf", ".png", ".jpg", ".jpeg"))
        )
        if test_files:
            with st.expander("Download sample files"):
                for tf in test_files:
                    tpath = os.path.join(test_dir, tf)
                    mime = "application/pdf" if tf.lower().endswith(".pdf") else "image/png"
                    with open(tpath, "rb") as fh:
                        st.download_button(
                            label=tf,
                            data=fh.read(),
                            file_name=tf,
                            mime=mime,
                            width="stretch",
                            key=f"dl_sample_{tf}",
                        )

    st.markdown('<div class="rail-label">Extraction Engine</div>', unsafe_allow_html=True)
    with st.expander("OCR & scan settings", expanded=False):
        engine_choice = st.selectbox(
            "OCR backend",
            options=["rapidocr", "tesseract"],
            format_func=lambda v: "RapidOCR (ONNX)" if v == "rapidocr" else "Tesseract OCR",
        )
        preprocess_mode = st.selectbox(
            "Scan filter",
            options=["auto", "binarize", "grayscale", "none"],
            format_func=lambda v: {
                "auto": "Auto contrast",
                "binarize": "High-contrast B&W",
                "grayscale": "Grayscale + sharpen",
                "none": "Unfiltered",
            }[v],
        )
        force_ocr = st.checkbox(
            "Force OCR on PDFs",
            value=False,
            help="Ignore embedded PDF text layers and run optical OCR on every page.",
        )
        rotation_deg = st.selectbox("Rotation", options=[0, 90, 180, 270], format_func=lambda d: f"{d}°")

        tesseract_lang = "eng"
        if engine_choice == "tesseract":
            tesseract_lang = st.text_input("Language code", value="eng", help="e.g. eng, deu, fra, spa, hin")

    # Handle newly uploaded files
    if uploaded_files:
        for uf in uploaded_files:
            raw_bytes = uf.getvalue()
            upload_key = hashlib.sha1(raw_bytes + uf.name.encode("utf-8")).hexdigest()
            if upload_key not in st.session_state.ingested_hashes:
                try:
                    _process_and_store(
                        uf.name,
                        raw_bytes,
                        ocr_engine=engine_choice,
                        preprocess_mode=preprocess_mode,
                        force_ocr=force_ocr,
                        rotation_deg=rotation_deg,
                        tesseract_lang=tesseract_lang,
                    )
                    st.session_state.ingested_hashes.add(upload_key)
                except Exception as exc:
                    st.error(f"Could not process {uf.name}: {exc}")

    # Sidebar sample triggers
    if load_pdf_sample:
        try:
            s_name, s_bytes = generate_sample_digital_pdf()
            _process_and_store(
                s_name,
                s_bytes,
                ocr_engine=engine_choice,
                preprocess_mode=preprocess_mode,
                force_ocr=force_ocr,
                rotation_deg=rotation_deg,
                tesseract_lang=tesseract_lang,
            )
            st.session_state.main_view = "Documents"
            st.rerun()
        except Exception as exc:
            st.error(f"Sample PDF error: {exc}")

    if load_scan_sample:
        try:
            s_name, s_bytes = generate_sample_scanned_png()
            _process_and_store(
                s_name,
                s_bytes,
                ocr_engine=engine_choice,
                preprocess_mode=preprocess_mode,
                force_ocr=force_ocr,
                rotation_deg=rotation_deg,
                tesseract_lang=tesseract_lang,
            )
            st.session_state.main_view = "Documents"
            st.rerun()
        except Exception as exc:
            st.error(f"Sample scan error: {exc}")

    if load_batch_demo:
        try:
            _load_batch_test_invoices(
                ocr_engine=engine_choice,
                preprocess_mode=preprocess_mode,
                force_ocr=force_ocr,
                rotation_deg=rotation_deg,
                tesseract_lang=tesseract_lang,
                switch_to_analytics=True,
            )
            st.rerun()
        except Exception as exc:
            st.error(f"Batch load error: {exc}")

    # Document Queue
    st.markdown(f'<div class="rail-label">Queue ({len(st.session_state.doc_order)})</div>', unsafe_allow_html=True)
    if st.session_state.doc_order:
        selected_id = st.radio(
            "Select Document",
            options=st.session_state.doc_order,
            index=st.session_state.doc_order.index(st.session_state.active_doc_id)
            if st.session_state.active_doc_id in st.session_state.doc_order
            else 0,
            format_func=lambda did: (
                f"{st.session_state.docs[did]['name']}  ·  "
                f"{st.session_state.docs[did]['fields'].get('currency', '')} "
                f"{st.session_state.docs[did]['fields'].get('total_amount') or '--'}"
            ),
            label_visibility="collapsed",
        )
        st.session_state.active_doc_id = selected_id

        all_docs = [st.session_state.docs[did] for did in st.session_state.doc_order]
        st.markdown('<div class="rail-label">Batch Export</div>', unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        b1.download_button(
            "Export CSV",
            data=export_batch_csv(all_docs),
            file_name="invoices_batch.csv",
            mime="text/csv",
            width="stretch",
        )
        b2.download_button(
            "Export XLSX",
            data=export_batch_excel(all_docs),
            file_name="invoices_batch.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

        if st.button("Clear queue", width="stretch"):
            st.session_state.docs = {}
            st.session_state.doc_order = []
            st.session_state.active_doc_id = None
            st.session_state.ingested_hashes = set()
            st.session_state.main_view = "Documents"
            st.rerun()
    else:
        st.caption("No files in queue.")

# ---------------------------------------------------------------------------
# Main Workspace
# ---------------------------------------------------------------------------
active_doc = (
    st.session_state.docs.get(st.session_state.active_doc_id)
    if st.session_state.active_doc_id
    else None
)

if not active_doc:
    st.markdown(
        """
        <div class="intake-panel">
          <h2>Invoice Intake &amp; Extraction</h2>
          <p>
            Drop PDFs or scanned invoice images into the left rail to parse vendor details,
            tax IDs, line items, and totals. Digital PDFs read directly from the embedded text layer;
            scanned PDFs and photos are deskewed, contrast-normalized, and processed locally via RapidOCR.
          </p>
          <div class="spec-grid">
            <div>
              <div class="spec-label">Accepted Formats</div>
              <div class="spec-val">Digital &amp; multi-page scanned PDF, PNG, JPG, WEBP, TIFF, BMP (up to 50 MB).</div>
            </div>
            <div>
              <div class="spec-label">Reconciliation</div>
              <div class="spec-val">Cross-checks Subtotal, Tax/GST/VAT, Shipping, Discount, and Line Item sums automatically.</div>
            </div>
            <div>
              <div class="spec-label">Outputs</div>
              <div class="spec-val">Inline editable ledger fields, structured JSON, summary CSV, and multi-sheet Excel (.xlsx).</div>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.write("")
    q1, q2, q3, _ = st.columns([1.1, 1.1, 1.3, 2.5])
    if q1.button("Open sample PDF", type="primary", width="stretch"):
        s_name, s_bytes = generate_sample_digital_pdf()
        _process_and_store(
            s_name,
            s_bytes,
            ocr_engine=engine_choice,
            preprocess_mode=preprocess_mode,
            force_ocr=force_ocr,
            rotation_deg=rotation_deg,
            tesseract_lang=tesseract_lang,
        )
        st.rerun()
    if q2.button("Open scanned PNG", width="stretch"):
        s_name, s_bytes = generate_sample_scanned_png()
        _process_and_store(
            s_name,
            s_bytes,
            ocr_engine=engine_choice,
            preprocess_mode=preprocess_mode,
            force_ocr=force_ocr,
            rotation_deg=rotation_deg,
            tesseract_lang=tesseract_lang,
        )
        st.rerun()
    if q3.button("Load 4-invoice batch", width="stretch"):
        _load_batch_test_invoices(
            ocr_engine=engine_choice,
            preprocess_mode=preprocess_mode,
            force_ocr=force_ocr,
            rotation_deg=rotation_deg,
            tesseract_lang=tesseract_lang,
            switch_to_analytics=True,
        )
        st.rerun()
    st.stop()

# Clean Segmented Top Navigation Bar (Documents | Analytics)
view_options = ["Documents", "Analytics"]
if st.session_state.main_view not in view_options:
    st.session_state.main_view = "Documents"

selected_view = st.segmented_control(
    "Workspace View",
    options=view_options,
    selection_mode="single",
    label_visibility="collapsed",
    key="main_view",
) or "Documents"

if selected_view == "Analytics":
    all_loaded_docs = [st.session_state.docs[did] for did in st.session_state.doc_order]
    render_analytics_dashboard(all_loaded_docs)
    st.stop()

# Active Document Header Bar
fields = active_doc["fields"]
validation = active_doc["validation"]
status_cls = "ok" if validation["status"] == "valid" else "warn"
status_txt = "RECONCILED" if validation["status"] == "valid" else "CHECK TOTALS"

head_left, head_right = st.columns([3.2, 1.0])
with head_left:
    st.markdown(
        f"""
        <div class="doc-header">
          <h2 class="doc-title">{active_doc['name']}</h2>
          <span class="meta-tag">{active_doc['extraction_method']}</span>
          <span class="meta-tag {status_cls}">{status_txt}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
with head_right:
    if st.button("Re-extract", width="stretch"):
        try:
            _process_and_store(
                active_doc["name"],
                active_doc["file_bytes"],
                ocr_engine=engine_choice,
                preprocess_mode=preprocess_mode,
                force_ocr=force_ocr,
                rotation_deg=rotation_deg,
                tesseract_lang=tesseract_lang,
                existing_doc_id=active_doc["id"],
            )
            st.rerun()
        except Exception as exc:
            st.error(f"Re-extraction failed: {exc}")

# Ledger KPI Strip
m1, m2, m3, m4 = st.columns(4)
m1.metric("Confidence", f"{active_doc['avg_confidence']}%")
total_str = (
    f"{fields.get('currency', '')} {fields.get('total_amount')}".strip()
    if fields.get("total_amount")
    else "Not detected"
)
m2.metric("Grand Total", total_str)
m3.metric("Reconciliation", "Balanced" if validation["status"] == "valid" else "Needs review")
m4.metric("Elapsed", f"{active_doc['duration_ms'] / 1000:.2f}s · {len(active_doc['pages'])}p")

st.write("")

# Split-Screen Ledger Workbench
col_viewer, col_data = st.columns([1.05, 0.95], gap="large")

with col_viewer:
    pages = active_doc["pages"]
    v1, v2, v3 = st.columns([1.15, 1.15, 1.2])
    show_boxes = v1.checkbox("OCR overlays", value=True, key=f"boxes_{active_doc['id']}")
    show_filtered = v2.checkbox("Filtered scan", value=False, key=f"pre_{active_doc['id']}")

    page_idx = 0
    if len(pages) > 1:
        page_num = v3.selectbox(
            "Page",
            options=list(range(1, len(pages) + 1)),
            format_func=lambda n: f"Page {n} of {len(pages)}",
            label_visibility="collapsed",
            key=f"pg_{active_doc['id']}",
        )
        page_idx = page_num - 1

    current_page = pages[page_idx]
    display_img = current_page.preprocessed_image if show_filtered else current_page.original_image
    if show_boxes and current_page.words:
        display_img = draw_ocr_boxes(display_img, current_page.words)

    st.image(
        display_img,
        width="stretch",
        caption=f"Page {current_page.page_number}/{len(pages)} · {current_page.width}×{current_page.height}px · {len(current_page.words)} regions",
    )
    st.markdown(
        "<div class='legend-row'>"
        "Confidence bands: "
        "<span style='color:#065F46;font-weight:600'>High &ge;85%</span> &middot; "
        "<span style='color:#B45309;font-weight:600'>Medium 60-84%</span> &middot; "
        "<span style='color:#B91C1C;font-weight:600'>Low &lt;60%</span>"
        "</div>",
        unsafe_allow_html=True,
    )

with col_data:
    tab_fields, tab_items, tab_raw = st.tabs(
        [
            "Fields",
            f"Line Items ({len(active_doc['line_items'])})",
            "Raw Text & Export",
        ]
    )

    rev = st.session_state.form_revision
    doc_key = f"{active_doc['id']}_{rev}"

    # Tab 1: Editable Structured Fields
    with tab_fields:
        st.markdown('<div class="section-kicker">Vendor &amp; Document</div>', unsafe_allow_html=True)
        fields["vendor_name"] = st.text_input("Vendor / Supplier", value=fields.get("vendor_name", ""), key=f"vn_{doc_key}")

        r1c1, r1c2 = st.columns(2)
        fields["invoice_number"] = r1c1.text_input("Invoice Number", value=fields.get("invoice_number", ""), key=f"inv_{doc_key}")
        fields["po_number"] = r1c2.text_input("PO Number", value=fields.get("po_number", ""), key=f"po_{doc_key}")

        r2c1, r2c2 = st.columns(2)
        fields["invoice_date"] = r2c1.text_input("Invoice Date", value=fields.get("invoice_date", ""), key=f"idt_{doc_key}")
        fields["due_date"] = r2c2.text_input("Due Date", value=fields.get("due_date", ""), key=f"ddt_{doc_key}")

        fields["customer_name"] = st.text_input("Bill To", value=fields.get("customer_name", ""), key=f"cust_{doc_key}")

        r3c1, r3c2 = st.columns(2)
        fields["tax_id"] = r3c1.text_input("Tax ID (GSTIN / VAT / EIN)", value=fields.get("tax_id", ""), key=f"tid_{doc_key}")
        fields["payment_terms"] = r3c2.text_input("Payment Terms", value=fields.get("payment_terms", ""), key=f"pt_{doc_key}")

        fields["vendor_address"] = st.text_area("Vendor Address", value=fields.get("vendor_address", ""), height=64, key=f"vaddr_{doc_key}")

        st.markdown('<div class="section-kicker">Amounts</div>', unsafe_allow_html=True)
        f1, f2, f3 = st.columns(3)
        fields["currency"] = f1.text_input("Currency", value=fields.get("currency", "USD"), key=f"cur_{doc_key}")
        fields["subtotal"] = f2.text_input("Subtotal", value=fields.get("subtotal", ""), key=f"sub_{doc_key}")
        fields["tax_rate"] = f3.text_input("Tax Rate (%)", value=fields.get("tax_rate", ""), key=f"tr_{doc_key}")

        f4, f5, f6 = st.columns(3)
        fields["tax_amount"] = f4.text_input("Tax / GST / VAT", value=fields.get("tax_amount", ""), key=f"ta_{doc_key}")
        fields["discount"] = f5.text_input("Discount", value=fields.get("discount", ""), key=f"disc_{doc_key}")
        fields["shipping"] = f6.text_input("Shipping", value=fields.get("shipping", ""), key=f"ship_{doc_key}")

        fields["total_amount"] = st.text_input("Grand Total", value=fields.get("total_amount", ""), key=f"tot_{doc_key}")

        active_doc["validation"] = validate_invoice(fields, active_doc["line_items"])
        val_notes = "\n".join(f"- {n}" for n in active_doc["validation"]["notes"])
        if active_doc["validation"]["status"] == "valid":
            st.success(f"**Reconciliation passed**\n\n{val_notes}")
        else:
            st.warning(f"**Manual check required**\n\n{val_notes}")

    # Tab 2: Editable Line Items Table
    with tab_items:
        st.caption("Edit cells directly or append/remove rows.")
        items_df = pd.DataFrame(
            active_doc["line_items"]
            if active_doc["line_items"]
            else [{"description": "", "quantity": 1.0, "unit_price": 0.0, "amount": 0.0}]
        )

        edited_df = st.data_editor(
            items_df,
            num_rows="dynamic",
            width="stretch",
            column_config={
                "description": st.column_config.TextColumn("Description", width="large"),
                "quantity": st.column_config.NumberColumn("Qty", min_value=0.0, step=1.0, format="%.2f"),
                "unit_price": st.column_config.NumberColumn("Unit Price", format="%.2f"),
                "amount": st.column_config.NumberColumn("Amount", format="%.2f"),
            },
            key=f"items_editor_{doc_key}",
        )

        cleaned_items = []
        for _, row in edited_df.iterrows():
            desc = str(row.get("description", "") or "").strip()
            qty = parse_money(row.get("quantity")) or 0.0
            unit_p = parse_money(row.get("unit_price")) or 0.0
            amt = parse_money(row.get("amount")) or 0.0
            if desc or amt > 0:
                cleaned_items.append(
                    {
                        "description": desc,
                        "quantity": qty,
                        "unit_price": unit_p,
                        "amount": amt,
                    }
                )
        active_doc["line_items"] = cleaned_items
        active_doc["validation"] = validate_invoice(fields, cleaned_items)

        items_sum = sum(it["amount"] for it in cleaned_items)
        st.metric("Line Items Total", f"{fields.get('currency', '')} {items_sum:,.2f}".strip())

    # Tab 3: Raw OCR Text & Export
    with tab_raw:
        edited_raw = st.text_area(
            "Raw OCR Output",
            value=active_doc["full_text"],
            height=260,
            key=f"raw_{doc_key}",
        )

        if st.button("Re-parse fields from text", type="primary"):
            active_doc["full_text"] = edited_raw
            reparsed = parse_invoice_text(edited_raw)
            active_doc["fields"] = reparsed["fields"]
            active_doc["line_items"] = reparsed["line_items"]
            active_doc["validation"] = reparsed["validation"]
            st.session_state.form_revision += 1
            st.rerun()

        st.markdown('<div class="section-kicker">Export Record</div>', unsafe_allow_html=True)
        base_name = os.path.splitext(active_doc["name"])[0]
        e1, e2, e3 = st.columns(3)
        e1.download_button(
            "JSON",
            data=export_single_json(active_doc),
            file_name=f"{base_name}_extracted.json",
            mime="application/json",
            width="stretch",
        )
        e2.download_button(
            "CSV",
            data=export_batch_csv([active_doc]),
            file_name=f"{base_name}_extracted.csv",
            mime="text/csv",
            width="stretch",
        )
        e3.download_button(
            "Excel (.xlsx)",
            data=export_batch_excel([active_doc]),
            file_name=f"{base_name}_extracted.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

        with st.expander("JSON payload"):
            st.code(json.dumps(build_invoice_dict(active_doc), indent=2), language="json")
