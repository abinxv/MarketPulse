"""Turn a filing's raw HTML into clean text split by "Item" section.

10-K:  Item 1, 1A (Risk Factors), 7 (MD&A), 8, ...
10-Q:  items repeat across Part I and Part II, so keys get a part prefix:
       "I-2" (MD&A), "II-1A" (Risk Factors).
8-K:   Item 2.02 (Results of Operations), 5.02 (officer changes), ...
"""

import re
import warnings
from dataclasses import dataclass

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

# Inline-XBRL filings are XHTML (they start with <?xml ...>). The HTML parser
# handles them fine, so silence bs4's warning that suggests an XML parser.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# Line that starts with "Item 1A." / "ITEM 7 -" / "Item 2.02". Group 1 = item
# number, group 2 = rest of the line (usually the title).
ITEM_RE = re.compile(r"^item\s+(\d{1,2}(?:\.\d{2}|[a-c])?)\b\s*[.:\-–—]?\s*(.*)$", re.IGNORECASE)
# Line that is only "PART I" / "Part II" (optionally followed by a dash and a title).
PART_RE = re.compile(r"^part\s+(i{1,2}|iv|iii)\b", re.IGNORECASE)

MAX_HEADING_LEN = 200  # longer lines are body text that happens to start with "Item"
# A bare label ("Item 7") followed by this many DIFFERENT lines is a page header.
# A real label is always followed by its title, so it has only 1-2 distinct.
RUNNING_HEADER_MIN = 3
# A line starting like this continues a sentence, so the line before it was a
# quoted cross-reference ('see "Item 1A. Risk Factors" in ...'), not a heading.
CONTINUATION_RE = re.compile(r'^[\"“”’,.;:)a-z]')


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
    lines: list[str] = []
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line.replace("\xa0", " ")).strip()
        if not line:
            continue
        # "Item" and "5.02." in separate HTML elements: rejoin into one heading line.
        if lines and lines[-1].lower() == "item":
            lines[-1] = f"{lines[-1]} {line}"
        else:
            lines.append(line)
    return "\n".join(lines)


def _is_cross_reference(lines: list[str], i: int) -> bool:
    """True if line i sits inside a sentence ("... see Part I, Item 1 of this report")."""
    next_line = lines[i + 1] if i + 1 < len(lines) else ""
    return "," in lines[i][:12] or bool(CONTINUATION_RE.match(next_line))


def _find_headings(lines: list[str], use_parts: bool) -> list[tuple[int, str, str]]:
    """Return (line_index, item_key, title) for the LAST occurrence of each item.

    Filings mention every item twice: in the table of contents, then in the body.
    The body comes after the TOC, so keeping the last occurrence keeps the body.
    Skipped: cross-references inside sentences, and running page headers.
    """
    followers: dict[str, set[str]] = {}
    for line, next_line in zip(lines, lines[1:]):
        followers.setdefault(line, set()).add(next_line)

    last: dict[str, tuple[int, str]] = {}
    part = "I"  # a 10-Q starts in Part I even if it never prints "PART I"
    for i, line in enumerate(lines):
        if len(line) > MAX_HEADING_LEN or _is_cross_reference(lines, i):
            continue
        part_match = PART_RE.match(line)
        if part_match:
            part = part_match.group(1).upper()
            continue
        item_match = ITEM_RE.match(line)
        if not item_match:
            continue
        title = item_match.group(2).strip()
        if not title and len(followers.get(line, ())) >= RUNNING_HEADER_MIN:
            continue  # bare "Item 7" on top of every page: a running header
        item = item_match.group(1).upper()
        key = f"{part}-{item}" if use_parts else item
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
