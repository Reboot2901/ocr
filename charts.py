"""
Interactive Altair charts & batch analytics for LedgerDesk (Streamlit).
Uses a restrained editorial financial color palette and clean typography.
"""

from __future__ import annotations

from typing import Any, Dict, List
import altair as alt
import pandas as pd
import streamlit as st

from invoice_parser import parse_money

# Cohesive muted editorial finance palette
CURRENCY_PALETTE = ["#1C1917", "#0F766E", "#B45309", "#57534E", "#047857", "#7C2D12"]
COMPONENT_COLORS = ["#1C1917", "#B45309", "#0F766E"]
METHOD_COLORS = ["#0F766E", "#1C1917", "#B45309", "#57534E"]


def _style_chart(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure_view(stroke="#E4E2DC", strokeWidth=1, fill="#FFFFFF")
        .configure_axis(
            labelFont="IBM Plex Sans, sans-serif",
            titleFont="IBM Plex Sans, sans-serif",
            labelFontSize=11,
            titleFontSize=11,
            labelColor="#57534E",
            titleColor="#78756E",
            gridColor="#EFECE6",
            domainColor="#D6D3CB",
            tickColor="#D6D3CB",
        )
        .configure_legend(
            labelFont="IBM Plex Sans, sans-serif",
            titleFont="IBM Plex Sans, sans-serif",
            labelFontSize=11,
            titleFontSize=11,
            labelColor="#44403C",
            titleColor="#78756E",
            orient="top",
            direction="horizontal",
            symbolType="square",
        )
    )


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
                        "Description": desc if len(desc) <= 40 else desc[:37] + "...",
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
        st.info("Upload invoices or load the sample batch from the sidebar to view analytics.")
        return

    inv_df, items_df = build_analytics_dataframes(docs)
    currencies = sorted(inv_df["Currency"].dropna().unique().tolist())

    hdr_l, hdr_r = st.columns([2.4, 1.2])
    with hdr_l:
        st.markdown('<h2 class="doc-title" style="margin-bottom:2px;">Spend &amp; Extraction Overview</h2>', unsafe_allow_html=True)
        if len(currencies) > 1:
            st.caption(f"{len(inv_df)} invoices loaded across {', '.join(currencies)}. Filter by currency for exact totals.")
        else:
            st.caption(f"{len(inv_df)} invoices loaded ({currencies[0]}).")
    with hdr_r:
        selected_currency = st.selectbox(
            "Currency filter",
            options=["All Currencies"] + currencies,
            index=0,
            label_visibility="collapsed",
            key="analytics_currency_filter",
        )

    if selected_currency != "All Currencies":
        inv_view = inv_df[inv_df["Currency"] == selected_currency].copy()
        items_view = items_df[items_df["Currency"] == selected_currency].copy() if not items_df.empty else items_df
        unit_label = selected_currency
    else:
        inv_view = inv_df.copy()
        items_view = items_df.copy()
        unit_label = currencies[0] if len(currencies) == 1 else "Mixed"

    # KPI Row
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Invoices", str(len(inv_view)))
    total_sum = inv_view["Total"].sum()
    k2.metric(
        f"Total Spend ({unit_label})",
        f"{total_sum:,.2f}" if unit_label != "Mixed" else f"{len(currencies)} currencies",
    )
    tax_sum = inv_view["Tax"].sum()
    k3.metric(
        f"Total Tax ({unit_label})",
        f"{tax_sum:,.2f}" if unit_label != "Mixed" else "Select currency",
    )
    k4.metric("Avg Confidence", f"{inv_view['Confidence'].mean():.1f}%")

    st.write("")

    # Row 1: Vendor Spend + Component Breakdown
    c1, c2 = st.columns(2, gap="large")

    with c1:
        st.markdown('<div class="section-kicker">Total Spend by Vendor</div>', unsafe_allow_html=True)
        vendor_agg = (
            inv_view.groupby(["Vendor", "Currency"], as_index=False)
            .agg(Total=("Total", "sum"), Invoices=("Invoice", "count"))
            .sort_values("Total", ascending=False)
        )
        vendor_chart = _style_chart(
            alt.Chart(vendor_agg)
            .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3, size=24)
            .encode(
                x=alt.X("Total:Q", title=f"Amount ({unit_label})"),
                y=alt.Y("Vendor:N", sort="-x", title=None, axis=alt.Axis(labelLimit=185)),
                color=alt.Color("Currency:N", scale=alt.Scale(range=CURRENCY_PALETTE), title=None),
                tooltip=[
                    "Vendor",
                    "Currency",
                    alt.Tooltip("Invoices:Q", title="Invoices"),
                    alt.Tooltip("Total:Q", format=",.2f", title="Total Spend"),
                ],
            )
            .properties(height=max(220, len(vendor_agg) * 46))
        )
        st.altair_chart(vendor_chart, width="stretch")

    with c2:
        st.markdown('<div class="section-kicker">Subtotal, Tax &amp; Shipping</div>', unsafe_allow_html=True)
        melted = inv_view.melt(
            id_vars=["Invoice", "Vendor", "Currency"],
            value_vars=["Subtotal", "Tax", "Shipping"],
            var_name="Component",
            value_name="Amount",
        )
        melted = melted[melted["Amount"] > 0]
        if not melted.empty:
            breakdown_chart = _style_chart(
                alt.Chart(melted)
                .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2, size=34)
                .encode(
                    x=alt.X("Invoice:N", title=None, axis=alt.Axis(labelAngle=-18)),
                    y=alt.Y("Amount:Q", title=f"Amount ({unit_label})"),
                    color=alt.Color(
                        "Component:N",
                        scale=alt.Scale(domain=["Subtotal", "Tax", "Shipping"], range=COMPONENT_COLORS),
                        title=None,
                    ),
                    tooltip=[
                        "Invoice",
                        "Vendor",
                        "Currency",
                        "Component",
                        alt.Tooltip("Amount:Q", format=",.2f"),
                    ],
                )
                .properties(height=max(220, len(inv_view) * 34))
            )
            st.altair_chart(breakdown_chart, width="stretch")
        else:
            st.caption("No subtotal or tax values available.")

    st.write("")

    # Row 2: Top Line Items + OCR Confidence
    c3, c4 = st.columns(2, gap="large")

    with c3:
        st.markdown('<div class="section-kicker">Top Line Items</div>', unsafe_allow_html=True)
        if not items_view.empty:
            top_items = items_view.sort_values("Amount", ascending=False).head(8)
            items_chart = _style_chart(
                alt.Chart(top_items)
                .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3, size=18)
                .encode(
                    x=alt.X("Amount:Q", title=f"Line Total ({unit_label})"),
                    y=alt.Y("Description:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
                    color=alt.Color("Currency:N", scale=alt.Scale(range=CURRENCY_PALETTE), title=None),
                    tooltip=[
                        alt.Tooltip("Full Description:N", title="Description"),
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
            st.caption("No line items extracted yet.")

    with c4:
        st.markdown('<div class="section-kicker">OCR Confidence by Document</div>', unsafe_allow_html=True)
        conf_bars = (
            alt.Chart(inv_view)
            .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2, size=34)
            .encode(
                x=alt.X("Invoice:N", title=None, axis=alt.Axis(labelAngle=-18)),
                y=alt.Y("Confidence:Q", title="Confidence (%)", scale=alt.Scale(domain=[0, 105])),
                color=alt.Color("Method:N", scale=alt.Scale(range=METHOD_COLORS), title=None),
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
            .mark_rule(color="#0F766E", strokeDash=[4, 4], strokeWidth=1.5)
            .encode(y="y:Q")
        )
        st.altair_chart(_style_chart((conf_bars + threshold_rule).properties(height=255)), width="stretch")

    # Row 3: Spend Timeline
    dated = inv_view.dropna(subset=["Date"]).sort_values("Date")
    if len(dated) >= 1:
        st.write("")
        st.markdown('<div class="section-kicker">Invoice Totals by Date</div>', unsafe_allow_html=True)
        timeline = _style_chart(
            alt.Chart(dated)
            .mark_line(point=alt.OverlayMarkDef(size=65, filled=True), strokeWidth=2)
            .encode(
                x=alt.X("Date:T", title=None),
                y=alt.Y("Total:Q", title=f"Grand Total ({unit_label})"),
                color=alt.Color("Currency:N", scale=alt.Scale(range=CURRENCY_PALETTE), title=None),
                tooltip=[
                    alt.Tooltip("Date:T", format="%Y-%m-%d"),
                    "Vendor",
                    "Invoice",
                    "Currency",
                    alt.Tooltip("Total:Q", format=",.2f"),
                ],
            )
            .properties(height=230)
        )
        st.altair_chart(timeline, width="stretch")

    with st.expander("Ledger summary table"):
        display_cols = ["Invoice", "Vendor", "Date", "Currency", "Subtotal", "Tax", "Shipping", "Discount", "Total", "Confidence", "Method"]
        tbl = inv_view[display_cols].copy()
        tbl["Date"] = tbl["Date"].dt.strftime("%Y-%m-%d").fillna("")
        st.dataframe(tbl, width="stretch", hide_index=True)
