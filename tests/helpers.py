"""Sample PDFs built in code, and a stand-in planner/writer, so tests need no files or API."""

from __future__ import annotations

import re

import pymupdf


def _between(prompt):
    """The source text between <<< and >>> in a prompt."""
    return prompt.split("<<<\n", 1)[1].rsplit("\n>>>", 1)[0]


def picture(kind="none", **over):
    """A writer picture answer; `over` replaces fields."""
    pic = {"kind": kind, "caption": "", "figure_block": 0, "image_prompt": "", "nodes": [],
           "graph": {"x_label": "", "y_label": "", "x_min": 0, "x_max": 0, "y_min": 0, "y_max": 0,
                     "curves": [], "points": []}}
    pic.update(over)
    return pic


def written(kind, **over):
    """A writer block answer; `over` replaces fields."""
    raw = {"type": kind, "level": 0, "text": "", "items": [], "ordered": False, "rows": [],
           "header_row": False, "latex": "", "callout_kind": "none", "title": "", "question": "",
           "steps": [], "answer": "", "picture": picture()}
    raw.update(over)
    return raw


def tiny_png() -> bytes:
    """A 4x4 PNG."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
    return pix.tobytes("png")


def sample_design(**over):
    """A design answer as the model would give it."""
    raw = {"sections": "timeline", "boxes": "rounded-soft",
           "density": "airy", "fonts": "classic",
           "colours": {"bg": "#fbf7ef", "card": "#ffffff", "text": "#2b2118", "muted": "#6b5d4f",
                       "line": "#e6dccb", "accent": "#8a5a1f", "header_bg": "#3b2a1a",
                       "header_text": "#fff6e5", "c1": "#8a5a1f", "c2": "#2f6b4f", "c3": "#7a2e2e",
                       "c4": "#3d4f7a"},
           "section_layouts": [{"section": 1, "layout": "profiles"}],
           "reason": "warm heritage tones for a history topic"}
    raw.update(over)
    return raw


def echo_text_ask(self, prompt, schema, name, force=False):
    """TextClient.ask stand-in: one section holding every source block, written back as
    one paragraph of the source text plus a redraw of each textbook figure; --design ai gets
    sample_design()."""
    from notes2html import notewriter
    if schema is notewriter.PLAN_SCHEMA:
        covers = [int(i) for i in re.findall(r"^\[(\d+)\]", _between(prompt), re.M)]
        return {"title": "Notes", "sections": [{
            "title": "All of it", "goal": "", "covers": covers, "must_include": [],
            "examples": [], "pictures": []}]}
    if schema is notewriter.WRITE_SCHEMA:
        text = " ".join(re.sub(r"^\[\d+\] p\d+ [\w ]+?(\d+)?:", "", ln).strip()
                        for ln in _between(prompt).splitlines())
        figs = re.findall(r"^\[(\d+)\] (.*)$", prompt.split("Textbook figures", 1)[-1], re.M) \
            if "Textbook figures" in prompt else []
        return {"blocks": [written("paragraph", text=text)] + [
            written("picture", picture=picture("redraw", figure_block=int(i), caption=cap,
                                               image_prompt="the same picture, new colours"))
            for i, cap in figs]}
    from notes2html import design
    if schema is design.DESIGN_SCHEMA:
        return sample_design()
    raise AssertionError(f"unexpected schema for {name}")


def notes_pdf(path, pages=2, footer=None):
    """A small digital notes PDF: a title, paragraphs, a bullet list and one image per page,
    plus `footer` (a list of lines) at the bottom of every page if given."""
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 90), f"Chapter {n + 1} Photosynthesis", fontsize=22)
        y = 130
        for line in (f"Page {n + 1}: plants convert light energy into chemical energy stored",
                     "in glucose. This process takes place in the chloroplast",
                     "and releases oxygen as a by-product of the reaction."):
            page.insert_text((72, y), line, fontsize=11)
            y += 15
        y += 15
        for item in ("- Light dependent reaction", "- Light independent reaction"):
            page.insert_text((72, y), item, fontsize=11)
            y += 15
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 90), False)
        pix.clear_with(90)
        page.insert_image(pymupdf.Rect(72, 300, 312, 480), pixmap=pix)
        page.insert_text((72, 520), f"The leaf is the main site of photosynthesis, page {n + 1}.",
                         fontsize=11)
        for i, line in enumerate(footer or []):
            page.insert_text((72, 800 + 14 * i), line, fontsize=9)
    doc.save(str(path))
    doc.close()
    return path


def scanned_pdf(path):
    """A one-page 'scan': the notes page rendered to an image with no text layer."""
    src = pymupdf.open()
    page = src.new_page(width=595, height=842)
    page.insert_text((72, 90), "Scanned heading", fontsize=22)
    page.insert_text((72, 140), "Some scanned paragraph text on the page.", fontsize=12)
    page.draw_rect(pymupdf.Rect(72, 300, 300, 480), color=(0, 0, 0), fill=(0.3, 0.3, 0.3))
    pix = page.get_pixmap(dpi=100)
    doc = pymupdf.open()
    out = doc.new_page(width=595, height=842)
    out.insert_image(out.rect, pixmap=pix)
    doc.save(str(path))
    doc.close()
    src.close()
    return path
