"""Shared fixture for tests that need Postgres.

Needs a throwaway database: set TEST_DATABASE_URL (its tables are dropped).
Tests using `db` are skipped when it isn't set, so `pytest` works without Postgres.
"""

import os
from collections.abc import Iterator

import psycopg
import pytest

TEST_DB = os.getenv("TEST_DATABASE_URL")
TABLES = "news, chunks, sections, documents, prices, companies"


@pytest.fixture
def db() -> Iterator[psycopg.Connection]:
    if not TEST_DB:
        pytest.skip("TEST_DATABASE_URL not set")
    with psycopg.connect(TEST_DB) as conn:
        conn.execute(f"DROP TABLE IF EXISTS {TABLES} CASCADE")
        conn.commit()
        yield conn
        conn.rollback()
