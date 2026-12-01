"""Load the on-disk snapshot (data/raw/manifest.json) into Postgres.

No network. Idempotent: re-running updates rows instead of duplicating them.
Steps: companies -> documents + sections -> chunks -> prices -> news.
Embeddings are a separate, slower step: python -m app.ingestion.embed

Run: python -m app.ingestion.load
"""

import json
from pathlib import Path

import psycopg

from app.db import connect, init_db
from app.ingestion import news, prices
from app.ingestion.chunker import TokenCounter, chunk_text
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
    """Re-split a filing and replace its sections; return how many were found.

    Unchanged sections are left alone: replacing them would delete their chunks
    (ON DELETE CASCADE) and force a slow re-embed for no reason.
    """
    sections = split_sections(html_to_text(html), form)
    new_rows = [(s.item, s.title, s.position, s.text) for s in sections]
    old_rows = conn.execute(
        "SELECT item, title, position, text FROM sections WHERE document_id = %s ORDER BY position",
        (document_id,),
    ).fetchall()
    if old_rows == new_rows:
        return len(sections)

    conn.execute("DELETE FROM sections WHERE document_id = %s", (document_id,))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO sections (document_id, item, title, position, text)
               VALUES (%s, %s, %s, %s, %s)""",
            [(document_id, *row) for row in new_rows],
        )
    return len(sections)


def chunk_new_sections(conn: psycopg.Connection, count_tokens: TokenCounter | None = None) -> int:
    """Chunk every section that has no chunks yet; return how many chunks were added."""
    sections = conn.execute(
        """SELECT s.id, s.document_id, d.ticker, d.form, s.item, d.filed_at, s.text
           FROM sections s JOIN documents d ON d.id = s.document_id
           WHERE NOT EXISTS (SELECT 1 FROM chunks c WHERE c.section_id = s.id)
           ORDER BY s.document_id, s.position"""  # chunk ids follow reading order
    ).fetchall()
    added = 0
    with conn.cursor() as cur:
        for section_id, document_id, ticker, form, item, filed_at, text in sections:
            chunks = chunk_text(text, count_tokens=count_tokens)
            cur.executemany(
                """INSERT INTO chunks (section_id, document_id, ticker, form, item, filed_at,
                                       position, text, token_count)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (section_id, document_id, ticker, form, item, filed_at,
                     c.position, c.text, c.token_count)
                    for c in chunks
                ],
            )  # fmt: skip
            added += len(chunks)
    return added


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


def upsert_news(conn: psycopg.Connection, items: list[news.NewsItem]) -> None:
    """Insert or update articles. Sentiment columns are never touched here (Phase 3 owns them)."""
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO news (finnhub_id, ticker, published_at, source, headline, summary, url)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (ticker, finnhub_id) DO UPDATE SET
                   published_at = EXCLUDED.published_at, source = EXCLUDED.source,
                   headline = EXCLUDED.headline, summary = EXCLUDED.summary,
                   url = EXCLUDED.url""",
            [
                (n.finnhub_id, n.ticker, n.published_at, n.source, n.headline, n.summary, n.url)
                for n in items
            ],
        )


def load_snapshot(
    conn: psycopg.Connection,
    manifest: dict,
    root: Path = REPO_ROOT,
    count_tokens: TokenCounter | None = None,
) -> None:
    """Load everything in the manifest. Paths in it are relative to root.

    count_tokens: the chunker's token counter (default: the bge tokenizer).
    """
    init_db(conn)
    for company in manifest["companies"]:
        upsert_company(conn, company)

    no_sections = []
    for filing in manifest["filings"]:
        doc_id = upsert_document(conn, filing)
        html = (root / filing["path"]).read_bytes()
        if replace_sections(conn, doc_id, html, filing["form"]) == 0:
            no_sections.append(filing["path"])
    new_chunks = chunk_new_sections(conn, count_tokens)

    for entry in manifest["prices"]:
        df = prices.read_prices(root / entry["path"])
        rows = [
            (r.date, r.open, r.high, r.low, r.close, r.adj_close, int(r.volume))
            for r in df.itertuples(index=False)
        ]
        upsert_prices(conn, entry["ticker"], rows)

    articles = 0
    for entry in manifest.get("news", []):  # snapshots made before Phase 2 have no news
        items = news.parse_news(json.loads((root / entry["path"]).read_text()), entry["ticker"])
        upsert_news(conn, items)
        articles += len(items)

    print(
        f"Loaded {len(manifest['filings'])} filings ({new_chunks} new chunks), "
        f"{len(manifest['prices'])} price series, {articles} news articles."
    )
    if no_sections:
        print(f"WARNING: no sections found in {len(no_sections)} filings, e.g. {no_sections[0]}")


if __name__ == "__main__":
    with connect() as conn:
        load_snapshot(conn, json.loads(MANIFEST_PATH.read_text()))
