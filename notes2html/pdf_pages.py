"""Read a PDF page by page: its text layer, line styles and page selection."""

from __future__ import annotations

import re
from dataclasses import dataclass

MIN_TEXT_CHARS = 40   # a page with less text than this is treated as scanned
MARGIN = 0.12         # top/bottom share of the page where running headers and footers sit
_WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)


@dataclass
class PageText:
    """What a page's text layer holds.

    Attributes:
        has_text: True when the page has a usable text layer (not a scan).
        text: All lines joined with newlines.
        lines: One dict per line: text, size (largest font size), bold, bbox,
            block (PyMuPDF block number).
        height: Page height in points.
    """
    has_text: bool
    text: str
    lines: list[dict]
    height: float = 0.0


def read_text(page) -> PageText:
    """Read a page's text layer line by line, with font size and boldness.

    Args:
        page (fitz.Page): The page to read.

    Returns:
        PageText: Empty with has_text False for a scanned page.
    """
    lines = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            lines.append({
                "text": "".join(s["text"] for s in line["spans"]).strip(),
                "size": max(s["size"] for s in spans),
                "bold": all(s["flags"] & 16 or "bold" in s["font"].lower() for s in spans),
                "bbox": tuple(line["bbox"]),
                "block": block["number"],
            })
    text = "\n".join(line["text"] for line in lines)
    return PageText(len(text.strip()) >= MIN_TEXT_CHARS, text, lines, page.rect.height)


def line_key(text: str) -> str:
    """A line reduced to its letters and digits, for matching it across pages."""
    return re.sub(r"[\W_]+", "", text or "").casefold()


def running_lines(pages: list[PageText]) -> set[str]:
    """Line keys of running headers and footers: lines in the top or bottom margin
    that repeat on at least two pages (e.g. a book title and e-mail on every page)."""
    seen = {}
    for page in pages:
        if not page.has_text or not page.height:
            continue
        keys = set()
        for line in page.lines:
            y0, y1 = line["bbox"][1], line["bbox"][3]
            if (y1 <= page.height * MARGIN or y0 >= page.height * (1 - MARGIN)) and line_key(line["text"]):
                keys.add(line_key(line["text"]))
        for key in keys:
            seen[key] = seen.get(key, 0) + 1
    return {key for key, n in seen.items() if n >= 2}


def words(text: str) -> list[str]:
    """Lower-cased words of three or more letters or digits, for coverage checks."""
    return [w.lower() for w in _WORD.findall(text or "")]


def parse_pages(spec: str | None, page_count: int) -> list[int]:
    """Turn a page selection like "1-3,5" into 0-based page indexes.

    Args:
        spec: 1-based pages and ranges separated by commas; None or "" for all.
        page_count: Number of pages in the PDF.

    Returns:
        list[int]: Sorted, de-duplicated 0-based indexes.

    Raises:
        ValueError: A page is outside 1..page_count or the spec is malformed.
    """
    if not spec:
        return list(range(page_count))
    picked = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        first, _, last = part.partition("-")
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= page_count:
            raise ValueError(f"page range {part!r} is outside 1-{page_count}")
        picked.update(range(start - 1, end))
    return sorted(picked)
