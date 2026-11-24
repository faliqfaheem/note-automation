"""Automatic checks on the finished note: things that look wrong to a reader.

Each check is a rule taken from problems seen on real notes (or likely ones).
They only report - one review line each, in review.txt - and never change the
page. No model calls. A flag can be a false alarm: it means "look here".
"""

from __future__ import annotations

import re

from .blocks import block_text

MIN_DUPLICATE_CHARS = 30    # shorter repeats ("Salah:", "Contoh") are normal


def _short(text: str, n: int = 50) -> str:
    """`text` on one line without bold marks, cut to `n` characters for a review line."""
    text = " ".join((text or "").replace("*", "").split())
    return text if len(text) <= n else text[: n - 3] + "..."      # ASCII: Windows consoles


def _key(text: str) -> str:
    """`text` without bold / italic marks or extra spaces, case-folded, for comparing."""
    return " ".join(re.sub(r"[*_]", "", text or "").split()).casefold()


# --- structure ----------------------------------------------------------------------

def check_heading_levels(blocks):
    """A heading that skips a level (main title straight to a sub-sub-heading)."""
    out, prev = [], None
    for b in blocks:
        if b["type"] != "heading":
            continue
        if prev is not None and b["level"] > prev + 1:
            out.append(f"page {b['page']}: heading \"{_short(b['text'])}\" jumps from level "
                       f"{prev} to {b['level']} - its level may be wrong")
        prev = b["level"]
    return out


def check_empty_sections(blocks):
    """A heading with nothing under it before the next heading of the same or higher rank."""
    out = []
    for i, b in enumerate(blocks):
        if b["type"] != "heading" or i == 0:
            continue                      # the first heading is usually the page title
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if nxt is None or (nxt["type"] == "heading" and nxt["level"] <= b["level"]):
            out.append(f"page {b['page']}: heading \"{_short(b['text'])}\" has no content "
                       "under it - content may be missing or moved")
    return out


def check_duplicates(blocks):
    """The same paragraph or list item twice (the model repeating content)."""
    seen, out = {}, []
    for b in blocks:
        texts = b["items"] if b["type"] == "list" else [b.get("text", "")]
        for t in texts:
            k = _key(t)
            if len(k) < MIN_DUPLICATE_CHARS:
                continue
            if k in seen:
                out.append(f"page {b['page']}: \"{_short(t)}\" repeats text from page "
                           f"{seen[k]} - check it is not duplicated")
            else:
                seen[k] = b["page"]
    return out


# --- content -------------------------------------------------------------------------

def check_tables(blocks):
    """Tables whose rows have different numbers of cells (probably misread)."""
    out = []
    for b in blocks:
        if b["type"] == "table" and b["rows"]:
            widths = {len(r) for r in b["rows"]}
            if len(widths) > 1:
                out.append(f"page {b['page']}: table rows have {min(widths)} to {max(widths)} "
                           "cells - check the table was read correctly")
    return out


def _latex_problem(tex: str) -> str | None:
    """What is wrong with a LaTeX formula, or None if nothing was found."""
    depth = 0
    for ch in re.sub(r"\\[{}]", "", tex):
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            return "a '}' without '{'"
    if depth:
        return "unbalanced { }"
    if len(re.findall(r"\\left\b", tex)) != len(re.findall(r"\\right\b", tex)):
        return "\\left without \\right"
    if re.findall(r"\\begin\{(\w+\*?)\}", tex) != re.findall(r"\\end\{(\w+\*?)\}", tex)[::-1]:
        return "\\begin / \\end do not match"
    return None


def check_latex(blocks):
    """Maths that KaTeX will not draw (broken braces, unmatched \\left, open \\( )."""
    out = []
    for b in blocks:
        if b["type"] == "equation":
            sources = [b["latex"]]
        else:
            text = block_text(b)
            if text.count("\\(") != text.count("\\)"):
                out.append(f"page {b['page']}: inline maths \\( \\) not closed in "
                           f"\"{_short(text)}\"")
                continue
            sources = re.findall(r"\\\((.+?)\\\)", text, re.S)
        for tex in sources:
            problem = _latex_problem(tex)
            if problem:
                out.append(f"page {b['page']}: maths \"{_short(tex)}\" has {problem} - "
                           "it will not display")
    return out
