"""Read-only queries and small calculations behind the Phase 1 data viewer.

Kept apart from the Streamlit page so they can be tested without a browser.
"""

from typing import Any

import pandas as pd
import psycopg


def _df(conn: psycopg.Connection, sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    """Run a query and return the rows as a DataFrame with the query's column names."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columns = [c.name for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=columns)


def filing_counts(conn: psycopg.Connection) -> pd.DataFrame:
    """One row per company: how many filings of each form we hold."""
    df = _df(
        conn,
        """SELECT c.ticker, c.name, d.form, COUNT(d.id) AS n
           FROM companies c LEFT JOIN documents d ON d.ticker = c.ticker
           GROUP BY c.ticker, c.name, d.form""",
    )
    table = df.pivot_table(index=["ticker", "name"], columns="form", values="n", fill_value=0)
    table.columns.name = None
    return table.astype(int).reset_index()


def section_coverage(conn: psycopg.Connection) -> pd.DataFrame:
    """Per form: filings, how many have Risk Factors / MD&A, and how many have no sections.

    Risk Factors is item "1A" in a 10-K and "II-1A" in a 10-Q; MD&A is "7" / "I-2".
    8-Ks have neither, so only their "no sections" count is meaningful.
    """
    return _df(
        conn,
        """SELECT d.form,
                  COUNT(*) AS filings,
                  COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM sections s
                      WHERE s.document_id = d.id AND s.item IN ('1A', 'II-1A'))) AS risk_factors,
                  COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM sections s
                      WHERE s.document_id = d.id AND s.item IN ('7', 'I-2'))) AS mdna,
                  COUNT(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM sections s
                      WHERE s.document_id = d.id)) AS no_sections
           FROM documents d
           GROUP BY d.form
           ORDER BY d.form""",
    )


def data_range(conn: psycopg.Connection) -> dict[str, Any]:
    """Date span of the data: earliest/latest filing and latest price."""
    row = _df(
        conn,
        """SELECT (SELECT MIN(filed_at) FROM documents) AS first_filing,
                  (SELECT MAX(filed_at) FROM documents) AS last_filing,
                  (SELECT MIN(date) FROM prices) AS first_price,
                  (SELECT MAX(date) FROM prices) AS last_price""",
    )
    return row.iloc[0].to_dict()


def tickers(conn: psycopg.Connection) -> list[str]:
    return _df(conn, "SELECT ticker FROM companies ORDER BY ticker")["ticker"].tolist()


def list_filings(conn: psycopg.Connection, ticker: str) -> pd.DataFrame:
    """A company's filings, newest first, with how many sections each was split into."""
    return _df(
        conn,
        """SELECT d.id, d.form, d.filed_at, d.report_date, d.url, COUNT(s.id) AS sections
           FROM documents d LEFT JOIN sections s ON s.document_id = d.id
           WHERE d.ticker = %s
           GROUP BY d.id
           ORDER BY d.filed_at DESC, d.form""",
        (ticker,),
    )


def get_sections(conn: psycopg.Connection, document_id: int) -> pd.DataFrame:
    """A filing's sections in document order."""
    return _df(
        conn,
        """SELECT item, title, text FROM sections
           WHERE document_id = %s ORDER BY position""",
        (document_id,),
    )


def get_prices(conn: psycopg.Connection, tickers: list[str]) -> pd.DataFrame:
    """Daily adjusted closes for the given tickers, oldest first."""
    df = _df(
        conn,
        """SELECT ticker, date, adj_close FROM prices
           WHERE ticker = ANY(%s) ORDER BY ticker, date""",
        (tickers,),
    )
    df["date"] = pd.to_datetime(df["date"])
    return df


def rebase(prices: pd.DataFrame) -> pd.DataFrame:
    """Add `indexed`: each ticker's adj_close scaled so its first day = 100.

    Puts a $30 stock and a $600 ETF on one chart: 110 means up 10% since the start.
    """
    out = prices.sort_values(["ticker", "date"]).copy()
    first = out.groupby("ticker")["adj_close"].transform("first")
    out["indexed"] = out["adj_close"] / first * 100
    return out


def filing_markers(prices: pd.DataFrame, filings: pd.DataFrame, value_col: str) -> pd.DataFrame:
    """Place each filing on the price line: the first trading day on or after it was filed.

    Filings can land on weekends or holidays, when there is no price. Filings
    outside the price range are dropped. prices: one ticker, columns date + value_col.
    """
    if filings.empty or prices.empty:
        return pd.DataFrame(columns=["form", "filed_at", "date", value_col])
    left = filings[["form", "filed_at"]].copy()
    # merge_asof needs both date columns at the same precision.
    left["filed_at"] = pd.to_datetime(left["filed_at"]).astype("datetime64[ns]")
    left = left.sort_values("filed_at")
    right = prices[["date", value_col]].sort_values("date")
    right["date"] = right["date"].astype("datetime64[ns]")
    merged = pd.merge_asof(
        left, right, left_on="filed_at", right_on="date", direction="forward"
    )
    return merged.dropna(subset=["date"]).reset_index(drop=True)
