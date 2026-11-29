"""Load the on-disk snapshot (data/raw/manifest.json) into Postgres.

No network. Idempotent: re-running updates rows instead of duplicating them.

Run: python -m app.ingestion.load
"""

import json
from pathlib import Path

import psycopg

from app.db import connect, init_db
from app.ingestion import prices
from app.ingestion.sections import html_to_text, split_sections
from app.ingestion.snapshot import MANIFEST_PATH, REPO_ROOT


def upsert_company(conn: psycopg.Connection, company: dict) -> None:
    conn.execute(
        """INSERT INTO companies (ticker, cik, name) VALUES (%(ticker)s, %(cik)s, %(name)s)
           ON CONFLICT (ticker) DO UPDATE SET cik = EXCLUDED.cik, name = EXCLUDED.name""",
        company,
    )


def upsert_document(conn: psycopg.Connection, filing: dict) -> int:
    """Insert or update one filing; return its id."""
    row = conn.execute(
        """INSERT INTO documents (accession, ticker, form, filed_at, report_date, url, raw_path)
           VALUES (%(accession)s, %(ticker)s, %(form)s, %(filed_at)s, %(report_date)s,
                   %(url)s, %(path)s)
           ON CONFLICT (accession) DO UPDATE SET
               ticker = EXCLUDED.ticker, form = EXCLUDED.form, filed_at = EXCLUDED.filed_at,
               report_date = EXCLUDED.report_date, url = EXCLUDED.url,
               raw_path = EXCLUDED.raw_path
           RETURNING id""",
        filing,
    ).fetchone()
    return row[0]


def replace_sections(conn: psycopg.Connection, document_id: int, html: bytes, form: str) -> int:
    """Re-split a filing and replace its sections; return how many were found."""
    sections = split_sections(html_to_text(html), form)
    conn.execute("DELETE FROM sections WHERE document_id = %s", (document_id,))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO sections (document_id, item, title, position, text)
               VALUES (%s, %s, %s, %s, %s)""",
            [(document_id, s.item, s.title, s.position, s.text) for s in sections],
        )
    return len(sections)


def upsert_prices(conn: psycopg.Connection, ticker: str, rows: list[tuple]) -> None:
    """rows: (date, open, high, low, close, adj_close, volume) tuples."""
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO prices (ticker, date, open, high, low, close, adj_close, volume)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (ticker, date) DO UPDATE SET
                   open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                   close = EXCLUDED.close, adj_close = EXCLUDED.adj_close,
                   volume = EXCLUDED.volume""",
            [(ticker, *row) for row in rows],
        )


def load_snapshot(conn: psycopg.Connection, manifest: dict, root: Path = REPO_ROOT) -> None:
    """Load everything in the manifest. Paths in it are relative to root."""
    init_db(conn)
    for company in manifest["companies"]:
        upsert_company(conn, company)

    no_sections = []
    for filing in manifest["filings"]:
        doc_id = upsert_document(conn, filing)
        html = (root / filing["path"]).read_bytes()
        if replace_sections(conn, doc_id, html, filing["form"]) == 0:
            no_sections.append(filing["path"])

    for entry in manifest["prices"]:
        df = prices.read_prices(root / entry["path"])
        rows = [
            (r.date, r.open, r.high, r.low, r.close, r.adj_close, int(r.volume))
            for r in df.itertuples(index=False)
        ]
        upsert_prices(conn, entry["ticker"], rows)

    print(f"Loaded {len(manifest['filings'])} filings, {len(manifest['prices'])} price series.")
    if no_sections:
        print(f"WARNING: no sections found in {len(no_sections)} filings, e.g. {no_sections[0]}")


if __name__ == "__main__":
    with connect() as conn:
        load_snapshot(conn, json.loads(MANIFEST_PATH.read_text()))
