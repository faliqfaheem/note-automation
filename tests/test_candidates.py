"""Candidate figure boxes: XY-cut, box filters, page decorations left out."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pymupdf

from notes2html import candidates as cand
from tests.helpers import notes_pdf, scanned_pdf


class XYCut(unittest.TestCase):
    """Splitting an ink mask on whitespace gaps."""
    def test_two_blocks_separated_by_whitespace(self):
        dark = np.zeros((100, 100), bool)
        dark[10:30, 10:90] = True
        dark[60:90, 20:50] = True
        self.assertEqual(sorted(cand.xy_cut(dark, 8, 8)), [(10, 10, 90, 30), (20, 60, 50, 90)])

    def test_side_by_side_blocks(self):
        dark = np.zeros((50, 100), bool)
        dark[10:40, 5:30] = True
        dark[10:40, 60:95] = True
        self.assertEqual(len(cand.xy_cut(dark, 8, 8)), 2)

    def test_empty_mask(self):
        self.assertEqual(cand.xy_cut(np.zeros((20, 20), bool), 4, 4), [])


class Boxes(unittest.TestCase):
    """Candidate boxes on digital and scanned pages."""
    def test_merge_overlapping(self):
        merged = cand.merge_boxes([pymupdf.Rect(0, 0, 50, 50), pymupdf.Rect(52, 0, 90, 50),
                                   pymupdf.Rect(200, 200, 260, 260)])
        self.assertEqual(len(merged), 2)

    def test_digital_page_finds_the_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = pymupdf.open(notes_pdf(Path(tmp) / "n.pdf", pages=1))
            boxes = cand.digital_candidates(doc[0])
            self.assertTrue(any(abs(b.x0 - 72) < 2 and abs(b.y0 - 300) < 2 for b in boxes))
            png = cand.annotated_page(doc, 0, boxes)
            self.assertTrue(png.startswith(b"\x89PNG"))
            doc.close()

    def test_scanned_page_finds_blocks_of_ink(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = pymupdf.open(scanned_pdf(Path(tmp) / "s.pdf"))
            boxes = cand.scanned_candidates(doc[0])
            self.assertGreaterEqual(len(boxes), 2)      # text and the grey box
            self.assertTrue(any(b.width > 200 and b.height > 150 for b in boxes))
            doc.close()


class Decorations(unittest.TestCase):
    """Page backgrounds and page-tall side strips are not figures."""
    def test_a_page_tall_side_strip_does_not_swallow_the_photos(self):
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page(width=540, height=720)
        strip = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 400), False)
        strip.clear_with(120)
        page.insert_image(pymupdf.Rect(0, 0, 160, 720), pixmap=strip)     # the side band
        photo = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 60), False)
        photo.clear_with(60)
        page.insert_image(pymupdf.Rect(150, 100, 400, 340), pixmap=photo)   # touches the band
        page.insert_image(pymupdf.Rect(150, 400, 400, 640), pixmap=photo)
        boxes = cand.digital_candidates(page)
        self.assertEqual(len(boxes), 2)
        self.assertTrue(all(b.x0 >= 149 for b in boxes))


if __name__ == "__main__":
    unittest.main()
