"""Tests for HTML cleaning and section splitting, on small hand-written filings."""

from app.ingestion.sections import html_to_text, split_sections

TEN_K = """
<html><body>
<ix:header><div style="display:none">dei:EntityCentralIndexKey 0000320193</div></ix:header>
<p>TABLE OF CONTENTS</p>
<table>
  <tr><td>Item 1.</td><td>Business</td><td>1</td></tr>
  <tr><td>Item 1A.</td><td>Risk Factors</td><td>5</td></tr>
  <tr><td>Item 7.</td><td>Management's Discussion and Analysis</td><td>20</td></tr>
</table>
<div><b>Item 1. Business</b></div>
<p>We make phones.</p>
<div><b>Item 1A.</b></div><div><b>Risk Factors</b></div>
<p>Supply chain risk. See Item 7 for more detail.</p>
<div>ITEM 7. MANAGEMENT&#8217;S DISCUSSION AND ANALYSIS</div>
<p>Revenue&nbsp;grew.</p>
</body></html>
"""

TEN_Q = """
<p>PART I — FINANCIAL INFORMATION</p><p>Item 2. MD&amp;A</p>
<p>PART II — OTHER INFORMATION</p><p>Item 1A. Risk Factors</p>
<p>PART I — FINANCIAL INFORMATION</p>
<p>Item 1. Financial Statements</p><p>Balance sheet.</p>
<p>Item 2. Management's Discussion and Analysis</p><p>Margins fell.</p>
<p>PART II — OTHER INFORMATION</p>
<p>Item 1. Legal Proceedings</p><p>None.</p>
<p>Item 1A. Risk Factors</p><p>No material changes.</p>
"""

EIGHT_K = """
<p>Item 2.02 Results of Operations and Financial Condition.</p><p>Earnings released.</p>
<p>Item 9.01 Financial Statements and Exhibits.</p><p>Exhibit 99.1</p>
"""


def test_html_to_text_drops_hidden_xbrl_and_normalizes_spaces() -> None:
    text = html_to_text(TEN_K)
    assert "EntityCentralIndexKey" not in text
    assert "Revenue grew." in text  # &nbsp; became a normal space


def test_10k_keeps_body_not_table_of_contents() -> None:
    sections = {s.item: s for s in split_sections(html_to_text(TEN_K), "10-K")}
    assert list(sections) == ["1", "1A", "7"]
    assert "We make phones." in sections["1"].text
    assert "Supply chain risk." in sections["1A"].text
    assert "Revenue grew." in sections["7"].text


def test_heading_split_across_lines_gets_title_from_next_line() -> None:
    sections = {s.item: s for s in split_sections(html_to_text(TEN_K), "10-K")}
    assert sections["1A"].title == "Risk Factors"


def test_mid_sentence_item_reference_is_not_a_heading() -> None:
    sections = {s.item: s for s in split_sections(html_to_text(TEN_K), "10-K")}
    assert "See Item 7 for more detail." in sections["1A"].text


def test_10q_items_are_prefixed_with_part() -> None:
    sections = {s.item: s for s in split_sections(html_to_text(TEN_Q), "10-Q")}
    assert list(sections) == ["I-1", "I-2", "II-1", "II-1A"]
    assert "Margins fell." in sections["I-2"].text
    assert "No material changes." in sections["II-1A"].text


def test_8k_items_use_decimal_numbers() -> None:
    sections = split_sections(html_to_text(EIGHT_K), "8-K")
    assert [s.item for s in sections] == ["2.02", "9.01"]
    assert [s.position for s in sections] == [0, 1]


def test_no_headings_gives_no_sections() -> None:
    assert split_sections(html_to_text("<p>Just a cover page.</p>"), "8-K") == []
