"""Tests for which filings go into the snapshot. No network."""

from datetime import date

from app.ingestion.edgar import merge_pages, parse_filings
from app.ingestion.snapshot import select_filings

# Same shape as https://data.sec.gov/submissions/CIK##########.json (columns, newest first).
SUBMISSIONS = {
    "cik": "320193",
    "name": "Apple Inc.",
    "filings": {
        "recent": {
            "form": ["8-K", "10-K", "10-Q", "8-K", "10-Q", "10-K", "10-K", "8-K"],
            "accessionNumber": [f"0000320193-26-00000{i}" for i in range(8)],
            "primaryDocument": [f"doc{i}.htm" for i in range(8)],
            "filingDate": [
                "2026-12-01",  # after the cutoff
                "2026-10-31",
                "2026-08-01",
                "2026-05-01",
                "2026-05-01",
                "2025-10-31",
                "2024-11-01",
                "2025-06-01",  # 8-K more than a year before the cutoff
            ],
            "reportDate": ["2026-12-01", "2026-09-27", "2026-06-28", "", "2026-03-28",
                           "2025-09-27", "2024-09-28", "2025-06-01"],
        }
    },
}


def test_parse_filings_builds_archive_url_and_dates() -> None:
    first_10k = parse_filings(SUBMISSIONS, "10-K")[0]
    assert first_10k.url == (
        "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/doc1.htm"
    )
    assert first_10k.filed_at == date(2026, 10, 31)
    assert first_10k.report_date == date(2026, 9, 27)


def test_parse_filings_handles_missing_report_date() -> None:
    assert parse_filings(SUBMISSIONS, "8-K")[1].report_date is None


def test_select_filings_respects_cutoff_limits_and_lookback() -> None:
    selected = select_filings([SUBMISSIONS], as_of=date(2026, 11, 27))
    picked = [(f.form, f.filed_at.isoformat()) for f in selected]
    assert picked == [
        ("10-K", "2026-10-31"),  # only the 2 latest 10-Ks
        ("10-K", "2025-10-31"),
        ("10-Q", "2026-08-01"),
        ("10-Q", "2026-05-01"),
        ("8-K", "2026-05-01"),  # 8-K after the cutoff and one too old are excluded
    ]


def test_merge_pages_appends_older_filings_in_order() -> None:
    page = {
        "form": ["10-K"],
        "accessionNumber": ["0000320193-24-000009"],
        "primaryDocument": ["old.htm"],
        "filingDate": ["2024-11-01"],
        "reportDate": ["2024-09-28"],
    }
    merged = merge_pages(SUBMISSIONS, [page])
    assert [f.filed_at.isoformat() for f in parse_filings(merged, "10-K")] == [
        "2026-10-31", "2025-10-31", "2024-11-01", "2024-11-01",
    ]  # fmt: skip
    assert len(SUBMISSIONS["filings"]["recent"]["form"]) == 8  # input not mutated


def test_select_filings_merges_histories_and_keeps_each_ciks_url() -> None:
    old = {
        "cik": "34088",
        "filings": {"recent": {
            "form": ["10-K"], "accessionNumber": ["0000034088-26-000001"],
            "primaryDocument": ["xom.htm"], "filingDate": ["2026-02-18"],
            "reportDate": ["2025-12-31"],
        }},
    }  # fmt: skip
    ten_ks = [f for f in select_filings([SUBMISSIONS, old], date(2026, 11, 27)) if f.form == "10-K"]
    assert [f.filed_at.isoformat() for f in ten_ks] == ["2026-10-31", "2026-02-18"]
    assert "/data/34088/" in ten_ks[1].url  # old filing still uses the old CIK


def test_select_filings_counts_a_filing_listed_under_two_ciks_once() -> None:
    selected = select_filings([SUBMISSIONS, SUBMISSIONS], date(2026, 11, 27))
    assert len(selected) == 5
