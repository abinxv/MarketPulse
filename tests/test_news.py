"""Tests for parsing Finnhub news. No network."""

from datetime import date, datetime, timezone

import pytest

from app.ingestion import news
from app.ingestion.news import parse_news

# 2026-11-20 14:30 UTC and 2026-11-25 09:00 UTC as unix timestamps.
NOV_20 = int(datetime(2026, 11, 20, 14, 30, tzinfo=timezone.utc).timestamp())
NOV_25 = int(datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc).timestamp())


def article(id_: int, ts: int, headline: str = "Apple ships a thing") -> dict:
    return {
        "category": "company", "datetime": ts, "headline": headline, "id": id_,
        "image": "", "related": "AAPL", "source": "Reuters",
        "summary": "  Summary text. ", "url": "https://example.com/a",
    }  # fmt: skip


def test_parse_converts_fields_and_sorts_newest_first() -> None:
    items = parse_news([article(1, NOV_20), article(2, NOV_25)], "aapl")
    assert [i.finnhub_id for i in items] == [2, 1]
    first = items[0]
    assert first.ticker == "AAPL"
    assert first.published_at == datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
    assert first.summary == "Summary text."
    assert first.source == "Reuters"


def test_parse_drops_duplicates_and_empty_headlines() -> None:
    raw = [article(1, NOV_20), article(1, NOV_20), article(2, NOV_25, headline="  ")]
    assert [i.finnhub_id for i in parse_news(raw, "AAPL")] == [1]


def test_parse_keeps_only_the_date_window() -> None:
    raw = [article(1, NOV_20), article(2, NOV_25)]
    items = parse_news(raw, "AAPL", start=date(2026, 11, 21), end=date(2026, 11, 30))
    assert [i.finnhub_id for i in items] == [2]


def test_parse_tolerates_missing_optional_fields() -> None:
    raw = [{"id": 7, "datetime": NOV_20, "headline": "Only a headline"}]
    (item,) = parse_news(raw, "AAPL")
    assert (item.summary, item.source, item.url) == ("", "", "")


def test_fetch_splits_windows_that_hit_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fake API with 100 articles per day, capped at 250 per call like Finnhub."""
    calls: list[tuple[str, str]] = []

    def fake_get_json(params: dict[str, str]) -> list[dict]:
        calls.append((params["from"], params["to"]))
        days = (date.fromisoformat(params["to"]) - date.fromisoformat(params["from"])).days + 1
        return [{"id": i} for i in range(min(days * 100, 250))]

    monkeypatch.setattr(news, "_get_json", fake_get_json)
    articles = news.fetch_news("AAPL", date(2026, 11, 1), date(2026, 11, 4))

    assert len(articles) == 400  # all 4 days x 100, nothing lost to the cap
    assert calls[0] == ("2026-11-01", "2026-11-04")  # capped, so split...
    assert ("2026-11-01", "2026-11-02") in calls  # ...into 2-day halves (200: split again)
    assert ("2026-11-04", "2026-11-04") in calls  # down to single days
