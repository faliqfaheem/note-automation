"""Figure crops shrunk to the drawing (figures.refine), and running headings."""

import tempfile
import unittest
from pathlib import Path

import pymupdf

from notes2html import candidates as cand
from notes2html import figures
from notes2html.pdf_pages import read_text, words

SENTENCES = ["Muizuddin membahagikan tanahnya yang berbentuk segi empat",
             "tepat kepada dua bahagian yang kongruen seperti ditunjukkan"]


def panel_page(doc):
    """A shaded panel with two sentences, and a labelled triangle beside them."""
    page = doc.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(60, 100, 540, 330), color=None, fill=(1, 0.9, 0.7))   # panel
    for i, line in enumerate(SENTENCES):
        page.insert_text((72, 130 + 16 * i), line, fontsize=10)
    page.draw_polyline([(340, 300), (420, 180), (500, 300), (340, 300)], color=(1, 0, 0.5))
    page.insert_text((410, 175), "C", fontsize=10)          # labels just outside the outline
    page.insert_text((328, 312), "A", fontsize=10)
    page.insert_text((502, 312), "B", fontsize=10)
    return page


def framed_text_page(doc):
    """A banner: a filled bar with a heading, and a framed box of sentences - no diagram."""
    page = doc.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(60, 100, 540, 130), color=None, fill=(0.6, 0.85, 0.9))
    page.insert_text((72, 120), "5.2 Pembesaran", fontsize=14)
    page.draw_rect(pymupdf.Rect(60, 140, 540, 200), color=(0, 0, 0))
    for i, line in enumerate(SENTENCES):
        page.insert_text((72, 160 + 16 * i), line, fontsize=10)
    return page


def everything_said(page):
    """Every word in the page's text layer."""
    return set(words(read_text(page).text))


class Refine(unittest.TestCase):
    """figures.refine: what a figure crop keeps."""
    def setUp(self):
        """A new, empty PDF."""
        self.doc = pymupdf.open()

    def tearDown(self):
        """Close the PDF."""
        self.doc.close()

    def shapes(self, page):
        """The page's shapes, as figures.refine needs them."""
        return figures.PageShapes(page, read_text(page).lines)

    def test_crop_shrinks_to_the_diagram_and_keeps_its_labels(self):
        page = panel_page(self.doc)
        out = figures.refine(self.shapes(page), pymupdf.Rect(60, 100, 540, 330),
                             everything_said(page), "f.png")
        self.assertIsNotNone(out.rect)
        self.assertGreater(out.rect.x0, 300)                 # the sentences are left out
        self.assertLessEqual(out.rect.y0, 168)               # label "C" above the apex kept
        self.assertGreaterEqual(out.rect.y1, 312)            # labels "A", "B" below kept
        self.assertIn("cropped to the diagram", out.note)

    def test_text_not_typed_elsewhere_keeps_the_original_crop(self):
        page = panel_page(self.doc)
        box = pymupdf.Rect(60, 100, 540, 330)
        out = figures.refine(self.shapes(page), box, set(), "f.png")
        self.assertEqual(out.rect, box)
        self.assertIn("not elsewhere on the page", out.note)

    def test_text_in_a_frame_is_dropped_when_already_shown_as_text(self):
        page = framed_text_page(self.doc)
        out = figures.refine(self.shapes(page), pymupdf.Rect(60, 100, 540, 200),
                             everything_said(page), "f.png")
        self.assertIsNone(out.rect)
        self.assertIn("text in a frame", out.note)

    def test_a_plain_diagram_grows_to_take_in_its_labels(self):
        page = panel_page(self.doc)
        triangle = pymupdf.Rect(340, 180, 500, 300)          # the outline's own box
        out = figures.refine(self.shapes(page), triangle, set(), "f.png")
        self.assertTrue(out.rect.contains(pymupdf.Rect(328, 303, 340, 312)))   # "A"
        self.assertEqual(out.note, "")

    def test_axis_numbers_are_not_a_sentence(self):
        self.assertFalse(figures._is_sentence({"text": "-20 -15 -10 -5 5 10 15 20"}))
        self.assertTrue(figures._is_sentence({"text": "Lukis imej atau objek"}))
        self.assertFalse(figures._is_label({"text": "(a)"}))
        self.assertTrue(figures._is_label({"text": "50 m"}))

    def test_hidden_text_leaves_the_picture(self):
        page = panel_page(self.doc)
        rect = pymupdf.Rect(60, 100, 540, 330)
        hide = [pymupdf.Rect(ln["bbox"]) for ln in read_text(page).lines if "Muizuddin" in ln["text"]]
        with tempfile.TemporaryDirectory() as tmp:
            plain, hidden = Path(tmp) / "a.png", Path(tmp) / "b.png"
            cand.crop(page, rect, plain)
            cand.crop(page, rect, hidden, hide=hide)
            self.assertNotEqual(plain.read_bytes(), hidden.read_bytes())
        self.assertIn("Muizuddin", page.get_text())          # the page itself is untouched


if __name__ == "__main__":
    unittest.main()


class RunningHeadings(unittest.TestCase):
    """Headings repeated on every page (running headers)."""
    def test_long_running_heading_dropped_short_one_kept(self):
        from notes2html.blocks import new_block
        from notes2html.pdf_pages import line_key
        from notes2html.pipeline import _drop_running_lines
        running = {line_key("Chapter 10  Consumer Mathematics: Financial Management"),
                   line_key("Solution")}
        pages = [[new_block("heading", level=1, page=1,
                            text="Chapter 10 Consumer Mathematics: Financial Management"),
                  new_block("heading", level=3, page=1, text="Solution:"),
                  new_block("paragraph", page=1, text="Income minus expenses.")]]
        review = _drop_running_lines(pages, running)
        self.assertEqual([b["text"] for b in pages[0]], ["Solution:", "Income minus expenses."])
        self.assertIn("running header", review[0])
