"""
Interactive Altair charts & batch analytics for InvoiceLens OCR (Streamlit).
Visualizes spend by vendor, subtotal/tax/shipping breakdown, timeline trends,
top line items, and OCR confidence across all processed invoices.
"""

from __future__ import annotations

from typing import Any, Dict, List
import altair as alt
import pandas as pd
import streamlit as st

from invoice_parser import parse_money


def _parse_invoice_date(raw: str):
    if not raw:
        return pd.NaT
    s = str(raw).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%b %d, %Y", "%d %b %Y"):
        try:
            return pd.to_datetime(s, format=fmt)
        except (ValueError, TypeError):
            continue
    return pd.to_datetime(s, errors="coerce")


def build_analytics_dataframes(docs: List[Dict[str, Any]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    inv_rows = []
    item_rows = []

    for d in docs:
        f = d.get("fields", {})
        currency = (f.get("currency") or "USD").strip().upper()
        vendor = (f.get("vendor_name") or d.get("name") or "Unknown").strip()
        inv_no = (f.get("invoice_number") or d.get("name") or "").strip()
        inv_date = _parse_invoice_date(f.get("invoice_date", ""))

        subtotal = parse_money(f.get("subtotal")) or 0.0
        tax = parse_money(f.get("tax_amount")) or 0.0
        shipping = parse_money(f.get("shipping")) or 0.0
        discount = abs(parse_money(f.get("discount")) or 0.0)
        total = parse_money(f.get("total_amount")) or 0.0

        inv_rows.append(
            {
                "File": d.get("name", ""),
                "Invoice": inv_no,
                "Vendor": vendor,
                "Currency": currency,
                "Date": inv_date,
                "Subtotal": subtotal,
                "Tax": tax,
                "Shipping": shipping,
                "Discount": discount,
                "Total": total,
                "Confidence": float(d.get("avg_confidence") or 0),
                "Method": d.get("extraction_method") or "OCR",
                "Line Items": len(d.get("line_items", [])),
            }
        )

        for it in d.get("line_items", []):
            amt = parse_money(it.get("amount")) or 0.0
            desc = str(it.get("description") or "").strip()
            if desc and amt > 0:
                item_rows.append(
                    {
                        "Description": desc if len(desc) <= 42 else desc[:39] + "...",
                        "Full Description": desc,
                        "Vendor": vendor,
                        "Invoice": inv_no,
                        "Currency": currency,
                        "Quantity": parse_money(it.get("quantity")) or 1.0,
                        "Amount": amt,
                    }
                )

    return pd.DataFrame(inv_rows), pd.DataFrame(item_rows)


def render_analytics_dashboard(docs: List[Dict[str, Any]]) -> None:
    if not docs:
        st.info("Upload one or more invoices (or load sample invoices from the sidebar) to view interactive analytics charts.")
        return

    inv_df, items_df = build_analytics_dataframes(docs)

    # Currency filter (important when mixing USD, EUR, INR)
    currencies = sorted(inv_df["Currency"].dropna().unique().tolist())
    filter_col1, filter_col2 = st.columns([1.4, 2.6])
    with filter_col1:
        selected_currency = st.selectbox(
            "Filter by Currency",
            options=["All Currencies"] + currencies,
            index=0,
            key="analytics_currency_filter",
        )
    with filter_col2:
        if selected_currency == "All Currencies" and len(currencies) > 1:
            st.caption(
                f"Showing {len(inv_df)} invoices across {len(currencies)} currencies ({', '.join(currencies)}). "
                "Select a single currency for exact same-currency totals."
            )

    if selected_currency != "All Currencies":
        inv_view = inv_df[inv_df["Currency"] == selected_currency].copy()
        items_view = items_df[items_df["Currency"] == selected_currency].copy() if not items_df.empty else items_df
        unit_label = selected_currency
    else:
        inv_view = inv_df.copy()
        items_view = items_df.copy()
        unit_label = currencies[0] if len(currencies) == 1 else "Mixed"

    # Top Batch KPIs
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Invoices Analyzed", str(len(inv_view)))
    total_sum = inv_view["Total"].sum()
    k2.metric(
        f"Total Spend ({unit_label})",
        f"{total_sum:,.2f}" if unit_label != "Mixed" else f"{len(currencies)} currencies",
    )
    tax_sum = inv_view["Tax"].sum()
    k3.metric(
        f"Total Tax / GST ({unit_label})",
        f"{tax_sum:,.2f}" if unit_label != "Mixed" else "Filter currency",
    )
    k4.metric("Avg OCR Confidence", f"{inv_view['Confidence'].mean():.1f}%")

    st.write("")

    # Row 1: Spend by Vendor + Financial Component Breakdown
    c1, c2 = st.columns(2, gap="large")

    with c1:
        st.markdown("#### Total Spend by Vendor")
        vendor_agg = (
            inv_view.groupby(["Vendor", "Currency"], as_index=False)
            .agg(Total=("Total", "sum"), Invoices=("Invoice", "count"))
            .sort_values("Total", ascending=False)
        )
        vendor_chart = (
            alt.Chart(vendor_agg)
            .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
            .encode(
                x=alt.X("Total:Q", title=f"Total Amount ({unit_label})"),
                y=alt.Y("Vendor:N", sort="-x", title=None, axis=alt.Axis(labelLimit=180)),
                color=alt.Color("Currency:N", legend=alt.Legend(orient="top")),
                tooltip=[
                    "Vendor",
                    "Currency",
                    alt.Tooltip("Invoices:Q", title="Invoices"),
                    alt.Tooltip("Total:Q", format=",.2f", title="Total Spend"),
                ],
            )
            .properties(height=max(220, len(vendor_agg) * 44))
        )
        st.altair_chart(vendor_chart, width="stretch")

    with c2:
        st.markdown("#### Subtotal vs. Tax vs. Shipping Breakdown")
        melted = inv_view.melt(
            id_vars=["Invoice", "Vendor", "Currency"],
            value_vars=["Subtotal", "Tax", "Shipping"],
            var_name="Component",
            value_name="Amount",
        )
        melted = melted[melted["Amount"] > 0]
        if not melted.empty:
            breakdown_chart = (
                alt.Chart(melted)
                .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
                .encode(
                    x=alt.X("Invoice:N", title="Invoice", axis=alt.Axis(labelAngle=-20)),
                    y=alt.Y("Amount:Q", title=f"Amount ({unit_label})"),
                    color=alt.Color(
                        "Component:N",
                        scale=alt.Scale(
                            domain=["Subtotal", "Tax", "Shipping"],
                            range=["#2563EB", "#F59E0B", "#10B981"],
                        ),
                        legend=alt.Legend(orient="top"),
                    ),
                    tooltip=[
                        "Invoice",
                        "Vendor",
                        "Currency",
                        "Component",
                        alt.Tooltip("Amount:Q", format=",.2f"),
                    ],
                )
                .properties(height=max(220, len(inv_view) * 32))
            )
            st.altair_chart(breakdown_chart, width="stretch")
        else:
            st.info("No subtotal/tax figures detected yet for breakdown chart.")

    st.write("")

    # Row 2: Top Line Items + OCR Confidence by Document
    c3, c4 = st.columns(2, gap="large")

    with c3:
        st.markdown("#### Top Line Items by Spend")
        if not items_view.empty:
            top_items = items_view.sort_values("Amount", ascending=False).head(10)
            items_chart = (
                alt.Chart(top_items)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    x=alt.X("Amount:Q", title=f"Line Amount ({unit_label})"),
                    y=alt.Y("Description:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
                    color=alt.Color("Currency:N", legend=alt.Legend(orient="top")),
                    tooltip=[
                        alt.Tooltip("Full Description:N", title="Item"),
                        "Vendor",
                        "Invoice",
                        "Currency",
                        alt.Tooltip("Quantity:Q", format=",.1f"),
                        alt.Tooltip("Amount:Q", format=",.2f"),
                    ],
                )
                .properties(height=max(240, len(top_items) * 30))
            )
            st.altair_chart(items_chart, width="stretch")
        else:
            st.info("No line items extracted yet.")

    with c4:
        st.markdown("#### OCR Confidence & Extraction Method")
        conf_bars = (
            alt.Chart(inv_view)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("Invoice:N", title="Invoice", axis=alt.Axis(labelAngle=-20)),
                y=alt.Y("Confidence:Q", title="Confidence (%)", scale=alt.Scale(domain=[0, 105])),
                color=alt.Color("Method:N", legend=alt.Legend(orient="top")),
                tooltip=[
                    "File",
                    "Invoice",
                    "Method",
                    alt.Tooltip("Confidence:Q", title="Confidence (%)"),
                    "Line Items",
                ],
            )
        )
        threshold_rule = (
            alt.Chart(pd.DataFrame({"y": [85]}))
            .mark_rule(color="#059669", strokeDash=[5, 4], strokeWidth=1.5)
            .encode(y="y:Q")
        )
        st.altair_chart((conf_bars + threshold_rule).properties(height=260), width="stretch")

    # Row 3: Spend Timeline (when dates exist)
    dated = inv_view.dropna(subset=["Date"]).sort_values("Date")
    if len(dated) >= 1:
        st.write("")
        st.markdown("#### Invoice Totals Over Time")
        timeline = (
            alt.Chart(dated)
            .mark_line(point=alt.OverlayMarkDef(size=75, filled=True), strokeWidth=2.5)
            .encode(
                x=alt.X("Date:T", title="Invoice Date"),
                y=alt.Y("Total:Q", title=f"Grand Total ({unit_label})"),
                color=alt.Color("Currency:N", legend=alt.Legend(orient="top")),
                tooltip=[
                    alt.Tooltip("Date:T", format="%Y-%m-%d"),
                    "Vendor",
                    "Invoice",
                    "Currency",
                    alt.Tooltip("Total:Q", format=",.2f"),
                ],
            )
            .properties(height=240)
        )
        st.altair_chart(timeline, width="stretch")

    # Summary Table
    with st.expander("View Aggregated Invoice Table"):
        display_cols = ["Invoice", "Vendor", "Date", "Currency", "Subtotal", "Tax", "Shipping", "Discount", "Total", "Confidence", "Method"]
        tbl = inv_view[display_cols].copy()
        tbl["Date"] = tbl["Date"].dt.strftime("%Y-%m-%d").fillna("")
        st.dataframe(tbl, width="stretch", hide_index=True)
