"""The AI design: the model designs the page's look for the topic; code checks and builds it.

The model never writes CSS or HTML. It answers one small question (DESIGN_SCHEMA):
which section style, box style, density and font pair from
fixed menus, a colour palette, and a layout for each section. Code then

- keeps only menu values (anything else falls back to the default for that item),
- accepts only fonts from FONT_PAIRS (Google Fonts),
- checks every colour that carries text against its background with the WCAG
  contrast ratio, and darkens or lightens a failing colour until it passes,
- builds the stylesheet from fixed CSS for each menu choice.

So every design is readable and the page structure (header, sections,
examples, graphs, pictures) is always the one render.py builds.
There is no contents / navigation bar (the user's choice); if the design call fails,
the safe default Design() is used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Every note has the illustrated header - a picture behind the badge and title (user's choice);
# never a section list. The model does not choose it.
HEADER = "illustrated"
SECTION_STYLES = ("cards", "timeline", "numbered", "tabs", "plain")
BOXES = ("rounded-soft", "square-line", "bold-edge")
DENSITIES = ("airy", "compact")
LAYOUTS = ("standard", "comparison", "profiles", "process", "focus", "table-first")

_GF = "https://fonts.googleapis.com/css2?family="
_MONO = "&family=JetBrains+Mono:wght@400;600&display=swap"
# name -> (heading font, body font, Google Fonts URL); mono is JetBrains Mono for all
FONT_PAIRS = {
    "classic": ("'Merriweather', serif", "'Nunito', sans-serif",
                _GF + "Merriweather:wght@400;700&family=Nunito:ital,wght@0,400;0,600;0,800;1,400" + _MONO),
    "technical": ("'Outfit', sans-serif", "'Outfit', sans-serif",
                  _GF + "Outfit:wght@300;400;600;700;800" + _MONO),
    "elegant": ("'Playfair Display', serif", "'Source Serif 4', serif",
                _GF + "Playfair+Display:wght@700;800&family=Source+Serif+4:ital,wght@0,400;0,600;1,400" + _MONO),
    "modern": ("'Poppins', sans-serif", "'Inter', sans-serif",
               _GF + "Poppins:wght@600;700;800&family=Inter:wght@400;500;600;700" + _MONO),
    "friendly": ("'Lora', serif", "'Open Sans', sans-serif",
                 _GF + "Lora:wght@600;700&family=Open+Sans:ital,wght@0,400;0,600;0,700;1,400" + _MONO),
    "playful": ("'Baloo 2', sans-serif", "'Nunito', sans-serif",
                _GF + "Baloo+2:wght@600;700;800&family=Nunito:ital,wght@0,400;0,600;0,800;1,400" + _MONO),
    "editorial": ("'DM Serif Display', serif", "'DM Sans', sans-serif",
                  _GF + "DM+Serif+Display&family=DM+Sans:ital,wght@0,400;0,500;0,700;1,400" + _MONO),
    "clean": ("'Manrope', sans-serif", "'Manrope', sans-serif",
              _GF + "Manrope:wght@400;500;600;700;800" + _MONO),
}
COLOUR_KEYS = ("bg", "card", "text", "muted", "line", "accent", "header_bg", "header_text",
               "c1", "c2", "c3", "c4")
SAFE = {"bg": "#fbfaf7", "card": "#ffffff", "text": "#1d1d1b", "muted": "#5f5e59",
        "line": "#e3e0d8", "accent": "#2457a6", "header_bg": "#1f3b63", "header_text": "#ffffff",
        "c1": "#2457a6", "c2": "#a35a0c", "c3": "#2f7a3f", "c4": "#6b3fa0"}
TEXT_RATIO = 4.5               # WCAG AA for normal text
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

DESIGN_PROMPT = """\
You are a visual designer for school study notes. Design the look of ONE web page for
this note so that it suits the topic and helps students study. Be creative but
calm and readable: this is for learning, not advertising.

Note: {title}
Subject: {subject}
Sections:
{sections}

Choose from these menus:
- (the header is fixed: a picture behind the badge and title, tinted with header_bg - pick
  header_bg and header_text so the title reads clearly over a picture)
- sections: cards (each section a rounded card) | timeline (sections joined by a vertical
  line with numbered dots - good for history and sequences) | numbered (big section numbers
  in the margin) | tabs (a coloured title bar on each section) | plain (open page, headings
  and dividers)
- boxes (callouts and worked examples): rounded-soft | square-line | bold-edge
- density: airy (more space) | compact (tighter, for long notes)
- fonts: classic (Merriweather + Nunito) | technical (Outfit) | elegant (Playfair Display +
  Source Serif) | modern (Poppins + Inter) | friendly (Lora + Open Sans) | playful (Baloo 2
  + Nunito) | editorial (DM Serif Display + DM Sans) | clean (Manrope)
- colours, as #rrggbb: bg (page), card (section background), text, muted (secondary text),
  line (borders), accent, header_bg and header_text, and c1-c4 (four section colours that
  rotate: section numbers, labels, box edges). Text colours must be easy to read on bg and
  card; c1-c4 and accent are also used as text on card. Light or dark page, as suits the topic.
- section_layouts: one per section (section = its number above):
  standard (intro, content, callouts) | comparison (sub-parts side by side in columns) |
  profiles (a grid of cards, one per person or item) | process (numbered steps) |
  focus (one key idea or formula made prominent) | table-first (the table leads).
  Pick what fits each section's content; standard is fine.
- reason: one sentence on why this design suits the topic."""

DESIGN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "sections": {"type": "string", "enum": list(SECTION_STYLES)},
        "boxes": {"type": "string", "enum": list(BOXES)},
        "density": {"type": "string", "enum": list(DENSITIES)},
        "fonts": {"type": "string", "enum": list(FONT_PAIRS)},
        "colours": {"type": "object", "additionalProperties": False,
                    "properties": {k: {"type": "string"} for k in COLOUR_KEYS},
                    "required": list(COLOUR_KEYS)},
        "section_layouts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"section": {"type": "integer"},
                           "layout": {"type": "string", "enum": list(LAYOUTS)}},
            "required": ["section", "layout"]}},
        "reason": {"type": "string"},
    },
    "required": ["sections", "boxes", "density", "fonts", "colours",
                 "section_layouts", "reason"],
}


# --- colour arithmetic (WCAG 2) ---------------------------------------------------------

def _rgb(hex_: str) -> tuple[int, int, int]:
    """"#rrggbb" -> (r, g, b)."""
    return tuple(int(hex_[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb) -> str:
    """(r, g, b) -> "#rrggbb", each part clipped to 0-255."""
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def luminance(hex_: str) -> float:
    """Relative luminance of a colour (WCAG 2): 0 = black, 1 = white."""
    def lin(c):
        """One 0-255 channel as linear light."""
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _rgb(hex_))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two colours: 1 (the same) to 21 (black on white)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: str, b: str, share_a: float) -> str:
    """`share_a` of colour a over colour b."""
    return _hex(share_a * x + (1 - share_a) * y for x, y in zip(_rgb(a), _rgb(b)))


def readable(fg: str, bgs, ratio=TEXT_RATIO) -> str:
    """`fg`, darkened or lightened in small steps until it reaches `ratio` on every bg."""
    bgs = list(bgs)
    if all(contrast(fg, b) >= ratio for b in bgs):
        return fg
    dark = sum(luminance(b) for b in bgs) / len(bgs) > 0.4      # light backgrounds: go darker
    target = "#000000" if dark else "#ffffff"
    for step in range(1, 21):
        cand = mix(target, fg, step / 20)
        if all(contrast(cand, b) >= ratio for b in bgs):
            return cand
    return target


# --- the checked design -------------------------------------------------------------------

@dataclass
class Design:
    """A checked design: menu choices, colours and section layouts. The defaults are a safe design."""
    header: str = HEADER
    sections: str = "cards"
    boxes: str = "bold-edge"
    density: str = "airy"
    fonts: str = "classic"
    colours: dict = field(default_factory=lambda: dict(SAFE))
    layouts: dict = field(default_factory=dict)     # section number (1-based) -> layout
    reason: str = ""

    @property
    def fonts_url(self) -> str:
        """The Google Fonts stylesheet for the font pair."""
        return FONT_PAIRS[self.fonts][2]

    @property
    def body_classes(self) -> str:
        """The <body> classes that switch on the CSS for each choice."""
        return f"design-ai hd-{self.header} ss-{self.sections} bx-{self.boxes} dn-{self.density}"

    def css(self) -> str:
        """The page's stylesheet for this design."""
        return design_css(self)


def check_design(raw: dict, n_sections: int) -> tuple[Design, list[str]]:
    """The model's answer as a safe Design, and review lines for everything changed."""
    d, review = Design(), []
    for name, menu in (("sections", SECTION_STYLES),
                       ("boxes", BOXES), ("density", DENSITIES), ("fonts", tuple(FONT_PAIRS))):
        value = (raw or {}).get(name)
        if value in menu:
            setattr(d, name, value)
        else:
            review.append(f"design: {name} {value!r} is not on the menu - {getattr(d, name)} used")

    given = (raw or {}).get("colours") or {}
    c = {}
    for k in COLOUR_KEYS:
        v = str(given.get(k) or "").strip()
        if _HEX.match(v):
            c[k] = v.lower()
        else:
            c[k] = SAFE[k]
            review.append(f"design: colour {k} {v!r} is not #rrggbb - {SAFE[k]} used")
    fixed = []

    def need(key, bgs, ratio=TEXT_RATIO):
        """Make colour `key` readable on the colours named in `bgs`, noting any change."""
        new = readable(c[key], [c[b] for b in bgs], ratio)
        if new != c[key]:
            fixed.append(f"{key} {c[key]}->{new}")
            c[key] = new

    need("text", ("bg", "card"))
    need("muted", ("bg", "card"))
    need("accent", ("card",))
    need("header_text", ("header_bg",))
    for k in ("c1", "c2", "c3", "c4"):
        need(k, ("card",))
    if fixed:
        review.append("design: colours made readable (WCAG contrast): " + ", ".join(fixed))
    d.colours = c

    for item in (raw or {}).get("section_layouts") or []:
        n, layout = item.get("section"), item.get("layout")
        if isinstance(n, int) and 1 <= n <= n_sections and layout in LAYOUTS:
            d.layouts[n] = layout
    d.reason = str((raw or {}).get("reason") or "")[:300]
    return d, review


def design_prompt(title: str, subject: str, sections: list[str]) -> str:
    """The design prompt for a note's title, subject and section titles."""
    listing = "\n".join(f"{i}. {s}" for i, s in enumerate(sections, 1)) or "(one part)"
    return DESIGN_PROMPT.format(title=title, subject=subject, sections=listing)


# --- CSS for each menu choice -------------------------------------------------------------

_HEADER_CSS = {
    "illustrated": """
.design-ai .hero { background:var(--header-bg); color:var(--header-fg); padding:84px 16px 72px; border:none;
  background-size:cover; background-position:center; }
.design-ai .hero::before { content:""; position:absolute; inset:0;
  background:linear-gradient(180deg, var(--header-bg-a) 0%, var(--header-bg) 100%); }
.design-ai .hero h1 { color:var(--header-fg); }
.design-ai .hero-badge { color:var(--header-fg); }""",
}

_SECTION_CSS = {
    "cards": "",
    "timeline": """
.ss-timeline .sec { position:relative; background:transparent; border:none; box-shadow:none;
  border-radius:0; overflow:visible; margin:0; padding:0 0 30px 34px; border-left:3px solid var(--line); }
.ss-timeline .sec:last-of-type { border-left-color:transparent; }
.ss-timeline .sec-head { border:none; padding:0 0 10px; }
.ss-timeline .sec-num { position:absolute; left:-18px; top:-2px; width:33px; height:33px; padding:0;
  display:flex; align-items:center; justify-content:center; border-radius:50%;
  background:var(--sec-c); color:var(--card); }
.ss-timeline .sec-body { background:var(--card); border:1px solid var(--line);
  border-radius:var(--radius); padding:18px 22px 6px; box-shadow:var(--shadow); }""",
    "numbered": """
.ss-numbered .sec { background:transparent; border:none; box-shadow:none; border-radius:0;
  overflow:visible; border-top:2px solid var(--line); margin:0 0 12px; }
.ss-numbered .sec-head { border:none; padding:22px 0 4px; align-items:baseline; }
.ss-numbered .sec-num { font:800 2.6rem/1 var(--font-title); letter-spacing:0; background:none;
  color:var(--sec-c); padding:0; }
.ss-numbered .sec-body { padding:8px 0 12px; }""",
    "tabs": """
.ss-tabs .sec { border-left:6px solid var(--sec-c); }
.ss-tabs .sec-head { background:var(--sec-c); border:none; }
.ss-tabs .sec-head h2 { color:var(--card); }
.ss-tabs .sec-num { background:rgba(255,255,255,.2); color:var(--card); }""",
    "plain": """
.ss-plain .sec { background:transparent; border:none; box-shadow:none; border-radius:0; overflow:visible; }
.ss-plain .sec-head { padding:26px 0 8px; border-bottom:2px solid var(--sec-c); }
.ss-plain .sec-num { background:none; padding:0; }
.ss-plain .sec-body { padding:16px 0 0; }""",
}

_BOX_CSS = {
    "rounded-soft": """
.bx-rounded-soft { --radius:18px; --shadow:0 6px 22px rgba(0,0,0,.07); }
.bx-rounded-soft .callout, .bx-rounded-soft .example, .bx-rounded-soft .diagram,
.bx-rounded-soft figure.graph { border-radius:16px; border-left-width:1px; box-shadow:var(--shadow); }
.bx-rounded-soft .callout-title, .bx-rounded-soft .ex-title { display:inline-block; padding:3px 10px;
  border-radius:99px; background:var(--card); }""",
    "square-line": """
.bx-square-line { --radius:3px; --shadow:none; }
.bx-square-line .callout, .bx-square-line .example, .bx-square-line .diagram,
.bx-square-line figure.graph, .bx-square-line .table-wrap, .bx-square-line figure.fig {
  border-radius:3px; }
.bx-square-line .callout { border:1px solid var(--accent); background:var(--card); }
.bx-square-line .example { border:1px solid var(--c3); }""",
    "bold-edge": """
.bx-bold-edge { --radius:10px; }
.bx-bold-edge .callout, .bx-bold-edge .example { border-left-width:7px; border-radius:0 10px 10px 0; }""",
}

_DENSITY_CSS = {
    "airy": """
.dn-airy { --size:18px; }
.dn-airy body, body.dn-airy { line-height:1.8; }
.dn-airy .sec { margin-bottom:34px; }
.dn-airy .sec-body { padding-top:24px; }""",
    "compact": """
.dn-compact { --size:15.5px; }
body.dn-compact { line-height:1.6; }
.dn-compact .sec { margin-bottom:16px; }
.dn-compact .sec-head { padding-top:12px; padding-bottom:12px; }
.dn-compact .sec-body { padding-top:14px; }""",
}

LAYOUT_CSS = """
.grps { display:grid; gap:14px; margin:1em 0; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); }
.grp { border:1px solid var(--line); border-top:4px solid var(--sec-c, var(--accent));
  border-radius:var(--radius, 10px); padding:12px 16px 4px; background:var(--bg); }
.grp > h3:first-child, .grp > h4:first-child { margin-top:0; }
.lay-profiles .grps { grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); }
.lay-profiles .grp { border-top-width:1px; border-left:4px solid var(--sec-c, var(--accent)); }
.lay-profiles .sec-body > ul { display:grid; gap:12px; padding:0; list-style:none;
  grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); }
.lay-profiles .sec-body > ul > li { margin:0; padding:12px 14px; border:1px solid var(--line);
  border-left:4px solid var(--sec-c, var(--accent)); border-radius:var(--radius, 10px); background:var(--bg); }
.lay-process .sec-body > ol { list-style:none; counter-reset:step; padding:0; }
.lay-process .sec-body > ol > li { counter-increment:step; position:relative; margin:0;
  padding:4px 0 18px 48px; border-left:2px solid var(--line); margin-left:15px; }
.lay-process .sec-body > ol > li:last-child { border-left-color:transparent; }
.lay-process .sec-body > ol > li::before { content:counter(step); position:absolute; left:-16px; top:0;
  width:30px; height:30px; border-radius:50%; display:flex; align-items:center; justify-content:center;
  font:700 .85rem/1 var(--font-ui); background:var(--sec-c, var(--accent)); color:var(--card); }
.focus-box > .callout, .focus-box > .equation { font-size:1.12em; padding:20px 24px;
  border:2px solid var(--sec-c, var(--accent)); border-radius:var(--radius, 12px);
  background:var(--sec-soft, var(--accent-soft)); }
.lay-table-first .table-wrap:first-of-type { border:2px solid var(--sec-c, var(--accent)); }
.lay-table-first .table-wrap:first-of-type th { background:var(--sec-c, var(--accent)); color:var(--card); }
"""


def design_css(d: Design) -> str:
    """The stylesheet for a checked design: variables, then each choice's fixed CSS."""
    c = d.colours
    head, body, _ = FONT_PAIRS[d.fonts]
    soft = {k: mix(c[k], c["card"], 0.13) for k in ("accent", "c1", "c2", "c3", "c4")}
    root = f""":root {{
  --bg:{c['bg']}; --fg:{c['text']}; --text-c:{c['text']}; --muted:{c['muted']}; --line:{c['line']};
  --card:{c['card']}; --strong-fg:{c['text']}; --h2-fg:{c['text']}; --h3-fg:{c['text']};
  --accent:{c['accent']}; --accent-soft:{soft['accent']};
  --c1:{c['c1']}; --c1-soft:{soft['c1']}; --c2:{c['c2']}; --c2-soft:{soft['c2']};
  --c3:{c['c3']}; --c3-soft:{soft['c3']}; --c4:{c['c4']}; --c4-soft:{soft['c4']};
  --font-body:{body}; --font-head:{head}; --font-title:{head}; --font-ui:{body};
  --font-mono:'JetBrains Mono', monospace;
  --header-bg:{c['header_bg']}; --header-fg:{c['header_text']}; --header-bg-a:{c['header_bg']}cc;
  --hero-bg:var(--bg); --hero-fg:var(--fg); --badge-fg:var(--accent);
  --th-bg:{soft['accent']}; --th-fg:{c['text']}; --eq-bg:{soft['accent']};
}}
.design-ai .hero h1 {{ font-weight:800; }}"""
    return "\n".join([root, _HEADER_CSS[d.header], _SECTION_CSS[d.sections],
                      _BOX_CSS[d.boxes], _DENSITY_CSS[d.density],
                      LAYOUT_CSS])
