"""Split a section's text into overlapping chunks for embedding and search.

Chunks are packed from whole sentences, and paragraph breaks are kept, so a
chunk never stops mid-sentence (unless one sentence alone is too long).
Sizes are in model tokens, not words: bge-small-en-v1.5 reads at most 512
tokens and silently ignores the rest, so every chunk must fit.

Pure logic, no database. load.py stores the chunks; embed.py embeds them.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
MAX_TOKENS = 450  # under the model's 512, leaving room for a short header (embed.py)
OVERLAP_TOKENS = 60  # tail of the previous chunk repeated at the start of the next

# Sentence end: . ! or ? then whitespace then something that can start a sentence.
# Simple on purpose; abbreviations like "U.S. Government" can cause a split.
SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[\"“(\[A-Z0-9])")

TokenCounter = Callable[[str], int]


@dataclass(frozen=True)
class Chunk:
    position: int  # order within the section
    text: str
    token_count: int


@dataclass(frozen=True)
class _Unit:
    """A sentence (or a run of words, for a sentence that's too long)."""

    text: str
    tokens: int
    new_paragraph: bool  # first unit of a paragraph: joined with a newline


@lru_cache(maxsize=1)
def bge_token_counter() -> TokenCounter:
    """Count tokens exactly as the embedding model will see them."""
    from transformers import AutoTokenizer  # heavy import, only when needed

    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL)
    tokenizer.model_max_length = 10**9  # we only count, so silence "sequence too long"
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False))


def _split_paragraph(paragraph: str, max_tokens: int, count: TokenCounter) -> list[tuple[str, int]]:
    """Split a paragraph into sentences; split a too-long sentence into runs of words."""
    pieces: list[tuple[str, int]] = []
    for sentence in SENTENCE_END_RE.split(paragraph):
        n = count(sentence)
        if n <= max_tokens:
            pieces.append((sentence, n))
            continue
        run: list[str] = []
        run_tokens = 0
        for word in sentence.split():
            word_tokens = count(word)
            if run and run_tokens + word_tokens > max_tokens:
                pieces.append((" ".join(run), run_tokens))
                run, run_tokens = [], 0
            run.append(word)
            run_tokens += word_tokens
        if run:
            pieces.append((" ".join(run), run_tokens))
    return pieces


def _tail(units: list[_Unit], overlap_tokens: int) -> list[_Unit]:
    """The last whole units of a chunk that fit in overlap_tokens."""
    tail: list[_Unit] = []
    total = 0
    for unit in reversed(units):
        if total + unit.tokens > overlap_tokens:
            break
        tail.insert(0, unit)
        total += unit.tokens
    return tail


def _join(units: list[_Unit]) -> str:
    text = units[0].text
    for unit in units[1:]:
        text += ("\n" if unit.new_paragraph else " ") + unit.text
    return text


def chunk_text(
    text: str,
    max_tokens: int = MAX_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
    count_tokens: TokenCounter | None = None,
) -> list[Chunk]:
    """Pack sentences greedily into chunks of at most max_tokens.

    Each new chunk starts with the previous chunk's last sentences (up to
    overlap_tokens), so a fact that straddles a boundary is whole in one chunk.
    Token counts are summed per sentence. That is exact for BERT-style
    tokenizers, which split on whitespace before splitting words into pieces.
    """
    count = count_tokens or bge_token_counter()
    units = [
        _Unit(piece, n, new_paragraph=(k == 0))
        for paragraph in text.split("\n")
        if paragraph.strip()
        for k, (piece, n) in enumerate(_split_paragraph(paragraph.strip(), max_tokens, count))
    ]

    groups: list[list[_Unit]] = []
    current: list[_Unit] = []
    current_tokens = 0
    for unit in units:
        if current and current_tokens + unit.tokens > max_tokens:
            groups.append(current)
            current = _tail(current, overlap_tokens)
            current_tokens = sum(u.tokens for u in current)
            if current_tokens + unit.tokens > max_tokens:  # no room for the overlap
                current, current_tokens = [], 0
        current.append(unit)
        current_tokens += unit.tokens
    if current:
        groups.append(current)

    return [
        Chunk(position=i, text=_join(g), token_count=sum(u.tokens for u in g))
        for i, g in enumerate(groups)
    ]
