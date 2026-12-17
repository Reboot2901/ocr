"""
Structured Invoice Field Parser & Math Validator.
Extracts vendor metadata, invoice/PO numbers, dates, tax IDs, currency, financial totals,
and line items from raw OCR or native PDF text.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple


def parse_money(raw: Any) -> Optional[float]:
    """Parse localized currency/money strings into a float."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if math.isfinite(raw) else None

    s = str(raw).strip()
    if not s:
        return None

    is_neg = bool(re.match(r"^\(.*\)$", s) or s.startswith("-"))
    # Strip currency prefixes (including "Rs." with a trailing dot!) before cleaning digits
    s = re.sub(r"^\(?\s*-?\s*(?:Rs\.?|INR|USD|EUR|GBP|CAD|AUD|JPY|[$€£₹])\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[^\d.,]", "", s).strip(".,")
    if not s:
        return None

    last_dot = s.rfind(".")
    last_comma = s.rfind(",")

    if last_comma > last_dot and (len(s) - last_comma - 1) == 2:
        # European format: 1.234,56 -> 1234.56
        s = s.replace(".", "").replace(",", ".")
    elif last_comma > -1 and last_dot == -1 and (len(s) - last_comma - 1) == 2:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")

    try:
        val = float(s)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    return -abs(val) if is_neg else val


def format_money(num: Optional[float]) -> str:
    if num is None or not math.isfinite(num):
        return ""
    return f"{num:.2f}"


def detect_currency(text: str) -> str:
    if re.search(r"\bINR\b|₹|\bRs\.?\s?\d", text, re.IGNORECASE):
        return "INR"
    if re.search(r"\bEUR\b|€", text):
        return "EUR"
    if re.search(r"\bGBP\b|£", text):
        return "GBP"
    if re.search(r"\bCAD\b|C\$", text):
        return "CAD"
    if re.search(r"\bAUD\b|A\$", text):
        return "AUD"
    if re.search(r"\bJPY\b|¥", text):
        return "JPY"
    if re.search(r"\bUSD\b|\$", text):
        return "USD"
    return "USD"


def _first_match(text: str, patterns: List[str]) -> str:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m and m.group(1) and m.group(1).strip():
            return m.group(1).strip()
    return ""


def _extract_labeled_amount(
    lines: List[str],
    label_pattern: str,
    exclude_pattern: Optional[str] = None,
) -> Optional[float]:
    label_re = re.compile(label_pattern, re.IGNORECASE)
    excl_re = re.compile(exclude_pattern, re.IGNORECASE) if exclude_pattern else None
    dec_re = re.compile(
        r"-?[\(\s]?(?:[$€£₹]|USD|EUR|GBP|INR|Rs\.?)?\s?\d{1,3}(?:[.,]\d{3})*[.,]\d{2}\)?|"
        r"-?(?:[$€£₹]|USD|EUR|GBP|INR|Rs\.?)?\s?\d+[.,]\d{2}",
        re.IGNORECASE,
    )
    int_re = re.compile(
        r"(?:[$€£₹]|USD|EUR|GBP|INR|Rs\.?)\s?-?\d{1,3}(?:,\d{3})*(?!\d)|"
        r"(?:[$€£₹]|USD|EUR|GBP|INR|Rs\.?)\s?-?\d+",
        re.IGNORECASE,
    )

    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        if not label_re.search(line):
            continue
        if excl_re and excl_re.search(line):
            continue

        cleaned = re.sub(r"\(\s*\d+(?:\.\d+)?\s*%\s*\)|\b\d+(?:\.\d+)?\s*%", " ", line)
        dec_matches = dec_re.findall(cleaned)
        if dec_matches:
            val = parse_money(dec_matches[-1])
            if val is not None:
                return val

        int_matches = int_re.findall(cleaned)
        if int_matches:
            val = parse_money(int_matches[-1])
            if val is not None:
                return val

        if i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if re.match(r"^(?:[$€£₹]|USD|EUR|GBP|INR|Rs\.?)?\s*-?\d[\d.,]*$", nxt, re.IGNORECASE):
                val = parse_money(nxt)
                if val is not None:
                    return val
    return None


def _extract_vendor_info(lines: List[str]) -> Tuple[str, str]:
    ignore_re = re.compile(
        r"^(?:tax\s+invoice|invoice|commercial\s+invoice|proforma\s+invoice|receipt|bill|"
        r"original|duplicate|page\s+\d+|---\s*page|date\b|inv(?:oice)?\s*(?:#|no))",
        re.IGNORECASE,
    )
    address_cue = re.compile(
        r"\b(?:street|st\.|ave\.|avenue|road|rd\.|blvd|suite|ste\.|floor|lane|ln\.|drive|dr\.|"
        r"park|tower|plaza|city|state|zip|pin|po box|\d{5}(?:-\d{4})?|\d{6})\b|"
        r"@|www\.|https?:|\+?\d[\d\s\-()]{7,}",
        re.IGNORECASE,
    )

    vendor_name = ""
    vendor_idx = -1

    for i, line in enumerate(lines[:12]):
        clean = re.split(r"\s{3,}", line)[0].strip()
        if not clean or len(clean) < 2:
            continue
        if ignore_re.match(clean):
            continue
        if re.match(r"^(?:bill\s+to|ship\s+to|sold\s+to|to:|from:)", clean, re.IGNORECASE):
            if clean.lower().startswith("from:"):
                after = re.sub(r"^from:\s*", "", clean, flags=re.IGNORECASE).strip()
                if after:
                    vendor_name = after
                    vendor_idx = i
                    break
                continue
            break
        if re.match(r"^\d+[\s/\-]\d+", clean) and not re.search(r"[A-Za-z]{3,}", clean):
            continue

        vendor_name = re.sub(
            r"\s+(?:tax\s+invoice|commercial\s+invoice|proforma\s+invoice|invoice)\s*$",
            "",
            clean,
            flags=re.IGNORECASE,
        ).strip()
        if not vendor_name:
            continue
        vendor_idx = i
        break

    addr_lines: List[str] = []
    if vendor_idx >= 0:
        for line in lines[vendor_idx + 1 : min(len(lines), vendor_idx + 5)]:
            left = re.split(r"\s{3,}", line)[0].strip()
            if not left:
                continue
            if re.match(
                r"^(?:bill\s+to|ship\s+to|invoice\b|date\b|due\s+date|po\s*#|description|item\b|qty\b)",
                left,
                re.IGNORECASE,
            ):
                break
            if address_cue.search(left) or len(addr_lines) < 2:
                addr_lines.append(left)
            if len(addr_lines) >= 3:
                break

    return vendor_name, ", ".join(addr_lines)


def _extract_customer_name(lines: List[str]) -> str:
    right_col_noise = re.compile(
        r"^(?:ship\s*to|p\.?o\.?\s*(?:number|no\.?|#)|purchase\s+order|payment\s+terms?|"
        r"terms|currency|date|due\s+date|invoice)",
        re.IGNORECASE,
    )
    for i, line in enumerate(lines):
        left = re.split(r"\s{3,}", line)[0].strip()
        m = re.search(
            r"(?:bill\s*to|billed\s*to|sold\s*to|customer|client|invoice\s*to)\s*[:\-]?\s*(.*)",
            left,
            re.IGNORECASE,
        )
        if m:
            same = re.sub(r"\b(?:ship\s*to|invoice\s*(?:#|no|date)).*$", "", (m.group(1) or ""), flags=re.IGNORECASE).strip()
            if same and len(same) > 2 and not right_col_noise.match(same):
                return same
            if i + 1 < len(lines):
                nxt = re.split(r"\s{3,}", lines[i + 1])[0].strip()
                if nxt and not re.match(r"^(?:description|item|qty|date|invoice)", nxt, re.IGNORECASE):
                    return nxt
    return ""


def _extract_line_items(lines: List[str]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    start_idx = 0
    end_idx = len(lines)

    header_re = re.compile(
        r"\b(?:description|item|particulars|service|product)\b.*\b(?:qty|quantity|hrs|hours|rate|price|unit|amount|total)\b",
        re.IGNORECASE,
    )
    footer_re = re.compile(
        r"^\s*(?:sub[\s\-]*total|total\s+amount|grand\s+total|amount\s+due|balance\s+due|total\s*:|"
        r"tax\s*\(?|vat\b|gst\b|cgst\b|sgst\b|igst\b|discount\b|shipping\b|notes?\s*:|thank\s+you|"
        r"payment\s+info|bank\s+details)",
        re.IGNORECASE,
    )

    for i, line in enumerate(lines):
        if header_re.search(line):
            start_idx = i + 1
            break

    for i in range(start_idx, len(lines)):
        if footer_re.search(lines[i]):
            end_idx = i
            break

    curr_opt = r"(?:(?:[$€£₹]|USD|EUR|GBP|INR|Rs\.?)\s*)?"
    num_pat = r"(\d{1,3}(?:,\d{3})*(?:\.\d{2})|\d+\.\d{2})"

    full_row_re = re.compile(
        rf"^(.+?)\s+(\d+(?:\.\d+)?)\s+{curr_opt}{num_pat}\s+{curr_opt}{num_pat}\s*$",
        re.IGNORECASE,
    )
    qty_amt_re = re.compile(
        rf"^(.+?)\s+(\d+(?:\.\d+)?)\s*(?:hrs?|hours?|pcs?|units?|ea)?\s+{curr_opt}{num_pat}\s*$",
        re.IGNORECASE,
    )
    simple_row_re = re.compile(
        rf"^([A-Za-z].{{3,}}?)\s{{2,}}{curr_opt}{num_pat}\s*$",
        re.IGNORECASE,
    )
    skip_noise = re.compile(
        r"^(?:sub[\s\-]*total|total|tax|vat|gst|discount|shipping|balance|amount\s+due|"
        r"invoice|date|due|po\s*#|page\s+\d|bill\s+to|ship\s+to)",
        re.IGNORECASE,
    )

    for raw in lines[start_idx:end_idx]:
        line = raw.strip()
        if not line or len(line) < 5 or skip_noise.match(line):
            continue
        if re.match(r"^[-_=*•]{3,}$", line):
            continue

        m = full_row_re.match(line)
        if m:
            desc = re.sub(r"^\d+[.)]\s+", "", m.group(1)).strip()
            qty = float(m.group(2))
            unit_price = parse_money(m.group(3))
            amount = parse_money(m.group(4))
            if len(desc) >= 2 and amount is not None:
                items.append(
                    {
                        "description": desc,
                        "quantity": qty,
                        "unit_price": unit_price if unit_price is not None else amount,
                        "amount": amount,
                    }
                )
                continue

        if start_idx > 0:
            m = qty_amt_re.match(line)
            if m:
                desc = re.sub(r"^\d+[.)]\s+", "", m.group(1)).strip()
                qty = float(m.group(2))
                amount = parse_money(m.group(3))
                if len(desc) >= 2 and amount is not None and 0 < qty < 10000:
                    items.append(
                        {
                            "description": desc,
                            "quantity": qty,
                            "unit_price": round(amount / qty, 2),
                            "amount": amount,
                        }
                    )
                    continue

            m = simple_row_re.match(line)
            if m:
                desc = re.sub(r"^\d+[.)]\s+", "", m.group(1)).strip()
                amount = parse_money(m.group(2))
                if len(desc) >= 3 and amount is not None:
                    items.append(
                        {
                            "description": desc,
                            "quantity": 1.0,
                            "unit_price": amount,
                            "amount": amount,
                        }
                    )

    return items


def validate_invoice(fields: Dict[str, Any], line_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Cross-check extracted subtotal, tax, shipping, discount, total, and line-item sum."""
    subtotal = parse_money(fields.get("subtotal"))
    tax = parse_money(fields.get("tax_amount")) or 0.0
    discount = abs(parse_money(fields.get("discount")) or 0.0)
    shipping = parse_money(fields.get("shipping")) or 0.0
    total = parse_money(fields.get("total_amount"))

    notes: List[str] = []
    status = "neutral"

    if subtotal is not None and total is not None:
        expected = round(subtotal + tax + shipping - discount, 2)
        diff = abs(expected - total)
        if diff <= 0.05:
            status = "valid"
            parts = [f"Subtotal ({format_money(subtotal)})", f"Tax ({format_money(tax)})"]
            if shipping:
                parts.append(f"Shipping ({format_money(shipping)})")
            expr = " + ".join(parts)
            if discount:
                expr += f" - Discount ({format_money(discount)})"
            notes.append(f"Totals verified: {expr} = {format_money(total)}.")
        else:
            status = "warning"
            notes.append(
                f"Math mismatch of {format_money(diff)}: calculated {format_money(expected)}, "
                f"but Grand Total is {format_money(total)}. Please verify figures."
            )
    elif total is not None:
        status = "valid"
        notes.append(f"Grand Total ({format_money(total)}) detected. Enter Subtotal/Tax for full math verification.")
    else:
        status = "warning"
        notes.append("Grand Total was not detected automatically. Check Raw OCR Text or fill manually.")

    if line_items:
        line_sum = round(sum(parse_money(it.get("amount")) or 0.0 for it in line_items), 2)
        target = subtotal if subtotal is not None else total
        if target is not None:
            diff = abs(line_sum - target)
            if diff <= 0.05:
                notes.append(f"All {len(line_items)} line items sum cleanly to {format_money(line_sum)}.")
            else:
                status = "warning"
                label = "Subtotal" if subtotal is not None else "Total"
                notes.append(
                    f"Line items sum ({format_money(line_sum)}) differs from {label} ({format_money(target)}) "
                    f"by {format_money(diff)}."
                )

    if not fields.get("invoice_number"):
        notes.append("Invoice number was not automatically detected.")

    return {"status": status, "notes": notes}


def parse_invoice_text(raw_text: str) -> Dict[str, Any]:
    """Parse raw OCR or PDF text into structured invoice fields, line items, and validation."""
    text = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [l.strip() for l in text.split("\n") if l.strip()]

    vendor_name, vendor_address = _extract_vendor_info(lines)
    customer_name = _extract_customer_name(lines)
    currency = detect_currency(text)

    invoice_number = _first_match(
        text,
        [
            r"(?:tax\s+)?invoice\s*(?:number|no\.?|#|id)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,28})",
            r"\binv(?:oice)?\s*[#:]\s*([A-Z0-9][A-Z0-9\-/_.]{2,28})",
            r"\bbill\s*(?:no\.?|number|#)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,28})",
            r"\bdocument\s*(?:no\.?|#)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,28})",
            r"\b(INV[\-_]?\d{3,12})\b",
        ],
    )

    po_number = _first_match(
        text,
        [
            r"(?:p\.?o\.?\s*(?:number|no\.?|#)?|purchase\s+order\s*(?:no\.?|#)?)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,24})",
        ],
    )

    date_token = (
        r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}|"
        r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{4})"
    )

    invoice_date = _first_match(
        text,
        [
            rf"(?:invoice\s*date|issue\s*date|bill\s*date|dated?)\s*[:\-]?\s*{date_token}",
            rf"\bdate\s*[:\-]\s*{date_token}",
        ],
    )
    due_date = _first_match(
        text,
        [rf"(?:due\s*date|payment\s*due|pay\s*by|valid\s*until)\s*[:\-]?\s*{date_token}"],
    )

    tax_id = _first_match(
        text,
        [r"(?:GSTIN|GST\s*(?:No\.?|ID)|VAT\s*(?:No\.?|ID|Reg\.?)|EIN|Tax\s*ID|TIN|ABN)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-\s]{5,22})"],
    )
    tax_id = re.split(r"\s{2,}", tax_id)[0].strip() if tax_id else ""

    payment_terms = _first_match(
        text,
        [
            r"(?:payment\s+terms?|terms)\s*[:\-]\s*([^\n]{2,36})",
            r"\b(Net\s+\d{1,3}|Due\s+on\s+receipt|Due\s+upon\s+receipt)\b",
        ],
    )

    subtotal_num = _extract_labeled_amount(lines, r"\b(?:sub[\s\-]*total|net\s+amount|taxable\s+(?:value|amount))\b")

    cgst_rate_m = re.search(r"\bCGST[^\n]{0,12}?(\d{1,2}(?:\.\d{1,2})?)\s*%", text, re.IGNORECASE)
    sgst_rate_m = re.search(r"\bSGST[^\n]{0,12}?(\d{1,2}(?:\.\d{1,2})?)\s*%", text, re.IGNORECASE)
    if cgst_rate_m and sgst_rate_m:
        combined_rate = float(cgst_rate_m.group(1)) + float(sgst_rate_m.group(1))
        tax_rate = f"{combined_rate:g}"
    else:
        tax_rate_match = re.search(
            r"(?:tax|vat|gst|igst|sales\s+tax)[^\n]{0,20}?(\d{1,2}(?:\.\d{1,2})?)\s*%",
            text,
            re.IGNORECASE,
        )
        tax_rate = tax_rate_match.group(1) if tax_rate_match else ""

    cgst = _extract_labeled_amount(lines, r"\bCGST\b")
    sgst = _extract_labeled_amount(lines, r"\bSGST\b")
    if cgst is not None and sgst is not None:
        tax_num: Optional[float] = round(cgst + sgst, 2)
    else:
        tax_num = _extract_labeled_amount(
            lines,
            r"\b(?:sales\s+tax|tax\s+amount|total\s+tax|tax\b|vat\b|gst\b|igst\b)",
            r"\b(?:tax\s*id|tax\s*invoice|taxable|before\s+tax|ex(?:cl)?\.?\s*tax)\b",
        )

    discount_num = _extract_labeled_amount(lines, r"\b(?:discount|less\s+discount|rebate)\b")
    shipping_num = _extract_labeled_amount(lines, r"\b(?:shipping|freight|delivery|handling)\b")

    total_num = _extract_labeled_amount(
        lines,
        r"\b(?:grand\s+total|total\s+due|amount\s+due|balance\s+due|invoice\s+total|total\s+amount|net\s+payable|total\s+payable)\b",
    )
    if total_num is None:
        total_num = _extract_labeled_amount(
            lines,
            r"(?:^|\s)total\b",
            r"\b(?:sub[\s\-]*total|total\s+tax|total\s+qty|total\s+items|total\s+hours)\b",
        )

    line_items = _extract_line_items(lines)

    if subtotal_num is None and line_items:
        lsum = round(sum(parse_money(it.get("amount")) or 0.0 for it in line_items), 2)
        if lsum > 0:
            subtotal_num = lsum

    fields = {
        "vendor_name": vendor_name,
        "vendor_address": vendor_address,
        "invoice_number": invoice_number,
        "po_number": po_number,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "customer_name": customer_name,
        "tax_id": tax_id,
        "payment_terms": payment_terms,
        "currency": currency,
        "subtotal": format_money(subtotal_num),
        "tax_rate": tax_rate,
        "tax_amount": format_money(tax_num),
        "discount": format_money(abs(discount_num) if discount_num is not None else None),
        "shipping": format_money(shipping_num),
        "total_amount": format_money(total_num),
    }

    validation = validate_invoice(fields, line_items)

    return {
        "fields": fields,
        "line_items": line_items,
        "validation": validation,
    }
