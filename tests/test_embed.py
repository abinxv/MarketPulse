"""Tests for the embedding step, with a fake encoder (no model download)."""

from pathlib import Path

import numpy as np
import psycopg

from app.ingestion.embed import Encoder, embed_missing, embedding_input
from app.ingestion.load import load_snapshot
from tests.test_load import make_snapshot, words


def fake_encoder(calls: list[list[str]]) -> Encoder:
    """Returns the same unit vector for every text and records each batch."""

    def encode(texts: list[str]) -> np.ndarray:
        calls.append(texts)
        return np.full((len(texts), 384), 1 / np.sqrt(384), dtype=np.float32)

    return encode


def test_embedding_input_has_source_header() -> None:
    text = embedding_input("Apple Inc.", "AAPL", "10-K", "1A", "Risk Factors", "Body.")
    assert text == "Apple Inc. (AAPL) 10-K, Item 1A: Risk Factors\nBody."


def test_embedding_input_trims_long_titles() -> None:
    text = embedding_input("Apple Inc.", "AAPL", "10-K", "1A", "x" * 500, "Body.")
    assert len(text.split("\n")[0]) < 140


def test_embed_missing_fills_only_empty_vectors(db: psycopg.Connection, tmp_path: Path) -> None:
    load_snapshot(db, make_snapshot(tmp_path), root=tmp_path, count_tokens=words)
    calls: list[list[str]] = []

    assert embed_missing(db, encode=fake_encoder(calls), batch_size=1) == 2
    assert len(calls) == 2  # one call per batch
    assert calls[0][0].startswith("Apple Inc. (AAPL) 10-K, Item 1A: Risk Factors\n")
    nulls = db.execute("SELECT count(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]
    assert nulls == 0

    # Second run: nothing to do, and the encoder (the slow model) is never called.
    assert embed_missing(db, encode=fake_encoder(calls)) == 0
    assert len(calls) == 2

    # Stored vectors are unit length, so cosine distance to itself is 0.
    dist = db.execute("SELECT embedding <=> embedding FROM chunks LIMIT 1").fetchone()[0]
    assert abs(dist) < 1e-6
