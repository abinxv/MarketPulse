"""Daily prices from Yahoo Finance (via yfinance), saved as one CSV per ticker."""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf

PRICES_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "prices"

COLUMNS = ["date", "open", "high", "low", "close", "adj_close", "volume"]


def normalize_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Rename yfinance's columns to ours and drop rows with no close.

    yfinance gives a Date index and columns Open, High, Low, Close, Adj Close, Volume.
    """
    df = df.reset_index().rename(
        columns={
            "Date": "date",
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Adj Close": "adj_close",
            "Volume": "volume",
        }
    )
    df["date"] = pd.to_datetime(df["date"]).dt.date  # drop time and timezone
    return df[COLUMNS].dropna(subset=["close", "adj_close"]).reset_index(drop=True)


def fetch_prices(ticker: str, start: date, end: date) -> pd.DataFrame:
    """Download daily prices for start..end (both inclusive)."""
    raw = yf.Ticker(ticker).history(
        start=start.isoformat(),
        end=(end + timedelta(days=1)).isoformat(),  # yfinance's end is exclusive
        auto_adjust=False,  # keep both close and adj_close
        actions=False,
    )
    if raw.empty:
        raise ValueError(f"No prices returned for {ticker}")
    return normalize_prices(raw)


def prices_path(ticker: str) -> Path:
    return PRICES_DIR / f"{ticker.upper()}.csv"


def save_prices(ticker: str, start: date, end: date) -> Path:
    """Download prices and write them to data/raw/prices/<TICKER>.csv."""
    path = prices_path(ticker)
    path.parent.mkdir(parents=True, exist_ok=True)
    fetch_prices(ticker, start, end).to_csv(path, index=False)
    return path


def read_prices(path: Path) -> pd.DataFrame:
    """Read a saved prices CSV back (no network)."""
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df[COLUMNS]
