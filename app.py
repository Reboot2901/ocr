"""
InvoiceLens OCR — Streamlit Application
Upload digital PDFs, multi-page scanned PDFs, or scanned invoice images to extract
structured invoice metadata, totals, and line items with visual OCR verification.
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
# Page Config & Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="InvoiceLens OCR — Invoice Extraction Studio",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .block-container { padding-top: 2.8rem; padding-bottom: 2rem; }
      div[data-testid="stMetric"] {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 12px 14px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
      }
      div[data-testid="stMetricValue"] {
        font-size: 1.35rem !important;
      }
      .badge-pill {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
        background: #eff6ff;
        color: #1d4ed8;
        border: 1px solid #bfdbfe;
      }
      .legend-row {
        font-size: 12px;
        color: #64748b;
        margin-top: 4px;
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
    doc_id = existing_doc_id or hashlib.sha1(f"{filename}:{len(file_bytes)}:{datetime.now().timestamp()}".encode()).hexdigest()[:12]

    progress_bar = st.progress(0.0, text=f"Extracting {filename}...")

    def on_progress(pct: float, msg: str):
        progress_bar.progress(pct, text=f"{filename}: {msg}")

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


# ---------------------------------------------------------------------------
# Sidebar: Upload, OCR Controls, Queue & Batch Export
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 📄 InvoiceLens OCR")
    st.caption("PDF (Digital & Scanned) + Scanned Image Invoice Extraction")

    uploaded_files = st.file_uploader(
        "Upload Invoice(s)",
        type=["pdf", "png", "jpg", "jpeg", "webp", "tiff", "tif", "bmp"],
        accept_multiple_files=True,
        help="Upload one or more digital PDFs, scanned PDFs, or photographed/scanned invoice images.",
    )

    st.markdown("**Try Instant Samples**")
    sc1, sc2 = st.columns(2)
    load_pdf_sample = sc1.button("Sample PDF", width="stretch")
    load_scan_sample = sc2.button("Scanned PNG", width="stretch")
    load_batch_demo = st.button("📊 Load All Test Invoices (Charts Demo)", width="stretch")

    test_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_invoices")
    if os.path.isdir(test_dir):
        test_files = sorted(
            f for f in os.listdir(test_dir) if f.lower().endswith((".pdf", ".png", ".jpg", ".jpeg"))
        )
        if test_files:
            with st.expander("Download Fake Test Files"):
                for tf in test_files:
                    tpath = os.path.join(test_dir, tf)
                    mime = "application/pdf" if tf.lower().endswith(".pdf") else "image/png"
                    with open(tpath, "rb") as fh:
                        st.download_button(
                            label=f"⬇ {tf}",
                            data=fh.read(),
                            file_name=tf,
                            mime=mime,
                            width="stretch",
                            key=f"dl_sample_{tf}",
                        )

    st.divider()
    st.markdown("### OCR Settings")

    engine_choice = st.selectbox(
        "OCR Engine",
        options=["rapidocr", "tesseract"],
        format_func=lambda v: "RapidOCR (Built-in, High Accuracy)" if v == "rapidocr" else "Tesseract OCR (Optional)",
    )

    preprocess_mode = st.selectbox(
        "Scan Enhancement Filter",
        options=["auto", "binarize", "grayscale", "none"],
        format_func=lambda v: {
            "auto": "Auto Enhance (Recommended)",
            "binarize": "High-Contrast B&W (Otsu)",
            "grayscale": "Grayscale + Sharpen",
            "none": "Original (No Filter)",
        }[v],
    )

    force_ocr = st.checkbox(
        "Force OCR on PDF",
        value=False,
        help="Run optical OCR even if a PDF contains an embedded selectable text layer.",
    )

    rotation_deg = st.selectbox("Page Rotation", options=[0, 90, 180, 270], format_func=lambda d: f"{d}°")

    tesseract_lang = "eng"
    if engine_choice == "tesseract":
        tesseract_lang = st.text_input("Tesseract Language Code", value="eng", help="e.g. eng, deu, fra, spa, hin")

    st.divider()

    # Ingest new uploaded files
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
                    st.error(f"Failed to process {uf.name}: {exc}")

    # Sample triggers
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
            st.rerun()
        except Exception as exc:
            st.error(f"Sample Scan error: {exc}")

    if load_batch_demo:
        demo_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_invoices")
        if os.path.isdir(demo_dir):
            demo_files = sorted(
                f for f in os.listdir(demo_dir) if f.lower().endswith((".pdf", ".png", ".jpg", ".jpeg"))
            )
            for df_name in demo_files:
                dpath = os.path.join(demo_dir, df_name)
                try:
                    with open(dpath, "rb") as fh:
                        b = fh.read()
                    _process_and_store(
                        df_name,
                        b,
                        ocr_engine=engine_choice,
                        preprocess_mode=preprocess_mode,
                        force_ocr=force_ocr,
                        rotation_deg=rotation_deg,
                        tesseract_lang=tesseract_lang,
                    )
                except Exception as exc:
                    st.error(f"Demo file {df_name} error: {exc}")
            st.session_state.main_view = "📊 Analytics & Charts"
            st.rerun()

    # Document Queue
    st.markdown(f"### Processed Invoices ({len(st.session_state.doc_order)})")
    if st.session_state.doc_order:
        selected_id = st.radio(
            "Select Document",
            options=st.session_state.doc_order,
            index=st.session_state.doc_order.index(st.session_state.active_doc_id)
            if st.session_state.active_doc_id in st.session_state.doc_order
            else 0,
            format_func=lambda did: (
                f"{st.session_state.docs[did]['name']}  "
                f"({st.session_state.docs[did]['fields'].get('currency', '')} "
                f"{st.session_state.docs[did]['fields'].get('total_amount') or '--'})"
            ),
            label_visibility="collapsed",
        )
        st.session_state.active_doc_id = selected_id

        all_docs = [st.session_state.docs[did] for did in st.session_state.doc_order]
        st.markdown("**Batch Export**")
        b1, b2 = st.columns(2)
        b1.download_button(
            "All CSV",
            data=export_batch_csv(all_docs),
            file_name="invoices_batch.csv",
            mime="text/csv",
            width="stretch",
        )
        b2.download_button(
            "All Excel",
            data=export_batch_excel(all_docs),
            file_name="invoices_batch.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

        if st.button("Clear All Documents", width="stretch"):
            st.session_state.docs = {}
            st.session_state.doc_order = []
            st.session_state.active_doc_id = None
            st.session_state.ingested_hashes = set()
            st.rerun()
    else:
        st.info("No invoices yet. Upload a PDF/image or click a sample button above.")

# ---------------------------------------------------------------------------
# Main Workspace
# ---------------------------------------------------------------------------
active_doc = (
    st.session_state.docs.get(st.session_state.active_doc_id)
    if st.session_state.active_doc_id
    else None
)

if not active_doc:
    st.title("InvoiceLens OCR Studio")
    st.markdown(
        "Extract structured fields, line items, and financial totals from **digital PDFs**, "
        "**multi-page scanned PDFs**, and **photographed/scanned invoice images** — running 100% locally in Python & Streamlit."
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        st.subheader("1. Hybrid PDF + Scan OCR")
        st.write(
            "Automatically extracts native selectable text from digital PDFs via **PyMuPDF**, "
            "and switches to high-DPI rendering + **RapidOCR** for scanned PDFs and images."
        )
    with c2:
        st.subheader("2. Smart Invoice Parsing")
        st.write(
            "Detects vendor info, invoice #, PO #, dates, Bill To, Tax ID (GSTIN/VAT/EIN), "
            "currency, subtotal, tax (including CGST+SGST), discount, shipping, total, and line items."
        )
    with c3:
        st.subheader("3. Verify & Export")
        st.write(
            "Inspect color-coded OCR bounding boxes side-by-side, verify totals math automatically, "
            "edit fields or line items inline, and export to **JSON**, **CSV**, or **Excel (.xlsx)**."
        )

    st.info("👈 Upload one or more invoice PDFs/images in the left sidebar — or click **Sample PDF**, **Scanned PNG**, or **Load All Test Invoices (Charts Demo)** to test immediately.")
    st.stop()

# Top-Level View Switcher: Extraction Studio vs. Live Analytics & Charts
view_options = ["📄 Invoice Extraction Studio", "📊 Analytics & Charts"]
if "main_view" not in st.session_state:
    st.session_state.main_view = view_options[0]

selected_view = st.radio(
    "Workspace View",
    options=view_options,
    horizontal=True,
    label_visibility="collapsed",
    key="main_view",
)

if selected_view == "📊 Analytics & Charts":
    all_loaded_docs = [st.session_state.docs[did] for did in st.session_state.doc_order]
    st.markdown("### 📊 Invoice Analytics & Charts")
    render_analytics_dashboard(all_loaded_docs)
    st.stop()

# Header Bar for Active Document
head_left, head_right = st.columns([3, 1])
with head_left:
    st.markdown(
        f"### {active_doc['name']}  "
        f"<span class='badge-pill'>{active_doc['extraction_method']}</span>",
        unsafe_allow_html=True,
    )
with head_right:
    if st.button("🔄 Re-extract with Current Settings", width="stretch"):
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

# KPI Metrics Strip
fields = active_doc["fields"]
validation = active_doc["validation"]
m1, m2, m3, m4 = st.columns(4)
m1.metric("OCR Confidence", f"{active_doc['avg_confidence']}%")
total_str = f"{fields.get('currency', '')} {fields.get('total_amount')}".strip() if fields.get("total_amount") else "Not Found"
m2.metric("Detected Grand Total", total_str)
math_label = "Verified ✓" if validation["status"] == "valid" else "Check Totals ⚠"
m3.metric("Math Check", math_label)
m4.metric("Processing Time", f"{active_doc['duration_ms'] / 1000:.2f}s ({len(active_doc['pages'])} pg)")

st.write("")

# Split-Screen Studio: Document Viewer (Left) | Structured Data (Right)
col_viewer, col_data = st.columns([1.05, 0.95], gap="large")

with col_viewer:
    pages = active_doc["pages"]
    v1, v2, v3 = st.columns([1.2, 1.2, 1.1])
    show_boxes = v1.checkbox("Show OCR Boxes", value=True, key=f"boxes_{active_doc['id']}")
    show_filtered = v2.checkbox("Filter View", value=False, key=f"pre_{active_doc['id']}")

    page_idx = 0
    if len(pages) > 1:
        page_num = v3.selectbox(
            "Page",
            options=list(range(1, len(pages) + 1)),
            format_func=lambda n: f"Page {n} / {len(pages)}",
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
        caption=f"Page {current_page.page_number}/{len(pages)} · {current_page.width}×{current_page.height}px · {len(current_page.words)} OCR regions ({current_page.method})",
    )
    st.markdown(
        "<div class='legend-row'>Bounding box confidence: "
        "<b style='color:#059669'>■ High (&ge;85%)</b> &nbsp; "
        "<b style='color:#d97706'>■ Medium (60–84%)</b> &nbsp; "
        "<b style='color:#dc2626'>■ Low (&lt;60%)</b></div>",
        unsafe_allow_html=True,
    )

with col_data:
    tab_fields, tab_items, tab_raw = st.tabs(
        [
            "Extracted Fields",
            f"Line Items ({len(active_doc['line_items'])})",
            "Raw OCR & Export",
        ]
    )

    rev = st.session_state.form_revision
    doc_key = f"{active_doc['id']}_{rev}"

    # --- Tab 1: Editable Structured Fields ---
    with tab_fields:
        st.markdown("##### Vendor & Invoice Metadata")
        fields["vendor_name"] = st.text_input("Vendor / Supplier Name", value=fields.get("vendor_name", ""), key=f"vn_{doc_key}")

        r1c1, r1c2 = st.columns(2)
        fields["invoice_number"] = r1c1.text_input("Invoice Number", value=fields.get("invoice_number", ""), key=f"inv_{doc_key}")
        fields["po_number"] = r1c2.text_input("PO Number", value=fields.get("po_number", ""), key=f"po_{doc_key}")

        r2c1, r2c2 = st.columns(2)
        fields["invoice_date"] = r2c1.text_input("Invoice Date", value=fields.get("invoice_date", ""), key=f"idt_{doc_key}")
        fields["due_date"] = r2c2.text_input("Due Date", value=fields.get("due_date", ""), key=f"ddt_{doc_key}")

        fields["customer_name"] = st.text_input("Bill To / Customer", value=fields.get("customer_name", ""), key=f"cust_{doc_key}")

        r3c1, r3c2 = st.columns(2)
        fields["tax_id"] = r3c1.text_input("Tax ID (GSTIN / VAT / EIN)", value=fields.get("tax_id", ""), key=f"tid_{doc_key}")
        fields["payment_terms"] = r3c2.text_input("Payment Terms", value=fields.get("payment_terms", ""), key=f"pt_{doc_key}")

        fields["vendor_address"] = st.text_area("Vendor Address / Contact", value=fields.get("vendor_address", ""), height=68, key=f"vaddr_{doc_key}")

        st.markdown("##### Financial Summary")
        f1, f2, f3 = st.columns(3)
        fields["currency"] = f1.text_input("Currency", value=fields.get("currency", "USD"), key=f"cur_{doc_key}")
        fields["subtotal"] = f2.text_input("Subtotal", value=fields.get("subtotal", ""), key=f"sub_{doc_key}")
        fields["tax_rate"] = f3.text_input("Tax Rate (%)", value=fields.get("tax_rate", ""), key=f"tr_{doc_key}")

        f4, f5, f6 = st.columns(3)
        fields["tax_amount"] = f4.text_input("Tax / GST / VAT", value=fields.get("tax_amount", ""), key=f"ta_{doc_key}")
        fields["discount"] = f5.text_input("Discount", value=fields.get("discount", ""), key=f"disc_{doc_key}")
        fields["shipping"] = f6.text_input("Shipping", value=fields.get("shipping", ""), key=f"ship_{doc_key}")

        fields["total_amount"] = st.text_input("Grand Total Amount", value=fields.get("total_amount", ""), key=f"tot_{doc_key}")

        # Live Math Validation
        active_doc["validation"] = validate_invoice(fields, active_doc["line_items"])
        val_notes = "\n".join(f"- {n}" for n in active_doc["validation"]["notes"])
        if active_doc["validation"]["status"] == "valid":
            st.success(f"**Validation Passed**\n\n{val_notes}")
        else:
            st.warning(f"**Review Recommended**\n\n{val_notes}")

    # --- Tab 2: Editable Line Items Table ---
    with tab_items:
        st.caption("Edit cells, add new rows, or delete rows directly in the table below.")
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
        st.metric("Line Items Sum", f"{fields.get('currency', '')} {items_sum:,.2f}".strip())

    # --- Tab 3: Raw OCR Text & Export ---
    with tab_raw:
        edited_raw = st.text_area(
            "Extracted Raw Text (editable — click 'Re-parse Fields' after corrections)",
            value=active_doc["full_text"],
            height=270,
            key=f"raw_{doc_key}",
        )

        if st.button("Re-parse Fields from Edited Text", type="primary"):
            active_doc["full_text"] = edited_raw
            reparsed = parse_invoice_text(edited_raw)
            active_doc["fields"] = reparsed["fields"]
            active_doc["line_items"] = reparsed["line_items"]
            active_doc["validation"] = reparsed["validation"]
            st.session_state.form_revision += 1
            st.rerun()

        st.divider()
        st.markdown("##### Export This Invoice")
        base_name = os.path.splitext(active_doc["name"])[0]
        e1, e2, e3 = st.columns(3)
        e1.download_button(
            "Download JSON",
            data=export_single_json(active_doc),
            file_name=f"{base_name}_extracted.json",
            mime="application/json",
            width="stretch",
        )
        e2.download_button(
            "Download CSV",
            data=export_batch_csv([active_doc]),
            file_name=f"{base_name}_extracted.csv",
            mime="text/csv",
            width="stretch",
        )
        e3.download_button(
            "Download Excel",
            data=export_batch_excel([active_doc]),
            file_name=f"{base_name}_extracted.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

        with st.expander("Preview Structured JSON Payload"):
            st.code(json.dumps(build_invoice_dict(active_doc), indent=2), language="json")
