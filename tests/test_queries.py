"""Tests for the viewer's queries. Pure calculations run offline; the SQL test
needs TEST_DATABASE_URL (a throwaway database, as in test_load.py)."""

import os
from pathlib import Path

import pandas as pd
import psycopg
import pytest

from app.ingestion.load import load_snapshot
from tests.test_load import FILING_HTML, PRICES_CSV
from ui import queries as q

TEST_DB = os.getenv("TEST_DATABASE_URL")


def _prices(rows: list[tuple[str, str, float]]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["ticker", "date", "adj_close"])
    df["date"] = pd.to_datetime(df["date"])
    return df


def test_rebase_starts_each_ticker_at_100() -> None:
    df = q.rebase(
        _prices([
            ("AAA", "2026-01-02", 50.0), ("AAA", "2026-01-05", 55.0),
            ("SPY", "2026-01-02", 600.0), ("SPY", "2026-01-05", 594.0),
        ])
    )  # fmt: skip
    assert df["indexed"].round(6).tolist() == [100.0, 110.0, 100.0, 99.0]


def test_filing_markers_snap_to_next_trading_day() -> None:
    prices = q.rebase(
        _prices([("AAA", "2026-01-02", 10.0), ("AAA", "2026-01-05", 12.0)])
    )  # Fri, then Mon
    filings = pd.DataFrame(
        {
            "form": ["8-K", "10-Q", "10-K"],
            # Saturday -> Monday; Friday stays Friday; after the last price -> dropped
            "filed_at": [pd.Timestamp("2026-01-03").date(), pd.Timestamp("2026-01-02").date(),
                         pd.Timestamp("2026-02-01").date()],
        }
    )  # fmt: skip
    markers = q.filing_markers(prices, filings, "indexed")
    assert markers["form"].tolist() == ["10-Q", "8-K"]
    assert markers["date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-01-02", "2026-01-05"]
    assert markers["indexed"].tolist() == [100.0, 120.0]


def test_filing_markers_empty_inputs() -> None:
    assert q.filing_markers(pd.DataFrame(), pd.DataFrame(), "adj_close").empty


@pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")
def test_queries_on_loaded_snapshot(tmp_path: Path) -> None:
    (tmp_path / "f.html").write_text(FILING_HTML)
    (tmp_path / "p.csv").write_text(PRICES_CSV)
    manifest = {
        "companies": [{"ticker": "AAA", "cik": "0000000001", "name": "Aaa Inc"}],
        "filings": [{
            "accession": "0000000001-26-000001", "ticker": "AAA", "form": "10-K",
            "filed_at": "2026-11-20", "report_date": "2026-09-30",
            "url": "https://www.sec.gov/x", "path": "f.html",
        }],
        "prices": [{"ticker": "AAA", "path": "p.csv"}],
    }  # fmt: skip
    with psycopg.connect(TEST_DB) as conn:
        conn.execute("DROP TABLE IF EXISTS sections, documents, prices, companies CASCADE")
        load_snapshot(conn, manifest, root=tmp_path)

        assert q.tickers(conn) == ["AAA"]
        counts = q.filing_counts(conn)
        assert counts.loc[0, "10-K"] == 1
        coverage = q.section_coverage(conn).iloc[0]
        assert (coverage["filings"], coverage["risk_factors"], coverage["mdna"]) == (1, 1, 1)

        filings = q.list_filings(conn, "AAA")
        assert filings.loc[0, "sections"] == 2
        sections = q.get_sections(conn, int(filings.loc[0, "id"]))
        assert sections["item"].tolist() == ["1A", "7"]

        prices = q.get_prices(conn, ["AAA"])
        assert len(prices) == 2
        assert str(q.data_range(conn)["last_price"]) == "2026-11-25"
