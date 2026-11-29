"""Download a frozen snapshot of filings and prices into data/raw/.

This is the ONLY step that touches the network. Everything downstream
(cleaning, section splitting, loading the DB) reads the snapshot from disk,
so results are reproducible. Going live later = re-running this on a schedule.

Run: python -m app.ingestion.snapshot
"""

import json
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app.ingestion import edgar, prices

# 20 large companies across sectors: tech, finance, health, energy, consumer, industrial.
TICKERS = [
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "INTC",
    "JPM", "BAC", "GS",
    "JNJ", "PFE", "UNH",
    "XOM", "CVX",
    "WMT", "KO", "DIS",
    "BA",
]  # fmt: skip
BENCHMARK = "SPY"  # S&P 500 ETF: "the market", for return-vs-market later

AS_OF = date(2026, 11, 27)  # snapshot cutoff: nothing filed or traded after this
KEEP_LATEST = {"10-K": 2, "10-Q": 4}  # 2 annual reports to compare year over year
EIGHT_K_LOOKBACK = timedelta(days=365)  # 8-Ks are events: keep the last year's
PRICES_START = date(2024, 1, 1)  # covers every kept filing with room before it

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = REPO_ROOT / "data" / "raw" / "manifest.json"


def select_filings(submissions: dict, as_of: date) -> list[edgar.Filing]:
    """Pick which filings go in the snapshot (pure function, testable offline)."""
    selected: list[edgar.Filing] = []
    for form, keep in KEEP_LATEST.items():
        filings = [f for f in edgar.parse_filings(submissions, form) if f.filed_at <= as_of]
        selected += filings[:keep]  # newest first
    selected += [
        f
        for f in edgar.parse_filings(submissions, "8-K")
        if as_of - EIGHT_K_LOOKBACK <= f.filed_at <= as_of
    ]
    return selected


def _filing_record(ticker: str, filing: edgar.Filing, path: Path) -> dict:
    record = asdict(filing)
    record["filed_at"] = filing.filed_at.isoformat()
    record["report_date"] = filing.report_date.isoformat() if filing.report_date else None
    record["ticker"] = ticker
    record["path"] = str(path.relative_to(REPO_ROOT))
    return record


def build_snapshot() -> dict:
    """Download everything and return the manifest (also written to disk)."""
    ticker_map = edgar.fetch_ticker_map()
    companies, filings = [], []

    for ticker in TICKERS:
        cik = edgar.ticker_to_cik(ticker, ticker_map)
        submissions = edgar.fetch_submissions(cik)
        companies.append({"ticker": ticker, "cik": cik, "name": submissions["name"]})

        selected = select_filings(submissions, AS_OF)
        for filing in selected:
            path = edgar.download_filing(ticker, filing)
            filings.append(_filing_record(ticker, filing, path))
        print(f"{ticker}: {len(selected)} filings")

    price_files = []
    for ticker in TICKERS + [BENCHMARK]:
        path = prices.save_prices(ticker, PRICES_START, AS_OF)
        price_files.append({"ticker": ticker, "path": str(path.relative_to(REPO_ROOT))})
    print(f"Prices: {len(price_files)} tickers")

    manifest = {
        "as_of": AS_OF.isoformat(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "companies": companies,
        "filings": filings,
        "prices": price_files,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    m = build_snapshot()
    print(f"Snapshot as of {m['as_of']}: {len(m['filings'])} filings -> {MANIFEST_PATH}")
