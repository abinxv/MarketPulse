"""Phase 1 data viewer: browse the filings, sections and prices loaded into Postgres.

Read-only. Not the final chat UI (that comes in Phase 8); this shows what
ingestion produced so it can be checked by eye.

Run from the repo root: python -m streamlit run ui/streamlit_app.py
"""

import html
import json

import plotly.graph_objects as go
import psycopg
import streamlit as st

from app.db import connect
from app.ingestion.snapshot import BENCHMARK, MANIFEST_PATH
from ui import queries as q

FORM_COLORS = {"10-K": "#d62728", "10-Q": "#ff7f0e", "8-K": "#2ca02c"}

st.set_page_config(page_title="MarketPulse: Phase 1 data", layout="wide")


@st.cache_resource
def get_conn() -> psycopg.Connection:
    """One shared read-only connection; autocommit so reads never hold a transaction open."""
    conn = connect()
    conn.autocommit = True
    return conn


def snapshot_as_of() -> str:
    """The snapshot's cutoff date from the manifest, if it's on disk."""
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text())["as_of"]
    return "unknown"


def overview_page(conn: psycopg.Connection) -> None:
    st.header("Overview")
    st.caption(
        "Phase 1 downloads SEC filings and daily prices once (the snapshot), splits each "
        "filing into its 'Item' sections, and loads everything into Postgres."
    )
    span = q.data_range(conn)
    counts = q.filing_counts(conn)
    form_cols = [c for c in ["10-K", "10-Q", "8-K"] if c in counts.columns]

    cols = st.columns(4)
    cols[0].metric("Data as of", snapshot_as_of())
    cols[1].metric("Companies", len(counts))
    cols[2].metric("Filings", int(counts[form_cols].sum().sum()))
    cols[3].metric("Prices through", str(span["last_price"]))
    st.caption(
        f"Filings dated {span['first_filing']} to {span['last_filing']}; "
        f"prices from {span['first_price']}. {BENCHMARK} is stored as the market benchmark."
    )

    st.subheader("Section splitting results")
    st.caption(
        "How many filings had Risk Factors and MD&A found. Some 10-Qs genuinely have no "
        "Risk Factors item; 8-Ks have neither, only event items such as 2.02."
    )
    st.dataframe(
        q.section_coverage(conn),
        hide_index=True,
        column_config={
            "risk_factors": "Risk Factors found",
            "mdna": "MD&A found",
            "no_sections": "No sections found",
        },
    )

    st.subheader("Filings per company")
    st.dataframe(counts, hide_index=True, use_container_width=True)


def filings_page(conn: psycopg.Connection) -> None:
    st.header("Filing browser")
    ticker = st.selectbox("Company", q.tickers(conn))
    filings = q.list_filings(conn, ticker)

    forms = st.multiselect("Forms", ["10-K", "10-Q", "8-K"], default=["10-K", "10-Q", "8-K"])
    filings = filings[filings["form"].isin(forms)]
    if filings.empty:
        st.info("No filings match.")
        return

    labels = {
        row.id: f"{row.form} · filed {row.filed_at} · {row.sections} sections"
        for row in filings.itertuples()
    }
    doc_id = st.selectbox("Filing", list(labels), format_func=labels.get)
    filing = filings[filings["id"] == doc_id].iloc[0]
    st.markdown(
        f"**{filing.form}**, filed {filing.filed_at}"
        + (f", period/event date {filing.report_date}" if filing.report_date else "")
        + f" · [original on sec.gov]({filing.url})"
    )

    sections = q.get_sections(conn, int(doc_id))
    if sections.empty:
        st.warning("No sections were found in this filing.")
        return

    tabs = st.tabs([f"Item {s.item}" for s in sections.itertuples()])
    for tab, s in zip(tabs, sections.itertuples()):
        with tab:
            st.markdown(f"**Item {s.item}: {s.title}** · {len(s.text.split()):,} words")
            with st.container(height=550):
                # Escaped HTML instead of markdown: filings are full of "$" and "*",
                # which markdown would treat as math and formatting.
                st.html(
                    f'<div style="white-space: pre-wrap; font-size: 0.9rem">'
                    f"{html.escape(s.text)}</div>"
                )


def prices_page(conn: psycopg.Connection) -> None:
    st.header("Prices")
    ticker = st.selectbox("Company", q.tickers(conn))
    mode = st.radio(
        "Show",
        ["Price (adjusted close, $)", f"Indexed vs {BENCHMARK} (first day = 100)"],
        horizontal=True,
    )
    indexed = mode.startswith("Indexed")
    show_markers = st.checkbox("Mark filing dates", value=True)

    prices = q.rebase(q.get_prices(conn, [ticker, BENCHMARK] if indexed else [ticker]))
    value_col = "indexed" if indexed else "adj_close"

    fig = go.Figure()
    for t, series in prices.groupby("ticker"):
        fig.add_trace(
            go.Scatter(
                x=series["date"],
                y=series[value_col],
                name=t,
                mode="lines",
                line={"color": "#999999", "dash": "dot"} if t == BENCHMARK else {},
            )
        )

    if show_markers:
        markers = q.filing_markers(
            prices[prices["ticker"] == ticker], q.list_filings(conn, ticker), value_col
        )
        for form, group in markers.groupby("form"):
            fig.add_trace(
                go.Scatter(
                    x=group["date"],
                    y=group[value_col],
                    name=form,
                    mode="markers",
                    marker={"size": 9, "color": FORM_COLORS.get(form), "symbol": "diamond"},
                    customdata=group["filed_at"].dt.date.astype(str),
                    hovertemplate=f"{form} filed %{{customdata}}<extra></extra>",
                )
            )

    fig.update_layout(
        height=520,
        yaxis_title="Index (first day = 100)" if indexed else "Adjusted close ($)",
        hovermode="closest",
        margin={"t": 20},
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption(
        "Markers show when filings came out, placed on the next trading day. They mark "
        "timing only and say nothing about whether a filing moved the price."
    )
    with st.expander("Raw price rows"):
        st.dataframe(prices, hide_index=True, use_container_width=True)


def main() -> None:
    st.title("MarketPulse · Phase 1 data")
    st.caption("Research and education tool, not investment advice.")
    try:
        conn = get_conn()
        q.tickers(conn)
    except Exception as exc:  # DB down or not loaded: say how to fix it
        st.error(
            "Can't read the database. Start it with `docker compose up -d db`, then run "
            f"`python -m app.ingestion.load`.\n\nDetails: {exc}"
        )
        st.stop()

    page = st.sidebar.radio("Page", ["Overview", "Filings", "Prices"])
    {"Overview": overview_page, "Filings": filings_page, "Prices": prices_page}[page](conn)


main()
