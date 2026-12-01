"""Integration tests: load a tiny snapshot into Postgres, twice. Needs TEST_DATABASE_URL."""

import json
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from app.ingestion.load import load_snapshot

FILING_HTML = (
    "<p>Item 1A. Risk Factors</p><p>Risky. Very risky indeed.</p>"
    "<p>Item 7. MD&A</p><p>Fine.</p>"
)
PRICES_CSV = (
    "date,open,high,low,close,adj_close,volume\n"
    "2026-11-24,1,2,0.5,1.5,1.4,100\n"
    "2026-11-25,1.5,2,1,1.8,1.7,200\n"
)
NEWS = [
    {"id": 1, "datetime": int(datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp()),
     "headline": "Apple news", "source": "Reuters", "summary": "S", "url": "https://e.com"},
]  # fmt: skip
TABLES = ["companies", "documents", "sections", "chunks", "prices", "news"]


def words(text: str) -> int:
    return len(text.split())


def make_snapshot(root: Path) -> dict:
    (root / "f.html").write_text(FILING_HTML)
    (root / "p.csv").write_text(PRICES_CSV)
    (root / "n.json").write_text(json.dumps(NEWS))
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
        "news": [{"ticker": "AAPL", "path": "n.json"}],
    }  # fmt: skip


def counts(conn: psycopg.Connection) -> tuple[int, ...]:
    return tuple(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES)


def test_load_is_idempotent(db: psycopg.Connection, tmp_path: Path) -> None:
    manifest = make_snapshot(tmp_path)
    load_snapshot(db, manifest, root=tmp_path, count_tokens=words)
    assert counts(db) == (1, 1, 2, 2, 2, 1)

    chunk_ids = db.execute("SELECT id FROM chunks ORDER BY id").fetchall()
    load_snapshot(db, manifest, root=tmp_path, count_tokens=words)  # second run
    assert counts(db) == (1, 1, 2, 2, 2, 1)
    # Unchanged sections keep their chunks (and so their embeddings).
    assert db.execute("SELECT id FROM chunks ORDER BY id").fetchall() == chunk_ids


def test_chunks_carry_metadata_and_full_text(db: psycopg.Connection, tmp_path: Path) -> None:
    load_snapshot(db, make_snapshot(tmp_path), root=tmp_path, count_tokens=words)
    row = db.execute(
        "SELECT ticker, form, item, filed_at::text, position, text, token_count "
        "FROM chunks WHERE item = '1A'"
    ).fetchone()
    assert row == ("AAPL", "10-K", "1A", "2026-10-31", 0,
                   "Item 1A. Risk Factors\nRisky. Very risky indeed.", 8)  # fmt: skip
    # The generated tsvector makes the chunk findable by keyword ("risky" -> "riski").
    hits = db.execute("SELECT item FROM chunks WHERE tsv @@ to_tsquery('english', 'risky')")
    assert [r[0] for r in hits] == ["1A"]


def test_changed_filing_is_rechunked(db: psycopg.Connection, tmp_path: Path) -> None:
    manifest = make_snapshot(tmp_path)
    load_snapshot(db, manifest, root=tmp_path, count_tokens=words)
    (tmp_path / "f.html").write_text(FILING_HTML.replace("Fine.", "Now different."))
    load_snapshot(db, manifest, root=tmp_path, count_tokens=words)
    texts = [r[0] for r in db.execute("SELECT text FROM chunks WHERE item = '7'")]
    assert texts == ["Item 7. MD&A\nNow different."]


def test_news_reload_keeps_sentiment(db: psycopg.Connection, tmp_path: Path) -> None:
    manifest = make_snapshot(tmp_path)
    load_snapshot(db, manifest, root=tmp_path, count_tokens=words)
    db.execute("UPDATE news SET sentiment = 'positive'")
    load_snapshot(db, manifest, root=tmp_path, count_tokens=words)
    assert db.execute("SELECT headline, sentiment FROM news").fetchall() == [
        ("Apple news", "positive")
    ]
