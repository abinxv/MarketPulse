"""Embed chunks that don't have an embedding yet, with bge-small-en-v1.5.

Idempotent and resumable: only chunks with embedding IS NULL are read, and
each batch is committed, so an interrupted run picks up where it stopped.
Runs after load: python -m app.ingestion.embed

Search queries (Phase 4) must be embedded with bge's query instruction
("Represent this sentence for searching relevant passages: "); passages,
like these chunks, are embedded without it.
"""

from collections.abc import Callable

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from app.db import connect, init_db
from app.ingestion.chunker import EMBEDDING_MODEL

BATCH_SIZE = 256  # chunks read and written per round trip
MAX_TITLE_CHARS = 80  # keeps the header short so header + chunk fit in 512 tokens

Encoder = Callable[[list[str]], np.ndarray]  # texts -> (n, 384) normalized vectors


def embedding_input(name: str, ticker: str, form: str, item: str, title: str, text: str) -> str:
    """What the model reads: a short header naming the source, then the chunk.

    A chunk like "Revenue fell 5%" means little alone; the header tells the
    model whose filing and which section it came from. Only the embedding
    sees the header; the stored text (and the full-text index) is the chunk itself.
    """
    return f"{name} ({ticker}) {form}, Item {item}: {title[:MAX_TITLE_CHARS]}\n{text}"


def bge_encoder() -> Encoder:
    """Load the model once (downloaded on first use, ~130 MB) and return an encoder."""
    from sentence_transformers import SentenceTransformer  # heavy import, only when needed

    model = SentenceTransformer(EMBEDDING_MODEL)
    # normalize_embeddings: unit-length vectors, so cosine similarity = dot product.
    return lambda texts: model.encode(texts, batch_size=32, normalize_embeddings=True)


def embed_missing(
    conn: psycopg.Connection, encode: Encoder | None = None, batch_size: int = BATCH_SIZE
) -> int:
    """Embed every chunk with no embedding; return how many were embedded."""
    register_vector(conn)  # lets psycopg send numpy arrays as pgvector values
    todo = conn.execute("SELECT count(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]
    if todo == 0:
        return 0
    encode = encode or bge_encoder()

    done = 0
    while True:
        rows = conn.execute(
            """SELECT ch.id, co.name, ch.ticker, ch.form, ch.item, s.title, ch.text
               FROM chunks ch
               JOIN sections s ON s.id = ch.section_id
               JOIN companies co ON co.ticker = ch.ticker
               WHERE ch.embedding IS NULL
               ORDER BY ch.id
               LIMIT %s""",
            (batch_size,),
        ).fetchall()
        if not rows:
            return done
        vectors = encode([embedding_input(*row[1:]) for row in rows])
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE chunks SET embedding = %s WHERE id = %s",
                [(vector, row[0]) for vector, row in zip(vectors, rows)],
            )
        conn.commit()  # keep progress if the run is interrupted
        done += len(rows)
        print(f"Embedded {done}/{todo} chunks")


if __name__ == "__main__":
    with connect() as conn:
        init_db(conn)
        print(f"Done: {embed_missing(conn)} chunks embedded.")
