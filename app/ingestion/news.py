"""Company news from Finnhub: download raw JSON per ticker, then parse it.

Needs FINNHUB_API_KEY in .env. Free tier: about one year of history and
60 calls per minute. Fetch and parse are separate, like edgar.py, so parsing
is tested offline and the snapshot keeps Finnhub's raw response.
"""

import json
import os
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

NEWS_URL = "https://finnhub.io/api/v1/company-news"
NEWS_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "news"

MIN_INTERVAL = 1.1  # seconds between calls: under the free tier's 60/minute
WINDOW = timedelta(days=7)  # first request size; busy windows are split further
# One call returns at most ~250 articles (the newest), silently dropping the rest.
# A result this big may be cut off, so the window is split in half and re-asked.
SPLIT_AT = 200
MAX_RETRIES = 3
TIMEOUT = 30

_last_request_at = 0.0


@dataclass(frozen=True)
class NewsItem:
    finnhub_id: int
    ticker: str
    published_at: datetime  # UTC
    source: str
    headline: str
    summary: str
    url: str


def _api_key() -> str:
    key = os.getenv("FINNHUB_API_KEY", "")
    if not key:
        raise RuntimeError("Set FINNHUB_API_KEY in .env (a free key from finnhub.io).")
    return key


def _get_json(params: dict[str, str]) -> list[dict]:
    """One rate-limited Finnhub call, retried on 429 / 5xx.

    The key goes in a header, not the URL, so it never shows up in logs or errors.
    """
    global _last_request_at
    error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        wait = MIN_INTERVAL - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()
        try:
            response = requests.get(
                NEWS_URL,
                params=params,
                headers={"X-Finnhub-Token": _api_key()},
                timeout=TIMEOUT,
            )
        except (requests.ConnectionError, requests.Timeout) as exc:
            error = exc
        else:
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()  # 401/403: bad key; retrying won't help
                return response.json()
            error = requests.HTTPError(f"HTTP {response.status_code}")
        if attempt < MAX_RETRIES:
            time.sleep(2**attempt * 5)  # 10s, then 20s: rate limits reset per minute
    raise RuntimeError(f"Finnhub news for {params['symbol']} failed") from error


def fetch_window(ticker: str, start: date, end: date) -> list[dict]:
    """Raw articles for start..end; splits the window while results look cut off.

    A single day that still hits the cap is kept as is (it can't be split).
    """
    articles = _get_json({"symbol": ticker, "from": start.isoformat(), "to": end.isoformat()})
    if len(articles) < SPLIT_AT or start == end:
        return articles
    middle = start + (end - start) // 2
    return fetch_window(ticker, start, middle) + fetch_window(
        ticker, middle + timedelta(days=1), end
    )


def fetch_news(ticker: str, start: date, end: date) -> list[dict]:
    """All raw articles for start..end (inclusive), in 7-day windows."""
    articles: list[dict] = []
    window_start = start
    while window_start <= end:
        window_end = min(window_start + WINDOW - timedelta(days=1), end)
        articles += fetch_window(ticker, window_start, window_end)
        window_start = window_end + timedelta(days=1)
    return articles


def news_path(ticker: str) -> Path:
    return NEWS_DIR / f"{ticker.upper()}.json"


def save_news(ticker: str, start: date, end: date) -> Path:
    """Download news and write Finnhub's raw articles to data/raw/news/<TICKER>.json."""
    path = news_path(ticker)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fetch_news(ticker, start, end)))
    return path


def parse_news(
    raw: list[dict], ticker: str, start: date | None = None, end: date | None = None
) -> list[NewsItem]:
    """Turn Finnhub articles into NewsItems, newest first (pure function).

    Drops articles with no id or headline, outside start..end (UTC dates),
    and duplicates (windows can overlap at the edges).
    """
    items: dict[int, NewsItem] = {}
    for article in raw:
        headline = (article.get("headline") or "").strip()
        if not article.get("id") or not headline:
            continue
        published = datetime.fromtimestamp(article["datetime"], tz=timezone.utc)
        if (start and published.date() < start) or (end and published.date() > end):
            continue
        items[article["id"]] = NewsItem(
            finnhub_id=int(article["id"]),
            ticker=ticker.upper(),
            published_at=published,
            source=article.get("source") or "",
            headline=headline,
            summary=(article.get("summary") or "").strip(),
            url=article.get("url") or "",
        )
    return sorted(items.values(), key=lambda n: n.published_at, reverse=True)
