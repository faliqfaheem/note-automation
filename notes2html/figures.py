"""Tighten figure crops on digital pages: keep the diagram, leave the text out.

The model names candidate boxes, and a box can be a whole region of the page:
a coloured activity panel, a banner, a tip box, with the real diagram inside.
Cropping that region repeats text the page already shows as text. On a page
with a text layer, code can tell the two apart:

- diagram parts: outlined drawings (triangles, grids, shapes) and photos, with
  only short labels on them ("A", "68°", "50 m");
- decoration: filled panels, banners and boxes that carry sentences.

refine() looks at one figure box and returns what to crop:

1. No sentence inside: the same box, grown to take in short labels just outside
   it (vertex letters, measurements) - they are text, not drawing, so the
   candidate box stops short of them.
2. Sentences inside: the diagram parts are grouped; the crop shrinks to them
   and their labels, and any sentence still inside is hidden from the picture.
3. No diagram part left: the figure was text in a frame - it is dropped.

Text is only cut away or hidden when the page's transcription already has it
(TRANSCRIBED_MIN of its words); otherwise the original box is kept, so nothing
the reader needs is lost. Every change is reported for review.txt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf as fitz

from .candidates import CROP_PAD, merge_boxes
from .pdf_pages import words

SENTENCE_WORDS = 3        # a line with this many words (or SENTENCE_CHARS) is a sentence
SENTENCE_CHARS = 15
LABEL_CHARS = 8           # a label: at most this many characters and 2 words
LABEL_REACH = 12          # points: a label this close to a diagram belongs to it
TABLE_LINES = 3           # a shape holding this many 2-word lines is a table or text box
FILLED_TEXT_LINES = 10    # a filled shape holding this many text lines is a table or text box
                          # (a diagram's labels sit on its outlines, not in a shaded panel)
BANNER_ASPECT = 5         # a filled shape this wide for its height is a banner, not a diagram
MIN_PART_AREA = 300       # outlined drawing (pt^2) that counts as a diagram part
MIN_PART_SIDE = 8         # ... and its shorter side (a lone line or box edge is not a diagram)
MIN_PHOTO_AREA = 5000     # image or filled shape (pt^2) that counts as a picture (logos, badges are smaller)
MIN_GROUP_AREA = 1500     # a diagram smaller than this is an icon or a badge
MIXED_SHARE = 0.6         # diagram covering this much of the box: keep the box as it is
TRANSCRIBED_MIN = 0.8     # share of cut text that must already be on the page as text
GROUP_GAP = 8
RULE_WIDTH = 1.5          # an outline this thin is a single line, not a shape
_CAPTION_ONLY = re.compile(r"^\(?[a-z0-9]{1,2}\)$", re.I)     # "(a)", "b)" - a caption, not a label


@dataclass
class Refined:
    """What to crop for one figure."""
    rect: fitz.Rect | None                    # None: drop the figure
    hide: list = field(default_factory=list)  # line boxes to hide from the picture
    note: str = ""                            # for review.txt ("" = nothing to report)


def _center(bbox):
    """The centre point of a box."""
    r = fitz.Rect(bbox)
    return fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)


def _real_words(text):
    """Words with at least two letters: "keserupaan", "ABC" - not "-10", "A", "=", "5.2"."""
    return [t for t in text.split() if sum(c.isalpha() for c in t) >= 2]


def _is_sentence(line):
    """Prose, not a row of axis numbers or labels ("-20 -15 -10 -5 5 10" is not a sentence)."""
    n = len(_real_words(line["text"]))
    return n >= SENTENCE_WORDS or (n >= 2 and len(line["text"]) >= SENTENCE_CHARS)


def _is_label(line):
    """A short line - a word or two, not a caption: a label on a diagram."""
    text = line["text"].strip()
    return (len(text) <= LABEL_CHARS and len(text.split()) <= 2
            and not _CAPTION_ONLY.match(text))


def _mostly_inside(rect, box):
    """At least half of `rect` lies inside `box`."""
    inter = rect & box
    return not inter.is_empty and inter.get_area() >= 0.5 * max(rect.get_area(), 1e-6)


class PageShapes:
    """A page's drawings, images and text lines, read once for all its figures."""

    def __init__(self, page, lines):
        """Read the page's outlined drawings, filled shapes and images once."""
        self.page_rect = page.rect
        self.lines = lines
        self.shapes = []           # (rect, kind): kind "outline", "filled" or "image"
        for d in page.get_drawings():
            r = fitz.Rect(d["rect"])
            if r.width < 1 and r.height < 1:
                continue
            if r.width < 1:            # a vertical line has no width: PyMuPDF calls it empty
                r.x0, r.x1 = r.x0 - 0.5, r.x1 + 0.5
            if r.height < 1:
                r.y0, r.y1 = r.y0 - 0.5, r.y1 + 0.5
            self.shapes.append((r, "outline" if d.get("type") in ("s", "fs") else "filled"))
        for info in page.get_image_info():
            self.shapes.append((fitz.Rect(info["bbox"]) & page.rect, "image"))

    def _decor(self, rect, kind):
        """A panel, box, banner or table: it carries text rather than drawing."""
        held = [ln for ln in self.lines if rect.contains(_center(ln["bbox"]))]
        if any(_is_sentence(ln) for ln in held):
            return True
        if sum(len(_real_words(ln["text"])) >= 2 for ln in held) >= TABLE_LINES:
            return True
        if kind == "filled" and len(held) >= FILLED_TEXT_LINES:   # table cells, a shaded text box
            return True
            return True
        wide = rect.width / max(rect.height, 1e-6) >= BANNER_ASPECT
        return kind != "outline" and wide and bool(held)

    def _is_part(self, rect, kind):
        """A shape that can be part of a figure: an outline that is not a lone rule, or a big enough photo / filled shape that is not a banner."""
        area = rect.get_area()
        if kind == "outline":      # a shape, not a single rule or a box edge
            return area >= MIN_PART_AREA and min(rect.width, rect.height) >= MIN_PART_SIDE
        if rect.width / max(rect.height, 1e-6) >= BANNER_ASPECT:
            return False
        return area >= MIN_PHOTO_AREA

    def diagram_groups(self, box):
        """Boxes of the diagrams inside `box`, decoration left out."""
        solid, rules, anchors = [], [], []
        for rect, kind in self.shapes:
            if not _mostly_inside(rect, box) or self._decor(rect, kind):
                continue
            if kind == "outline" and min(rect.width, rect.height) <= RULE_WIDTH:
                rules.append(rect)        # a single line: grid line, frame edge, table border
                continue
            solid.append(rect)
            if self._is_part(rect, kind):
                anchors.append(rect)
        groups = []
        for g in merge_boxes(solid, tol=GROUP_GAP):
            if g.get_area() < MIN_GROUP_AREA or not any(g.intersects(a) for a in anchors):
                continue
            # lines crossing the diagram (its grid, its axes) belong to it; lines merely
            # near it (a frame, a table border) do not, and never join two diagrams
            grown = fitz.Rect(g)
            for r in rules:
                if r.intersects(g):
                    grown.include_rect(r)
            groups.append(grown)
        return groups

    def edge_lines(self, rect):
        """Boxes of text lines outside `rect` that the crop margin would show in part."""
        seen = fitz.Rect(rect.x0 - CROP_PAD, rect.y0 - CROP_PAD, rect.x1 + CROP_PAD,
                         rect.y1 + CROP_PAD)
        return [fitz.Rect(ln["bbox"]) for ln in self.lines
                if seen.intersects(fitz.Rect(ln["bbox"])) and not rect.contains(_center(ln["bbox"]))]

    def with_labels(self, rect):
        """`rect` grown to take in the short labels just outside it."""
        grown = fitz.Rect(rect)
        reach = fitz.Rect(rect.x0 - LABEL_REACH, rect.y0 - LABEL_REACH,
                          rect.x1 + LABEL_REACH, rect.y1 + LABEL_REACH)
        for ln in self.lines:
            b = fitz.Rect(ln["bbox"])
            if _is_label(ln) and reach.intersects(b):
                grown.include_rect(b)
        return grown & self.page_rect


def _share_transcribed(lines, page_words: set) -> float:
    """Share of the words in `lines` that the model wrote out as text (1.0 when there are none)."""
    got = [w for ln in lines for w in words(ln["text"])]
    return 1.0 if not got else sum(w in page_words for w in got) / len(got)


def refine(shapes: PageShapes, box, page_words: set, name: str) -> Refined:
    """What to crop for the figure the model placed in `box`.

    Args:
        shapes (PageShapes): The page's drawings, images and text lines.
        box (fitz.Rect): The union of the boxes the model named.
        page_words (set): Words the page's transcription shows as text.
        name (str): The figure's file name, for review lines.
    """
    inside = [ln for ln in shapes.lines if box.contains(_center(ln["bbox"]))]
    if not any(_is_sentence(ln) for ln in inside):
        rect = shapes.with_labels(box)
        return Refined(rect, hide=shapes.edge_lines(rect))

    groups = shapes.diagram_groups(box)
    if not groups:
        if _share_transcribed(inside, page_words) >= TRANSCRIBED_MIN:
            return Refined(None, note=f"{name} left out: it was text in a frame, "
                                      "already shown as text")
        return Refined(box, note=f"{name} is mostly text that is not elsewhere on the page "
                                 "- kept as a picture; check it")

    union = fitz.Rect(groups[0])
    for g in groups[1:]:
        union.include_rect(g)
    tight = shapes.with_labels(union) & box
    if tight.get_area() >= MIXED_SHARE * box.get_area():
        # pictures spread through the text (a table with drawings in its cells): hiding
        # the sentences would leave holes, so the box stays whole
        rect = shapes.with_labels(box)
        return Refined(rect, hide=shapes.edge_lines(rect))
    cut = [ln for ln in inside if not tight.contains(_center(ln["bbox"]))]
    within = [ln for ln in inside if tight.contains(_center(ln["bbox"])) and _is_sentence(ln)]
    if _share_transcribed(cut + within, page_words) < TRANSCRIBED_MIN:
        return Refined(box, note=f"{name} holds text that is not elsewhere on the page "
                                 "- crop kept as it was; check it")
    note = ""
    if tight != box:
        note = f"{name} cropped to the diagram ({len(cut)} text lines left out)"
    if within:
        note += ("; " if note else f"{name}: ") + f"{len(within)} sentence(s) hidden from the picture"
    return Refined(tight, hide=[fitz.Rect(ln["bbox"]) for ln in within] + shapes.edge_lines(tight),
                   note=note)
