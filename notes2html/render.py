"""Blocks to one HTML page in the AI design (fonts and KaTeX load from a CDN)."""

from __future__ import annotations

import html
import re

from . import diagrams
from .design import Design
from .themes import Theme, get_theme

_INLINE_MATH = re.compile(r"(\\\(.+?\\\))", re.S)
_BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
_ITALIC = re.compile(r"(?<![*\w])\*(?![\s*])(.+?)(?<![\s*])\*(?![*\w])", re.S)
_SLUG = re.compile(r"[^\w]+", re.UNICODE)
_ALL_BOLD = re.compile(r"\*\*[^*]+\*\*")
_DASH = re.compile(r"\s*[-–—•●▪◦](?![-–—])\s*")                        # "-word", "• word"
_OWN_MARKER = re.compile(r"\s*\(?(?:[ivxlc]{1,6}|[a-z]|\d{1,2})[.)]\s", re.I)   # "i. ", "a) ", "1. "
LABEL_MAX = 60        # a line ending in ":" up to this long is a label, not a sentence

KATEX = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist"


def inline(text: str) -> str:
    """Escape text as HTML and apply **bold** / *italic*, leaving \\( maths \\) intact.

    Maths is set aside first and put back last, so bold can span it
    ("**y berubah dengan \\(x\\)**") while a * inside maths is never read as italic.
    """
    maths = []

    def keep(m):
        """Set a maths part aside; it is put back after bold / italic."""
        maths.append(html.escape(m.group(1), quote=False))
        return f"\x00{len(maths) - 1}\x00"

    s = html.escape(_INLINE_MATH.sub(keep, text or ""), quote=False)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    s = _ITALIC.sub(r"<em>\1</em>", s)
    return re.sub("\x00(\\d+)\x00", lambda m: maths[int(m.group(1))], s)


def _slug(text: str, used: set) -> str:
    """A unique id for a heading (letters, digits, hyphens), remembered in `used`."""
    base = _SLUG.sub("-", text.lower()).strip("-")[:60] or "section"
    slug, n = base, 2
    while slug in used:
        slug, n = f"{base}-{n}", n + 1
    used.add(slug)
    return slug


def _has_maths(blocks) -> bool:
    """Whether any block holds maths, so KaTeX loads only when it is needed."""
    return any(b["type"] == "equation" or "\\(" in b.get("text", "")
               or any("\\(" in item for item in b.get("items", []))
               or any("\\(" in cell for row in b.get("rows", []) for cell in row)
               or any("\\(" in s for s in [b.get("question", ""), b.get("answer", ""),
                                           *b.get("steps", []), *b.get("points", [])])
               for b in blocks)


def _is_label(text: str) -> bool:
    """A short line that introduces what follows: all bold, or ending in a colon."""
    text = text.strip()
    return bool(_ALL_BOLD.fullmatch(text)) or (len(text) <= LABEL_MAX and text.endswith(":"))


def render_list(items: list[str], ordered: bool) -> str:
    """A list, without doubling markers the notes already print.

    "-word" loses its dash (the bullet replaces it); "i. word" / "a) word" keeps
    its own marker and gets no bullet or number; a short "Salah:" line inside a
    list is shown as a label.
    """
    out, own_markers = [], False
    for item in items:
        dash = _DASH.match(item)
        if dash:
            out.append(f"<li>{inline(item[dash.end():])}</li>")
        elif _is_label(item):
            out.append(f'<li class="lead">{inline(item)}</li>')
        elif _OWN_MARKER.match(item):
            own_markers = True
            out.append(f'<li class="own">{inline(item)}</li>')
        else:
            out.append(f"<li>{inline(item)}</li>")
    tag = "ol" if ordered and not own_markers else "ul"
    return f"<{tag}>{''.join(out)}</{tag}>"


def render_block(block: dict, heading_tags: dict) -> str:
    """HTML for one block. `heading_tags` maps id(block) to (anchor, h-level) for headings."""
    kind = block["type"]
    if kind == "diagram":
        return diagrams.render_diagram(block, inline)
    if kind == "illustration":
        return diagrams.render_illustration(block, inline)
    if kind == "example":                                  # worked example
        title = f'<p class="ex-title">{inline(block["title"])}</p>' if block["title"] else ""
        question = f'<div class="ex-q">{inline(block["question"])}</div>' if block["question"] else ""
        steps = "".join(f"<li>{inline(s)}</li>" for s in block["steps"])
        steps = f'<ol class="ex-steps">{steps}</ol>' if steps else ""
        answer = (f'<p class="ex-answer">{inline(block["answer"])}</p>'
                  if block["answer"] else "")
        return f'<div class="example">{title}{question}{steps}{answer}</div>'
    if kind == "graph":                                    # drawn by graphs.py
        cap = f"<figcaption>{inline(block['caption'])}</figcaption>" if block["caption"] else ""
        return f'<figure class="graph">{block["svg"]}{cap}</figure>'
    if kind == "heading":
        anchor, level = heading_tags[id(block)]
        return f'<h{level} id="{anchor}">{inline(block["text"])}</h{level}>'
    if kind == "paragraph":
        if _is_label(block["text"]):                        # "**Fizikal**", "Salah:", "1. MAKSUD:"
            return f'<p class="label">{inline(block["text"])}</p>'
        return f"<p>{inline(block['text'])}</p>"
    if kind == "list":
        return render_list(block["items"], block["ordered"])
    if kind == "table":
        rows = block["rows"]
        head = ""
        if block["header_row"] and rows:
            head = "<thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in rows[0]) + "</tr></thead>"
            rows = rows[1:]
        body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows)
        return f'<div class="table-wrap"><table>{head}<tbody>{body}</tbody></table></div>'
    if kind == "equation":
        return f'<div class="equation">\\[{html.escape(block["latex"], quote=False)}\\]</div>'
    if kind == "figure":
        if not block.get("src"):
            return ""
        caption = inline(block["caption"])
        alt = html.escape(re.sub(r"[*\\()]", "", block["caption"]) or "Figure")
        cap = f"<figcaption>{caption}</figcaption>" if caption else ""
        return (f'<figure class="fig"><img src="{html.escape(block["src"])}" alt="{alt}" '
                f'loading="lazy">{cap}</figure>')
    if kind == "callout":
        title = f'<p class="callout-title">{inline(block["title"])}</p>' if block["title"] else ""
        return (f'<aside class="callout callout-{block["callout_kind"]}">{title}'
                f'<p>{inline(block["text"])}</p></aside>')
    return ""


# Structure shared by every design. The design (design.py) sets the variables used
# here and adds the CSS of its menu choices; it never needs different markup.
BASE_CSS = """
*, *::before, *::after { box-sizing:border-box; }
html { scroll-behavior:smooth; }
body { margin:0; background:var(--bg); color:var(--fg); font-family:var(--font-body);
  font-size:var(--size, 17px); line-height:1.7; }
.hero { position:relative; overflow:hidden; background:var(--hero-bg); color:var(--hero-fg);
  padding:48px 16px 40px; text-align:center; border-bottom:1px solid var(--line); }
.hero-inner { position:relative; max-width:860px; margin:0 auto; }
.hero-badge { display:inline-block; font:600 .7rem/1 var(--font-mono); letter-spacing:.14em;
  text-transform:uppercase; color:var(--badge-fg); border:1px solid currentColor;
  padding:.45rem .95rem; border-radius:99px; margin-bottom:1rem; }
.hero h1 { margin:0; font-family:var(--font-title); font-size:clamp(1.9rem, 5vw, 3rem);
  line-height:1.15; color:var(--hero-fg); }
.page { max-width:860px; margin:0 auto; padding:32px 16px 80px; }
.intro { margin-bottom:24px; }
.sec { background:var(--card); border:1px solid var(--line); border-radius:var(--radius, 12px);
  margin:0 0 24px; overflow:hidden; box-shadow:var(--shadow, none); }
.sec-head { display:flex; align-items:center; gap:14px; padding:18px 24px;
  border-bottom:1px solid var(--line); }
.sec-num { font:700 .72rem/1 var(--font-mono); letter-spacing:.12em; color:var(--sec-c);
  background:var(--sec-soft); padding:7px 9px; border-radius:6px; flex-shrink:0; }
.sec-head h2 { margin:0; font-family:var(--font-head); font-size:1.35rem; line-height:1.3;
  color:var(--h2-fg, var(--fg)); }
.sec-body { padding:20px 24px 8px; }
.c1 { --sec-c:var(--c1); --sec-soft:var(--c1-soft); }
.c2 { --sec-c:var(--c2); --sec-soft:var(--c2-soft); }
.c3 { --sec-c:var(--c3); --sec-soft:var(--c3-soft); }
.c4 { --sec-c:var(--c4); --sec-soft:var(--c4-soft); }
h2, h3, h4, h5, h6 { font-family:var(--font-head); line-height:1.3; color:var(--h3-fg, var(--fg));
  margin:1.6em 0 .5em; scroll-margin-top:64px; }
h2 { font-size:1.35rem; } h3 { font-size:1.15rem; } h4 { font-size:1.02rem; } h5, h6 { font-size:.95rem; }
.sec-body > :first-child, .intro > :first-child { margin-top:0; }
p { margin:0 0 1em; }
p.label { margin:1.3em 0 .4em; font-weight:600; color:var(--sec-c, var(--accent)); }
p.label strong { color:inherit; }
strong { font-weight:700; color:var(--strong-fg, inherit); }
ul, ol { margin:0 0 1em; padding-left:1.4em; }
li { margin:.3em 0; }
li::marker { color:var(--sec-c, var(--accent)); }
li.own, li.lead { list-style:none; margin-left:-1.4em; }
li.lead { margin-top:.8em; font-weight:600; color:var(--sec-c, var(--accent)); }
figure.fig { margin:1.5em 0; border:1px solid var(--line); border-radius:10px; overflow:hidden;
  background:#fff; text-align:center; }
figure.fig img { display:block; max-width:100%; height:auto; margin:0 auto; }
figure.ai-fig img { max-height:300px; width:auto; object-fit:contain; }
figure.fig figcaption { font:600 .72rem/1.5 var(--font-mono); letter-spacing:.08em; text-transform:uppercase;
  color:var(--muted); background:var(--bg); border-top:1px solid var(--line); padding:8px 14px;
  text-align:left; }
.table-wrap { overflow-x:auto; margin:1.2em 0; border:1px solid var(--line); border-radius:8px; }
table { width:100%; border-collapse:collapse; font-size:.92em; background:var(--card); }
th, td { padding:8px 12px; text-align:left; vertical-align:top; border-bottom:1px solid var(--line); }
th { background:var(--th-bg); color:var(--th-fg); font-family:var(--font-ui); }
tr:last-child td { border-bottom:none; }
.equation { overflow-x:auto; margin:1.2em 0; padding:12px 16px; background:var(--eq-bg, transparent);
  border-radius:8px; }
.callout { margin:1.2em 0; padding:14px 18px; border:1px solid var(--line);
  border-left:4px solid var(--accent); border-radius:0 10px 10px 0; background:var(--accent-soft); }
.callout p { margin:.3em 0; }
.callout-title { font:800 .75rem/1.4 var(--font-ui); letter-spacing:.1em; text-transform:uppercase;
  color:var(--accent); }
.callout-definition { --accent:var(--c1); --accent-soft:var(--c1-soft); }
.callout-example, .callout-exercise { --accent:var(--c3); --accent-soft:var(--c3-soft); }
.callout-warning { --accent:var(--c2); --accent-soft:var(--c2-soft); }
.callout-tip { --accent:var(--c4); --accent-soft:var(--c4-soft); }
.card { border:1px solid var(--line); border-radius:10px; padding:12px 16px; margin:1em 0;
  background:var(--bg); }
.card > :last-child { margin-bottom:0; }
.grid-2, .grid-3 { display:grid; gap:12px; margin:1em 0; }
.grid-2 { grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); }
.grid-3 { grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); }
.grid-2 > .card, .grid-3 > .card { margin:0; }
.highlight { background:var(--sec-soft, var(--accent-soft)); padding:0 .2em; border-radius:3px; }
.diagram-title { font:800 .78rem/1.4 var(--font-ui); letter-spacing:.08em;
  text-transform:uppercase; color:var(--sec-c, var(--accent)); margin:0 0 .5em; }
.diagram { margin:1.5em 0; padding:16px 18px; border:1px solid var(--line); border-radius:10px;
  background:var(--card); }
.tl { list-style:none; margin:.6em 0 0 6px; padding:0 0 0 18px;
  border-left:2px solid var(--sec-c, var(--accent)); }
.tl li { position:relative; margin:0 0 .9em; }
.tl li::before { content:""; position:absolute; left:-25px; top:.5em; width:12px; height:12px;
  border-radius:50%; background:var(--sec-c, var(--accent)); border:2px solid var(--card); }
.tl-when, .flow-step { display:block; font-weight:700; color:var(--sec-c, var(--accent)); }
.flow { list-style:none; margin:.6em 0 0; padding:0; }
.flow li { position:relative; margin:0; padding:10px 14px; border:1px solid var(--line);
  border-radius:8px; background:var(--sec-soft, var(--accent-soft)); }
.flow li + li { margin-top:28px; }
.flow li + li::before { content:"\\2193"; position:absolute; top:-26px; left:50%;
  transform:translateX(-50%); color:var(--sec-c, var(--accent)); font-weight:700; }
.mm-center { max-width:420px; margin:.4em auto 14px; padding:10px 18px; border-radius:99px;
  text-align:center; font:800 1rem/1.4 var(--font-head); color:var(--card);
  background:var(--sec-c, var(--accent)); }
.mm-branches { display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px; }
.mm-branch { padding:10px 12px; border:1px solid var(--line);
  border-top:3px solid var(--sec-c, var(--accent)); border-radius:8px; background:var(--bg); }
.mm-branch p { margin:0 0 .3em; }
.mm-label { font-weight:700; }
.mm-branch ul { margin:0; }
.example { margin:1.4em 0; border:1px solid var(--line); border-left:4px solid var(--c3);
  border-radius:0 10px 10px 0; background:var(--card); padding:14px 18px; }
.ex-title { margin:0 0 .5em; font:800 .78rem/1.4 var(--font-ui); letter-spacing:.08em;
  text-transform:uppercase; color:var(--c3); }
.ex-q { margin:0 0 .8em; font-weight:600; }
.ex-steps { margin:0 0 .6em; padding-left:1.6em; }
.ex-steps li { margin:.35em 0; }
.ex-steps li::marker { color:var(--c3); font-weight:700; }
.ex-answer { margin:.6em 0 0; padding:8px 12px; border-radius:8px; background:var(--c3-soft);
  font-weight:700; }
figure.graph { margin:1.5em 0; padding:12px; border:1px solid var(--line); border-radius:10px;
  background:var(--card); text-align:center; }
.graph-svg { display:block; width:100%; max-width:560px; height:auto; margin:0 auto; }
.graph-svg .g-grid { stroke:var(--line); stroke-width:1; }
.graph-svg .g-axis { stroke:var(--fg); stroke-width:1.4; }
.graph-svg .g-tick { fill:var(--muted); font:12px var(--font-ui); }
.graph-svg .g-label { fill:var(--fg); font:italic 600 13px var(--font-body); }
.graph-svg .g-curve { fill:none; stroke-width:2.4; }
.graph-svg text { paint-order:stroke; stroke:var(--card); stroke-width:3px; stroke-linejoin:round; }
.graph-svg .g-curve-label { font:600 13px var(--font-ui); }
.graph-svg .g-point { fill:var(--c2); stroke:var(--card); stroke-width:1.5; }
.graph-svg .g-point-label { fill:var(--fg); font:12px var(--font-ui); }
figure.graph figcaption { margin-top:6px; font:italic .9rem/1.5 var(--font-body); color:var(--muted); }
@media (max-width:600px) { .sec-head, .sec-body { padding-left:16px; padding-right:16px; } }
"""


def _norm(text: str) -> str:
    """`text` without * and _ marks or extra spaces, case-folded, for comparing."""
    return " ".join(re.sub(r"[*_]", "", text or "").split()).casefold()


def section_level(blocks) -> int | None:
    """The heading level that starts a section card.

    The shallowest level used at least twice; a level used once at the top is
    the page title (e.g. one "LEFTENAN ADNAN" over "Persoalan" and "Watak").
    """
    levels = [b["level"] for b in blocks if b["type"] == "heading"]
    if not levels:
        return None
    repeated = [lv for lv in set(levels) if levels.count(lv) >= 2]
    return min(repeated) if repeated else min(levels)


def _join(pieces) -> str:
    """The HTML of (block, html) pieces, one per line."""
    return "\n".join(h for _, h in pieces if h)


# A side-by-side card holds only short text: a table, diagram, picture, graph or worked
# example squeezed into a narrow column is cut off or unreadable (seen in a BM note:
# a table cut off, tip boxes and a mind map trapped in the last card).
CARD_WORDS = 90
FULL_WIDTH = ("table", "diagram", "illustration", "figure", "graph", "example", "equation")
ENDS_CARDS = ("callout", "diagram", "illustration", "figure", "graph", "example")


def _words(block) -> int:
    """How many words of text a block has (its text and list items)."""
    text = " ".join([block.get("text", ""), *block.get("items", [])])
    return len(text.split())


def _cards(pieces):
    """(lead, groups, tail) when the section suits side-by-side cards, else None.

    Each subheading starts a card; a callout, diagram, picture, graph or example ends the
    cards - it and everything after it go below them at full width. Every card must be
    short text: no table / picture / example inside and at most CARD_WORDS words.
    """
    lead, groups, tail = [], [], []
    for piece in pieces:
        block = piece[0]
        kind = block["type"] if block is not None else None
        if tail or (groups and kind in ENDS_CARDS):
            tail.append(piece)
        elif kind == "heading":
            groups.append([piece])
        elif groups:
            groups[-1].append(piece)
        else:
            lead.append(piece)
    if len(groups) < 2:
        return None
    for group in groups:
        blocks = [b for b, _ in group if b is not None]
        if any(b["type"] in FULL_WIDTH for b in blocks) or sum(map(_words, blocks)) > CARD_WORDS:
            return None
    return lead, groups, tail


def arrange(pieces, layout: str) -> str:
    """A section body in one of the design's layouts.

    comparison / profiles: short subheading groups become cards side by side (_cards; a
    section whose groups do not suit cards stays full width); focus: the first definition,
    note or formula is made prominent; table-first: the first table moves up to follow the
    intro paragraph. Nothing is dropped - only grouped or moved within the section.
    """
    if layout in ("comparison", "profiles"):
        found = _cards(pieces)
        if found:
            lead, groups, tail = found
            cards = "".join(f'<div class="grp">{_join(g)}</div>' for g in groups)
            return "\n".join(x for x in (_join(lead), f'<div class="grps">{cards}</div>',
                                          _join(tail)) if x)
    if layout == "focus":
        out, done = [], False
        for block, h in pieces:
            if not done and block is not None and (
                    block["type"] == "equation" or (block["type"] == "callout" and
                                                    block["callout_kind"] in ("definition", "note"))):
                h, done = f'<div class="focus-box">{h}</div>', True
            out.append((block, h))
        return _join(out)
    if layout == "table-first":
        tables = [i for i, (b, _) in enumerate(pieces) if b is not None and b["type"] == "table"]
        paras = [i for i, (b, _) in enumerate(pieces) if b is not None and b["type"] == "paragraph"]
        if tables and paras and tables[0] > paras[0] + 1:
            moved = list(pieces)
            table = moved.pop(tables[0])
            moved.insert(paras[0] + 1, table)
            return _join(moved)
    return _join(pieces)


def header_picture(blocks) -> str | None:
    """The note's own picture for the header: the first new or redrawn one (not a restyled
    real person, not a kept flag or map)."""
    return next((b["src"] for b in blocks if b["type"] == "illustration" and b.get("src")
                 and b.get("kind") != "restyle"), None)


def render_document(title: str, blocks: list[dict], theme="default", design=None,
                    cover: str | None = None) -> str:
    """The full HTML page: header, then the blocks in section cards (no contents bar).

    Args:
        title (str): Page title, shown in the header.
        blocks (list[dict]): Content blocks in reading order.
        theme (str | Theme): Subject name (see themes.py) or a Theme: badge and language.
        design (design.Design | None): The checked AI design: stylesheet, fonts, header,
            section style, boxes, density and each section's layout. None = Design().
        cover (str | None): The header's background picture; None = the note's own first
            new or redrawn picture (header_picture).

    Raises:
        ValueError: `theme` names no subject.
    """
    theme = theme if isinstance(theme, Theme) else get_theme(theme)
    design = design or Design()      # the safe default when no AI design is given
    top = section_level(blocks)
    first = next((b for b in blocks if b["type"] == "heading"), None)
    skip = None                      # the title repeated as the first heading: shown once, in the header
    if first is not None and _norm(first["text"]) == _norm(title) and (
            first is blocks[0] or first["level"] < top):
        skip = id(first)

    used, tags = set(), {}
    for block in blocks:
        if block["type"] != "heading" or id(block) == skip:
            continue
        anchor = _slug(block["text"], used)
        tags[id(block)] = (anchor, min(6, 2 + max(0, block["level"] - top)))

    parts, page, n = [], None, 0    # each part: the intro or one section card
    pending = []                     # page markers waiting for the next part's pieces
    for block in blocks:
        if block.get("page") != page:
            page = block.get("page")
            pending.append((None, f"<!-- page {page} -->"))
        if id(block) == skip:
            continue
        if block["type"] == "heading" and block["level"] == top:
            n += 1
            layout = design.layouts.get(n, "standard")
            lay = f" lay-{layout}"
            parts.append({"key": f"s{n:02d}", "pieces": [], "lead": pending, "layout": layout,
                          "open": (f'<section class="sec c{(n - 1) % 4 + 1}{lay}"><div class="sec-head">'
                                   f'<span class="sec-num">{n:02d}</span>'
                                   f'{render_block(block, tags)}</div>'
                                   f'<div class="sec-body">'),
                          "close": "</div></section>"})
            pending = []
            continue
        if not parts:
            parts.append({"key": "intro", "pieces": [], "lead": pending, "layout": "standard",
                          "open": '<div class="intro">', "close": "</div>"})
            pending = []
        parts[-1]["pieces"] += pending + [(block, render_block(block, tags))]
        pending = []
    if parts:
        parts[-1]["pieces"] += pending
    inners = [arrange(p["pieces"], p["layout"]) for p in parts]
    body = ["".join(h + "\n" for _, h in p["lead"]) + f'{p["open"]}\n{inner}\n{p["close"]}'
            for p, inner in zip(parts, inners, strict=True)]

    maths = ""
    if _has_maths(blocks):
        maths = (f'<link rel="stylesheet" href="{KATEX}/katex.min.css">\n'
                 f'<script defer src="{KATEX}/katex.min.js"></script>\n'
                 f'<script defer src="{KATEX}/contrib/auto-render.min.js" onload="renderMathInElement('
                 'document.body,{delimiters:[{left:\'\\\\[\',right:\'\\\\]\',display:true},'
                 '{left:\'\\\\(\',right:\'\\\\)\',display:false}],throwOnError:false})"></script>\n')
    fonts = ('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
             f'<link rel="stylesheet" href="{html.escape(design.fonts_url)}">\n')
    badge = f'<div class="hero-badge">{html.escape(theme.label)}</div>' if theme.label else ""
    css = design.css()
    body_class = f"subject-{theme.name} {design.body_classes}"
    hero_style = ""
    if design.header == "illustrated":
        pic = cover or header_picture(blocks)
        if pic:
            hero_style = f' style="background-image:url(\'{html.escape(pic)}\')"'
    hero = (f'<header class="hero"{hero_style}><div class="hero-inner"><div>{badge}'
            f'<h1>{html.escape(title)}</h1></div></div></header>\n')
    return (f'<!doctype html>\n<html lang="{theme.lang}">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{html.escape(title)}</title>\n{fonts}"
            f"<style>{BASE_CSS}\n{css}</style>\n{maths}</head>\n"
            f'<body class="{body_class}">\n{hero}'
            f'<main class="page">\n' + "\n".join(b for b in body if b) + "\n</main>\n</body>\n</html>\n")
