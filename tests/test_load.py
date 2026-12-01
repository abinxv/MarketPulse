"""Integration test: load a tiny snapshot into Postgres, twice.

Needs a throwaway database: set TEST_DATABASE_URL (its tables are dropped).
Skipped when it isn't set, so `pytest` still works without Postgres.
"""

import os
from pathlib import Path

import psycopg
import pytest

from app.ingestion.load import load_snapshot

TEST_DB = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")

FILING_HTML = "<p>Item 1A. Risk Factors</p><p>Risky.</p><p>Item 7. MD&A</p><p>Fine.</p>"
PRICES_CSV = (
    "date,open,high,low,close,adj_close,volume\n"
    "2026-11-24,1,2,0.5,1.5,1.4,100\n"
    "2026-11-25,1.5,2,1,1.8,1.7,200\n"
)


@pytest.fixture
def conn() -> psycopg.Connection:
    with psycopg.connect(TEST_DB) as c:
        c.execute("DROP TABLE IF EXISTS sections, documents, prices, companies CASCADE")
        yield c
        c.rollback()


def make_snapshot(root: Path) -> dict:
    (root / "f.html").write_text(FILING_HTML)
    (root / "p.csv").write_text(PRICES_CSV)
    return {
        "companies": [{"ticker": "AAPL", "cik": "0000320193", "name": "Apple Inc."}],
        "filings": [
            {
                "ticker": "AAPL", "form": "10-K", "accession": "0000320193-26-000001",
                "filed_at": "2026-10-31", "report_date": "2026-09-27",
                "url": "https://www.sec.gov/x.htm", "path": "f.html",
            }
        ],
        "prices": [{"ticker": "AAPL", "path": "p.csv"}],
    }  # fmt: skip


def counts(conn: psycopg.Connection) -> tuple[int, ...]:
    tables = ["companies", "documents", "sections", "prices"]
    return tuple(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables)


def test_load_is_idempotent(conn: psycopg.Connection, tmp_path: Path) -> None:
    manifest = make_snapshot(tmp_path)
    load_snapshot(conn, manifest, root=tmp_path)
    assert counts(conn) == (1, 1, 2, 2)

    load_snapshot(conn, manifest, root=tmp_path)  # second run: no duplicates
    assert counts(conn) == (1, 1, 2, 2)

    items = conn.execute("SELECT item FROM sections ORDER BY position").fetchall()
    assert [r[0] for r in items] == ["1A", "7"]
