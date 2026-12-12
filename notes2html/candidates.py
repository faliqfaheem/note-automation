"""Candidate regions: boxes found by code and numbered for the model to label.

The model never gives coordinates. Code finds boxes (embedded images and
vector drawings on a digital page, blocks of ink on a scan), draws them on the
page image with numbers, and the model only says which numbers make a figure.
Every crop therefore comes from page geometry.
"""

from __future__ import annotations

import numpy as np
import pymupdf as fitz

MODEL_DPI = 150          # page image sent to the model
CROP_DPI = 200           # figure crops written to images/
CROP_PAD = 8             # points of margin around a crop (labels sit close to the edge)
CUT_DPI = 100            # scan analysis resolution
MIN_SIDE_PT = 18         # digital boxes smaller than this both ways are ignored
MAX_PAGE_FRACTION = 0.85 # a box covering most of the page is the page itself
STRIP_HEIGHT, STRIP_WIDTH = 0.9, 0.35   # a picture this tall and this narrow is a side decoration
MERGE_PT = 6             # digital boxes closer than this are one region
INK = 160                # grey level below which a scanned pixel is ink
GAP_Y_PT, GAP_X_PT = 10, 14   # whitespace that separates scanned blocks
SPECK_PT = 4             # scanned blocks smaller than this both ways are noise
MAX_CANDIDATES = 40
BOX_COLOUR = (0.85, 0.1, 0.1)


def merge_boxes(boxes, tol=MERGE_PT):
    """Merge boxes that overlap or come within `tol` points of each other."""
    boxes = [fitz.Rect(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        merged = []
        for box in boxes:
            grown = fitz.Rect(box.x0 - tol, box.y0 - tol, box.x1 + tol, box.y1 + tol)
            for other in merged:
                if grown.intersects(other):
                    other.include_rect(box)
                    changed = True
                    break
            else:
                merged.append(fitz.Rect(box))
        boxes = merged
    return boxes


def reading_order(boxes):
    """Sort boxes top to bottom, then left to right within roughly one line."""
    return sorted(boxes, key=lambda r: (round(r.y0 / 8), r.x0))


def _usable(box, page_rect):
    """Big enough to be a figure, and not (almost) the whole page."""
    return (box.width >= MIN_SIDE_PT and box.height >= MIN_SIDE_PT
            and box.get_area() <= MAX_PAGE_FRACTION * page_rect.get_area())


def _decoration(box, page_rect) -> bool:
    """A page background or a page-tall side strip: printed on every page, never a figure.

    Left in, it touches every picture on the page, so merging joins them all into one box
    too big to keep and the page loses its figures (seen in a Sejarah note: 0 of 4 photos).
    """
    return (box.get_area() > MAX_PAGE_FRACTION * page_rect.get_area()
            or (box.height >= STRIP_HEIGHT * page_rect.height
                and box.width <= STRIP_WIDTH * page_rect.width))


def digital_candidates(page):
    """Embedded images plus clusters of vector drawings on a page with a text layer."""
    boxes = [fitz.Rect(info["bbox"]) for info in page.get_image_info()]
    try:
        boxes += list(page.cluster_drawings())
    except Exception:  # noqa: BLE001 - older PyMuPDF: fall back to single drawings
        boxes += [d["rect"] for d in page.get_drawings()]
    boxes = [b & page.rect for b in boxes]
    boxes = [b for b in boxes if not b.is_empty and not _decoration(b, page.rect)]
    boxes = merge_boxes(b for b in boxes if not b.is_empty)
    return reading_order(b for b in boxes if _usable(b, page.rect))


def _runs(profile, min_gap):
    """(start, end) runs of True in a 1-D array, joined across gaps under `min_gap`."""
    idx = np.flatnonzero(profile)
    if idx.size == 0:
        return []
    runs, start, prev = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - prev > min_gap:
            runs.append((start, prev + 1))
            start = i
        prev = i
    runs.append((start, prev + 1))
    return runs


def xy_cut(dark, gap_y, gap_x, x0=0, y0=0, out=None, depth=0):
    """Split an ink mask on whitespace gaps, recursively, into blocks.

    Args:
        dark (np.ndarray): 2-D bool mask, True where there is ink.
        gap_y, gap_x (int): Whitespace in pixels that separates two blocks.
        x0, y0 (int): Offset of `dark` in the full page (used in recursion).

    Returns:
        list[tuple[int, int, int, int]]: (x0, y0, x1, y1) pixel boxes.
    """
    out = [] if out is None else out
    rows = _runs(dark.any(axis=1), gap_y)
    for top, bottom in rows:
        band = dark[top:bottom]
        cols = _runs(band.any(axis=0), gap_x)
        for left, right in cols:
            piece = band[:, left:right]
            ink_rows = np.flatnonzero(piece.any(axis=1))
            p_top, p_bottom = int(ink_rows[0]), int(ink_rows[-1]) + 1
            box = (x0 + int(left), y0 + int(top) + p_top, x0 + int(right), y0 + int(top) + p_bottom)
            if (len(rows) == 1 and len(cols) == 1) or depth >= 12:
                out.append(box)
            else:
                xy_cut(piece[p_top:p_bottom], gap_y, gap_x, box[0], box[1], out, depth + 1)
    return out


def scanned_candidates(page):
    """Blocks of ink on a scanned page, found by XY-cut on a grey render."""
    pix = page.get_pixmap(dpi=CUT_DPI, colorspace=fitz.csGRAY)
    grey = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    dark = grey < INK
    edge = max(1, int(0.02 * min(dark.shape)))   # scanner edges and shadows
    dark[:edge, :] = dark[-edge:, :] = False
    dark[:, :edge] = dark[:, -edge:] = False
    scale = CUT_DPI / 72
    gap_y, gap_x, speck = GAP_Y_PT * scale, GAP_X_PT * scale, SPECK_PT * scale
    for _ in range(4):
        boxes = [b for b in xy_cut(dark, int(gap_y), int(gap_x))
                 if b[2] - b[0] >= speck or b[3] - b[1] >= speck]
        if len(boxes) <= MAX_CANDIDATES:
            break
        gap_y, gap_x = gap_y * 1.5, gap_x * 1.5
    return reading_order(fitz.Rect(x0 / scale, y0 / scale, x1 / scale, y1 / scale)
                         for x0, y0, x1, y1 in boxes)


def annotated_page(doc, pno, boxes, dpi=MODEL_DPI) -> bytes:
    """PNG of one page with each box outlined and numbered from 1, for the model."""
    tmp = fitz.open()
    tmp.insert_pdf(doc, from_page=pno, to_page=pno)
    page = tmp[0]
    for n, box in enumerate(boxes, 1):
        page.draw_rect(box, color=BOX_COLOUR, width=0.8)
        width = 5 + 5 * len(str(n))
        tag = (fitz.Rect(box.x0, box.y0 - 10, box.x0 + width, box.y0) if box.y0 >= 10
               else fitz.Rect(box.x0, box.y0, box.x0 + width, box.y0 + 10))
        page.draw_rect(tag, color=BOX_COLOUR, fill=BOX_COLOUR)
        page.insert_text((tag.x0 + 1.5, tag.y1 - 2), str(n), fontsize=8, color=(1, 1, 1))
    png = page.get_pixmap(dpi=dpi).tobytes("png")
    tmp.close()
    return png


def crop(page, rect, path, dpi=CROP_DPI, pad=CROP_PAD, hide=()):
    """Save the part of `page` inside `rect` (plus `pad` points) as a PNG.

    `hide` lists text-line boxes to leave out of the picture (figures.refine):
    their text is removed on a copy of the page; drawings and images stay.
    """
    clip = fitz.Rect(rect.x0 - pad, rect.y0 - pad, rect.x1 + pad, rect.y1 + pad) & page.rect
    if not hide:
        page.get_pixmap(dpi=dpi, clip=clip).save(str(path))
        return
    tmp = fitz.open()
    tmp.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
    copy = tmp[0]
    for box in hide:
        copy.add_redact_annot(fitz.Rect(box), fill=False, cross_out=False)
    copy.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                          graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                          text=fitz.PDF_REDACT_TEXT_REMOVE)
    copy.get_pixmap(dpi=dpi, clip=clip).save(str(path))
    tmp.close()
