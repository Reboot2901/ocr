# InvoiceLens OCR — Streamlit Edition

A local Python + **Streamlit** OCR extraction studio for **digital PDFs, multi-page scanned PDFs, and scanned invoice images** (`PNG`, `JPG`, `JPEG`, `WEBP`, `TIFF`, `BMP`).

## Why This Stack?

- **Zero External Binary Hassles**:
  - Uses **PyMuPDF (`pymupdf`)** for PDF native text extraction and high-DPI page rendering (no Poppler install needed on Windows).
  - Uses **RapidOCR (`rapidocr-onnxruntime`)** for fast, high-accuracy CPU OCR on scanned PDFs & images out of the box (no Tesseract `.exe` install required, though `pytesseract` is also supported as an optional engine in the sidebar).
- **Split-Screen Studio**:
  - Side-by-side document viewer with color-coded OCR bounding boxes (High/Medium/Low confidence), preprocessed filter view, page selector, and rotation.
  - Inline-editable extracted fields (`Vendor`, `Invoice #`, `PO #`, `Dates`, `Bill To`, `Tax ID`, `Currency`, `Subtotal`, `Tax / CGST+SGST`, `Discount`, `Shipping`, `Grand Total`), live math verification, and interactive `st.data_editor` line-items table.
- **Built-In Samples & Exports**:
  - One-click **Sample PDF** and **Scanned PNG** generators to test immediately.
  - Export single or batch invoices to **JSON**, **CSV**, and multi-sheet **Excel (`.xlsx`)**.

## Quick Start (Windows)

> **Prerequisite:** Python 3.10–3.12 installed. If Python is not installed yet, run:
> ```powershell
> winget install -e --id Python.Python.3.12
> ```

Then either:
1. Double-click **`Run-Streamlit.bat`** (automatically creates `.venv`, installs packages, and starts Streamlit), **or**
2. Run manually in PowerShell:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   streamlit run app.py
   ```

## Project Structure

- `app.py` — Streamlit UI, sidebar controls, document queue, split-screen viewer & editors
- `ocr_engine.py` — Hybrid PyMuPDF native PDF text + RapidOCR / optional Tesseract engine
- `preprocessor.py` — Pillow/NumPy scan enhancement (auto-levels contrast, sharpen, Otsu B&W, rotation, bounding-box overlay)
- `invoice_parser.py` — Structured invoice field extraction, line-item parser, and math validator
- `sample_generator.py` — On-the-fly digital PDF and scanned PNG sample invoice generators
- `exporter.py` — JSON, CSV, and multi-sheet Excel (`.xlsx`) exporters
- `requirements.txt` — Python dependencies
- `.streamlit/config.toml` — Streamlit theme and upload configuration
- `Run-Streamlit.bat` — One-click Windows setup & launcher
