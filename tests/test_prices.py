"""Tests for turning yfinance output into our price rows. No network."""

from datetime import date

import pandas as pd

from app.ingestion.prices import COLUMNS, normalize_prices


def test_normalize_prices_renames_and_strips_timezone() -> None:
    raw = pd.DataFrame(
        {
            "Open": [1.0, 2.0],
            "High": [1.5, 2.5],
            "Low": [0.5, 1.5],
            "Close": [1.2, None],  # a row with no close is dropped
            "Adj Close": [1.1, None],
            "Volume": [100, 200],
        },
        index=pd.DatetimeIndex(
            ["2026-11-24", "2026-11-25"], tz="America/New_York", name="Date"
        ),
    )
    df = normalize_prices(raw)
    assert list(df.columns) == COLUMNS
    assert df["date"].tolist() == [date(2026, 11, 24)]
    assert df["adj_close"].tolist() == [1.1]
