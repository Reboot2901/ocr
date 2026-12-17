"""
Export extracted invoice records to JSON, CSV, and multi-sheet Excel (.xlsx).
"""

from __future__ import annotations

import io
import json
from typing import Any, Dict, List

import pandas as pd


def build_invoice_dict(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "file_name": doc.get("name", ""),
        "extraction_method": doc.get("extraction_method", ""),
        "ocr_confidence": doc.get("avg_confidence"),
        "page_count": len(doc.get("pages", [])),
        "processed_at": doc.get("processed_at", ""),
        "fields": dict(doc.get("fields", {})),
        "line_items": list(doc.get("line_items", [])),
    }


def export_single_json(doc: Dict[str, Any]) -> bytes:
    payload = build_invoice_dict(doc)
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def _summary_row(doc: Dict[str, Any]) -> Dict[str, Any]:
    f = doc.get("fields", {})
    return {
        "File Name": doc.get("name", ""),
        "Extraction Method": doc.get("extraction_method", ""),
        "OCR Confidence (%)": doc.get("avg_confidence", ""),
        "Vendor Name": f.get("vendor_name", ""),
        "Vendor Address": f.get("vendor_address", ""),
        "Invoice Number": f.get("invoice_number", ""),
        "PO Number": f.get("po_number", ""),
        "Invoice Date": f.get("invoice_date", ""),
        "Due Date": f.get("due_date", ""),
        "Bill To / Customer": f.get("customer_name", ""),
        "Tax ID": f.get("tax_id", ""),
        "Payment Terms": f.get("payment_terms", ""),
        "Currency": f.get("currency", ""),
        "Subtotal": f.get("subtotal", ""),
        "Tax Rate (%)": f.get("tax_rate", ""),
        "Tax Amount": f.get("tax_amount", ""),
        "Discount": f.get("discount", ""),
        "Shipping": f.get("shipping", ""),
        "Grand Total": f.get("total_amount", ""),
        "Line Items Count": len(doc.get("line_items", [])),
    }


def export_batch_csv(docs: List[Dict[str, Any]]) -> bytes:
    rows = [_summary_row(d) for d in docs]
    df = pd.DataFrame(rows)
    return df.to_csv(index=False).encode("utf-8-sig")


def export_batch_excel(docs: List[Dict[str, Any]]) -> bytes:
    summary_rows = [_summary_row(d) for d in docs]
    item_rows = []
    for d in docs:
        inv_no = d.get("fields", {}).get("invoice_number", "")
        fname = d.get("name", "")
        for it in d.get("line_items", []):
            item_rows.append(
                {
                    "File Name": fname,
                    "Invoice Number": inv_no,
                    "Description": it.get("description", ""),
                    "Quantity": it.get("quantity", 1),
                    "Unit Price": it.get("unit_price", 0),
                    "Amount": it.get("amount", 0),
                }
            )

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame(summary_rows).to_excel(writer, sheet_name="Invoices Summary", index=False)
        pd.DataFrame(
            item_rows
            if item_rows
            else [{"File Name": "", "Invoice Number": "", "Description": "", "Quantity": "", "Unit Price": "", "Amount": ""}]
        ).to_excel(writer, sheet_name="Line Items", index=False)
    return buf.getvalue()
