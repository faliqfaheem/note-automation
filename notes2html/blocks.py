"""Content blocks: checking the model's answer, the text-layer fallback, joining pages.

A block is a dict with the fields of page_schema.BLOCK_SCHEMA, plus `page`
(1-based) added here. Keys starting with "_" are internal (e.g. `_rect`, a
figure box found without the model) and are never rendered.
"""

from __future__ import annotations

import re
import statistics

from .page_schema import BLOCK_SCHEMA, BLOCK_TYPES, CALLOUT_KINDS

_DEFAULTS = {"string": "", "boolean": False, "integer": 0, "array": []}
_BULLET = re.compile(r"^\s*(?:[•●▪◦■\-–*]|\(?\d{1,2}[.)]|\(?[a-z][.)])\s+")
_NUMBERED = re.compile(r"^\s*\(?(?:\d{1,2}|[a-z])[.)]\s+")


def new_block(type_, **fields) -> dict:
    """A block of `type_` with every schema field present (empty unless given)."""
    block = {name: (list(_DEFAULTS[spec["type"]]) if spec["type"] == "array"
                    else _DEFAULTS[spec["type"]])
             for name, spec in BLOCK_SCHEMA["properties"].items()}
    block["callout_kind"] = "none"
    block.update(type=type_, **fields)
    return block


def check_page(result: dict, page_no: int, box_count: int):
    """Clean one page's model answer and list what is wrong with it.

    Args:
        result (dict): The model's answer ({"blocks": [...], "unreadable": bool}).
        page_no (int): 1-based page number, for messages and the `page` field.
        box_count (int): How many numbered boxes the page image showed.

    Returns:
        tuple[list[dict], list[str]]: Usable blocks, and review lines.
    """
    issues, blocks = [], []
    if result.get("unreadable"):
        issues.append(f"page {page_no}: the model could not read this page")
    for raw in result.get("blocks") or []:
        block = new_block(raw.get("type"))
        block.update({k: v for k, v in raw.items() if k in block})
        block["page"] = page_no
        kind = block["type"]
        if kind not in BLOCK_TYPES:
            issues.append(f"page {page_no}: unknown block type {kind!r} dropped")
            continue
        if block["callout_kind"] not in CALLOUT_KINDS:
            block["callout_kind"] = "note"
        if kind == "heading":
            block["level"] = min(max(int(block["level"] or 2), 1), 4)
        if kind == "figure":
            ids = [i for i in block["figure_ids"] if isinstance(i, int) and 1 <= i <= box_count]
            if len(ids) != len(block["figure_ids"]):
                issues.append(f"page {page_no}: figure names boxes {block['figure_ids']}, "
                              f"page has 1-{box_count}")
            if not ids:
                issues.append(f"page {page_no}: figure {block['caption']!r} has no box - left out")
                continue
            block["figure_ids"] = ids
        if kind in ("paragraph", "heading") and not block["text"].strip():
            continue
        blocks.append(block)
    return blocks, issues


def text_layer_blocks(lines: list[dict], page_no: int) -> list[dict]:
    """Blocks from a page's text layer alone, for a page whose model call failed.

    Font size picks headings (well above the body size; bold short lines are
    level 3), bullet or number prefixes make lists, and the rest is grouped
    into paragraphs by PyMuPDF's text blocks. Each block gets `_y` (its top)
    so figures can be slotted in by position.

    Args:
        lines (list[dict]): pdf_pages.PageText.lines.
        page_no (int): 1-based page number.

    Returns:
        list[dict]: Blocks in reading order.
    """
    if not lines:
        return []
    body = statistics.median(line["size"] for line in lines)
    blocks, current = [], None

    def flush():
        """Close the block being built, if there is one."""
        nonlocal current
        if current:
            blocks.append(current)
        current = None

    for line in lines:
        text, top = line["text"], line["bbox"][1]
        ratio = line["size"] / body if body else 1
        if ratio >= 1.25 or (line["bold"] and len(text) < 80 and ratio >= 1.0
                             and not _BULLET.match(text)):
            flush()
            level = 1 if ratio >= 1.6 else 2 if ratio >= 1.25 else 3
            blocks.append(new_block("heading", level=level, text=text, page=page_no, _y=top))
        elif _BULLET.match(text):
            item = _BULLET.sub("", text, count=1)
            ordered = bool(_NUMBERED.match(text))
            if current and current["type"] == "list" and current["ordered"] == ordered:
                current["items"].append(item)
            else:
                flush()
                current = new_block("list", items=[item], ordered=ordered, page=page_no, _y=top)
            current["_block"] = line["block"]
        elif (current and current["type"] == "list" and current.get("_block") == line["block"]):
            current["items"][-1] += " " + text          # wrapped list item
        elif current and current["type"] == "paragraph" and current["_block"] == line["block"]:
            current["text"] = _join_text(current["text"], text)
        else:
            flush()
            current = new_block("paragraph", text=text, page=page_no, _y=top, _block=line["block"])
    flush()
    return blocks


def _join_text(left: str, right: str) -> str:
    """Join two pieces of a paragraph, mending a word hyphenated across the break."""
    if left.endswith("-") and right[:1].islower():
        return left[:-1] + right
    return f"{left} {right}"


def join_pages(pages: list[list[dict]]) -> list[dict]:
    """Concatenate pages' blocks, joining a paragraph split across a page break."""
    out = []
    for blocks in pages:
        for i, block in enumerate(blocks):
            if (i == 0 and block.get("continues_previous_page") and out
                    and out[-1]["type"] == "paragraph" and block["type"] == "paragraph"):
                out[-1] = dict(out[-1], text=_join_text(out[-1]["text"], block["text"]))
                continue
            out.append(block)
    return out


def block_text(block: dict) -> str:
    """All the words a block shows, for the coverage check."""
    parts = [block.get("text", ""), block.get("title", ""), block.get("caption", ""),
             block.get("latex", ""), *block.get("items", [])]
    parts += [cell for row in block.get("rows", []) for cell in row]
    return " ".join(p for p in parts if p)
