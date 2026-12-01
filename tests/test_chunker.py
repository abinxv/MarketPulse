"""Tests for the chunker. Tokens are counted as words here, so no model is needed."""

from app.ingestion.chunker import chunk_text


def words(text: str) -> int:
    return len(text.split())


def sentence(n: int, tag: str) -> str:
    """A sentence of exactly n words, e.g. 'A1 a a a.'"""
    return " ".join([f"{tag}1"] + ["a"] * (n - 2) + ["end."])


def test_empty_text_gives_no_chunks() -> None:
    assert chunk_text("", count_tokens=words) == []
    assert chunk_text("\n \n", count_tokens=words) == []


def test_short_text_is_one_chunk_with_paragraphs_kept() -> None:
    text = "Item 1A. Risk Factors\nFirst sentence here. Second one."
    chunks = chunk_text(text, max_tokens=50, count_tokens=words)
    assert len(chunks) == 1
    assert chunks[0].text == text
    assert chunks[0].token_count == 9
    assert chunks[0].position == 0


def test_chunks_respect_max_and_overlap() -> None:
    # Ten 10-word sentences; max 30 tokens, overlap 10 = one sentence repeated.
    sentences = [sentence(10, f"S{i}") for i in range(10)]
    chunks = chunk_text(" ".join(sentences), max_tokens=30, overlap_tokens=10, count_tokens=words)

    assert all(c.token_count <= 30 for c in chunks)
    assert [c.position for c in chunks] == list(range(len(chunks)))
    for prev, nxt in zip(chunks, chunks[1:]):
        last_sentence = prev.text.split(". ")[-1]
        assert nxt.text.startswith(last_sentence.rstrip("."))  # overlap carried over
    # Every sentence appears somewhere.
    assert all(any(s in c.text for c in chunks) for s in sentences)


def test_never_cuts_mid_sentence() -> None:
    text = " ".join(sentence(12, f"S{i}") for i in range(6))
    for chunk in chunk_text(text, max_tokens=30, overlap_tokens=0, count_tokens=words):
        assert chunk.text.endswith("end.")


def test_overlap_skipped_when_it_would_not_fit() -> None:
    # 25-word sentences with max 30: tail (25) + next (25) > 30, so no overlap.
    text = " ".join(sentence(25, f"S{i}") for i in range(3))
    chunks = chunk_text(text, max_tokens=30, overlap_tokens=25, count_tokens=words)
    assert len(chunks) == 3
    assert all(c.token_count == 25 for c in chunks)


def test_too_long_sentence_is_split_into_word_runs() -> None:
    text = " ".join(["w"] * 75)  # one 75-word "sentence", no full stop
    chunks = chunk_text(text, max_tokens=30, overlap_tokens=0, count_tokens=words)
    assert [c.token_count for c in chunks] == [30, 30, 15]
    assert " ".join(c.text for c in chunks) == text
