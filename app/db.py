"""Database connection and schema setup (Postgres + pgvector).

Phase 1: companies, documents, sections, prices.
Phase 2: chunks (embeddings + full-text), news.
"""

import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    ticker TEXT PRIMARY KEY,
    cik    TEXT NOT NULL UNIQUE,  -- 10-digit, zero-padded
    name   TEXT NOT NULL
);

-- One row per filing (10-K, 10-Q or 8-K).
CREATE TABLE IF NOT EXISTS documents (
    id          SERIAL PRIMARY KEY,
    accession   TEXT NOT NULL UNIQUE,  -- SEC's ID for a filing; makes re-loads idempotent
    ticker      TEXT NOT NULL REFERENCES companies (ticker),
    form        TEXT NOT NULL,
    filed_at    DATE NOT NULL,
    report_date DATE,                  -- period end (10-K/10-Q) or event date (8-K)
    url         TEXT NOT NULL,         -- source on sec.gov, shown in citations
    raw_path    TEXT NOT NULL          -- local snapshot file, relative to the repo
);
CREATE INDEX IF NOT EXISTS documents_ticker_form_filed
    ON documents (ticker, form, filed_at DESC);

-- A filing split into its "Item" sections (e.g. 1A Risk Factors, 7 MD&A).
-- Chunks in Phase 2 are cut from these, so every chunk knows its section.
CREATE TABLE IF NOT EXISTS sections (
    id          SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    item        TEXT NOT NULL,  -- "1A" in a 10-K, "II-1A" in a 10-Q, "2.02" in an 8-K
    title       TEXT NOT NULL,
    position    INTEGER NOT NULL,  -- order within the filing
    text        TEXT NOT NULL,
    UNIQUE (document_id, item)
);

-- Daily prices. No foreign key to companies on purpose: we also store
-- benchmarks such as SPY (needed later for "return vs the market").
CREATE TABLE IF NOT EXISTS prices (
    ticker    TEXT NOT NULL,
    date      DATE NOT NULL,
    open      DOUBLE PRECISION,
    high      DOUBLE PRECISION,
    low       DOUBLE PRECISION,
    close     DOUBLE PRECISION NOT NULL,
    adj_close DOUBLE PRECISION NOT NULL,  -- adjusted for splits/dividends; use for returns
    volume    BIGINT,
    PRIMARY KEY (ticker, date)
);

-- Search units cut from sections (chunker.py). ticker/form/item/filed_at are
-- copied from the document and section so filtered searches need no joins.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS chunks (
    id          SERIAL PRIMARY KEY,  -- the chunk_id that answers cite
    section_id  INTEGER NOT NULL REFERENCES sections (id) ON DELETE CASCADE,
    document_id INTEGER NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    ticker      TEXT NOT NULL,
    form        TEXT NOT NULL,
    item        TEXT NOT NULL,
    filed_at    DATE NOT NULL,
    position    INTEGER NOT NULL,  -- order within the section
    text        TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    embedding   vector(384),       -- bge-small-en-v1.5, normalized; NULL until embed.py runs
    -- Full-text index input, kept in sync by Postgres itself.
    tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    UNIQUE (section_id, position)
);
-- HNSW: approximate nearest-neighbour index for vector search (cosine distance).
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw
    ON chunks USING hnsw (embedding vector_cosine_ops);
-- GIN: inverted index for keyword search over tsv.
CREATE INDEX IF NOT EXISTS chunks_tsv_gin ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_ticker_form_filed ON chunks (ticker, form, filed_at);

-- Company news (Finnhub). Sentiment columns stay empty until Phase 3 scores them.
CREATE TABLE IF NOT EXISTS news (
    id              SERIAL PRIMARY KEY,
    finnhub_id      BIGINT NOT NULL,
    ticker          TEXT NOT NULL REFERENCES companies (ticker),
    published_at    TIMESTAMPTZ NOT NULL,
    source          TEXT NOT NULL,
    headline        TEXT NOT NULL,
    summary         TEXT NOT NULL,
    url             TEXT NOT NULL,
    sentiment       TEXT,              -- Phase 3: positive / negative / neutral
    sentiment_score DOUBLE PRECISION,  -- Phase 3: model confidence
    UNIQUE (ticker, finnhub_id)        -- one article can be about several tickers
);
CREATE INDEX IF NOT EXISTS news_ticker_published ON news (ticker, published_at DESC);
"""


def database_url() -> str:
    """Read DATABASE_URL from the environment (.env)."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL in .env (see .env.example).")
    return url


def connect(url: str | None = None) -> psycopg.Connection:
    """Open a connection. Use as `with connect() as conn:` to commit on success."""
    return psycopg.connect(url or database_url())


def init_db(conn: psycopg.Connection) -> None:
    """Create all tables if they don't exist. Safe to run repeatedly."""
    conn.execute(SCHEMA)


if __name__ == "__main__":
    with connect() as conn:
        init_db(conn)
    print("Schema ready.")
