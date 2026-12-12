"""The strict JSON schema a page is read into, and the prompt builder for one page.

The prompt text is prompts.PAGE_PROMPT. Changing it or the schema changes the cache key,
so every page is asked again.
"""

from .config import MAX_TEXT_LAYER_CHARS
from .prompts import PAGE_PROMPT, TEXT_LAYER_NOTE

BLOCK_TYPES = ["heading", "paragraph", "list", "table", "equation", "figure", "callout"]
CALLOUT_KINDS = ["none", "definition", "example", "note", "tip", "warning", "exercise"]

_STR = {"type": "string"}
_BOOL = {"type": "boolean"}

BLOCK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "type": {"type": "string", "enum": BLOCK_TYPES},
        "level": {"type": "integer"},
        "text": _STR,
        "items": {"type": "array", "items": _STR},
        "ordered": _BOOL,
        "rows": {"type": "array", "items": {"type": "array", "items": _STR}},
        "header_row": _BOOL,
        "latex": _STR,
        "figure_ids": {"type": "array", "items": {"type": "integer"}},
        "caption": _STR,
        "callout_kind": {"type": "string", "enum": CALLOUT_KINDS},
        "title": _STR,
        "continues_previous_page": _BOOL,
    },
}
BLOCK_SCHEMA["required"] = list(BLOCK_SCHEMA["properties"])

PAGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "blocks": {"type": "array", "items": BLOCK_SCHEMA},
        "unreadable": _BOOL,
    },
    "required": ["blocks", "unreadable"],
}


def page_prompt(text_layer: str = "") -> str:
    """The prompt for one page, with its text layer appended when it has one."""
    if not text_layer.strip():
        return PAGE_PROMPT
    return PAGE_PROMPT + TEXT_LAYER_NOTE.format(text=text_layer[:MAX_TEXT_LAYER_CHARS])
