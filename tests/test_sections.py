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


def test_running_page_header_is_ignored() -> None:
    # "Item 7" printed at the top of every page, followed by different body text.
    html = (
        "<p>Item 7. MD&amp;A</p><p>Intro.</p>"
        "<p>Item 7</p><p>Revenue grew.</p>"
        "<p>Item 7</p><p>Costs fell.</p>"
        "<p>Item 7</p><p>Cash rose.</p>"
        "<p>Item 8. Financial Statements</p><p>Tables.</p>"
    )
    sections = {s.item: s for s in split_sections(html_to_text(html), "10-K")}
    assert sections["7"].title == "MD&A"
    assert "Cash rose." in sections["7"].text


def test_quoted_cross_reference_is_ignored() -> None:
    html = (
        "<p>Item 2. MD&amp;A</p><p>See</p>"
        "<p>Item 1A. Risk Factors</p><p>\" in our annual report.</p>"
        "<p>Margins fell.</p>"
    )
    sections = {s.item: s for s in split_sections(html_to_text(html), "10-K")}
    assert list(sections) == ["2"]
    assert "Margins fell." in sections["2"].text


def test_bare_labels_repeated_in_toc_and_body_are_kept() -> None:
    # Label and title in separate cells, in both the TOC and the body.
    html = (
        "<p>PART I</p><p>Item 2.</p><p>MD&amp;A</p>"
        "<p>PART II</p><p>Item 2.</p><p>Share Repurchases</p>"
        "<p>PART I</p><p>Item 2.</p><p>MD&amp;A</p><p>Sales rose.</p>"
        "<p>PART II</p><p>Item 2.</p><p>Share Repurchases</p><p>None.</p>"
    )
    sections = {s.item: s for s in split_sections(html_to_text(html), "10-Q")}
    assert "Sales rose." in sections["I-2"].text


def test_item_word_split_from_its_number_is_rejoined() -> None:
    html = "<span>Item</span><span>5.02.</span><p>CFO resigned.</p>"
    sections = split_sections(html_to_text(html), "8-K")
    assert [s.item for s in sections] == ["5.02"]


def test_10q_without_part_i_heading_defaults_to_part_i() -> None:
    html = "<p>Item 2. MD&amp;A</p><p>Sales rose.</p><p>Part II</p><p>Item 1A. Risk Factors</p>"
    sections = split_sections(html_to_text(html), "10-Q")
    assert [s.item for s in sections] == ["I-2", "II-1A"]
