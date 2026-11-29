"""Turn a filing's raw HTML into clean text split by "Item" section.

10-K:  Item 1, 1A (Risk Factors), 7 (MD&A), 8, ...
10-Q:  items repeat across Part I and Part II, so keys get a part prefix:
       "I-2" (MD&A), "II-1A" (Risk Factors).
8-K:   Item 2.02 (Results of Operations), 5.02 (officer changes), ...
"""

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

# Line that starts with "Item 1A." / "ITEM 7 -" / "Item 2.02". Group 1 = item
# number, group 2 = rest of the line (usually the title).
ITEM_RE = re.compile(r"^item\s+(\d{1,2}(?:\.\d{2}|[a-c])?)\b\s*[.:\-–—]?\s*(.*)$", re.IGNORECASE)
# Line that is only "PART I" / "Part II" (optionally followed by a dash and a title).
PART_RE = re.compile(r"^part\s+(i{1,2}|iv|iii)\b", re.IGNORECASE)

MAX_HEADING_LEN = 200  # longer lines are body text that happens to start with "Item"


@dataclass(frozen=True)
class Section:
    item: str
    title: str
    position: int
    text: str


def html_to_text(html: str | bytes) -> str:
    """Strip HTML to plain text, one block per line.

    Removes scripts, styles and the hidden inline-XBRL header (machine-readable
    tags SEC embeds in filings; invisible in a browser but full of noise).
    """
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "ix:header"]):
        tag.decompose()

    text = soup.get_text("\n")
    lines = []
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line.replace("\xa0", " ")).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _find_headings(lines: list[str], use_parts: bool) -> list[tuple[int, str, str]]:
    """Return (line_index, item_key, title) for the LAST occurrence of each item.

    Filings mention every item twice: in the table of contents, then in the body.
    The body comes after the TOC, so keeping the last occurrence keeps the body.
    """
    last: dict[str, tuple[int, str]] = {}
    part = ""
    for i, line in enumerate(lines):
        if len(line) > MAX_HEADING_LEN:
            continue
        part_match = PART_RE.match(line)
        if part_match:
            part = part_match.group(1).upper()
            continue
        item_match = ITEM_RE.match(line)
        if not item_match:
            continue
        item = item_match.group(1).upper()
        key = f"{part}-{item}" if use_parts and part else item
        title = item_match.group(2).strip()
        # Title on its own line (common when heading is split across table cells).
        if not title and i + 1 < len(lines) and len(lines[i + 1]) <= MAX_HEADING_LEN:
            title = lines[i + 1]
        last[key] = (i, title)

    return sorted((i, key, title) for key, (i, title) in last.items())


def split_sections(text: str, form: str) -> list[Section]:
    """Split clean filing text into sections, each running to the next heading."""
    lines = text.split("\n")
    headings = _find_headings(lines, use_parts=form.startswith("10-Q"))

    sections = []
    for pos, (start, key, title) in enumerate(headings):
        end = headings[pos + 1][0] if pos + 1 < len(headings) else len(lines)
        body = "\n".join(lines[start:end])
        sections.append(Section(item=key, title=title, position=pos, text=body))
    return sections
