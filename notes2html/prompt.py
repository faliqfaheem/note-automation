"""The page prompt and the strict JSON schema the model answers in.

Changing either text changes the cache key, so every page is asked again.
"""

BLOCK_TYPES = ["heading", "paragraph", "list", "table", "equation", "figure", "callout"]
CALLOUT_KINDS = ["none", "definition", "example", "note", "tip", "warning", "exercise"]

PAGE_PROMPT = """\
You are converting one page of study notes into structured content for a web page.

The image shows the page. Red numbered boxes mark regions found by code; use
those numbers only to say which boxes make up a figure.

Return the page's content as blocks, in reading order:
- heading: a title. level 1 = chapter or main title, 2 = section, 3 = subsection, 4 = minor heading.
- paragraph: running text, one block per paragraph.
- list: bullet or numbered items, one string per item. ordered = true for numbered or lettered lists.
- table: rows of cell strings. header_row = true when the first row is a header.
- equation: displayed (stand-alone) maths as LaTeX in `latex`, without $ or \\[ \\] delimiters.
- figure: a diagram, chart, graph, photo or drawing. figure_ids = the numbers of the
  boxes that together cover it. caption = its printed caption or label, else "".
- callout: a boxed or highlighted note. callout_kind = definition, example, note, tip,
  warning or exercise. title = its printed title, else "". text = its body.

Rules:
- Transcribe exactly. Do not summarise, translate, correct or add anything; keep the page's language(s).
- In text, use **bold** and *italic* only where the page does, and \\( ... \\) for inline maths in LaTeX.
- Leave out page numbers, running headers and footers, and watermarks.
- A box that holds only text is not a figure: transcribe its text as blocks. Do not transcribe
  text that is part of a figure (axis labels, labels on a diagram).
- continues_previous_page = true only on a first block that finishes a sentence or paragraph
  begun on the previous page.
- Fields that do not apply to a block: "" for strings, [] for arrays, false for booleans,
  0 for level, "none" for callout_kind.
- If the page cannot be read at all, return no blocks and unreadable = true.
"""

TEXT_LAYER_NOTE = """
The page's text layer follows. Use it for exact spelling and characters; the image
decides structure and reading order.
<<<
{text}
>>>"""

MAX_TEXT_LAYER_CHARS = 15000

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
